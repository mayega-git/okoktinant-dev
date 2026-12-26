"""Stockage des images (photos de produits, photos de profil).

Choix pour la preuve de concept (10 000 utilisateurs) : chaque service ecrit dans son propre volume
Docker, et Nginx sert les fichiers directement sous /media/... (sans passer par Django, sans cle
d'application, car une balise <img> ne peut pas envoyer d'en-tete).

Si MEDIA_S3_BUCKET est defini, chaque image est aussi copiee dans s3://<bucket>/media/<produits|profils>/
(bucket prive). Quand un fichier manque sur le disque (instance remplacee), Nginx appelle
restore_media, qui le recupere dans S3 et le remet dans le volume.

Securite : le type est deduit du contenu du fichier (signature binaire), jamais du nom ni du
Content-Type envoye par le navigateur ; le nom est aleatoire ; la taille est bornee.
L'image est ensuite decodee puis reencodee (R13) : seuls les pixels sont conserves, ce qui retire
les metadonnees (EXIF, position GPS, commentaires) et tout contenu cache ajoute au fichier.
"""
from __future__ import annotations

import logging
import mimetypes
import os
import re
import tempfile
import uuid
from functools import lru_cache

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe

from .exceptions import UnprocessableProblem

MAX_IMAGE_BYTES = 4 * 1024 * 1024

# Signatures binaires (« magic numbers ») des formats acceptes.
_SIGNATURES = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
)


_NAME = re.compile(r"[0-9a-f]{32}\.(jpg|png|webp)")
logger = logging.getLogger("okok.media")


def _bucket() -> str:
    return os.environ.get("MEDIA_S3_BUCKET", "")


@lru_cache(maxsize=1)
def _s3_client():
    import boto3  # importe a la demande : inutile quand S3 est desactive
    from botocore.config import Config

    return boto3.client("s3", config=Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 2}))


def _key(url_prefix: str, name: str) -> str:
    return f"{url_prefix.strip('/')}/{name}"


def _backup(url_prefix: str, name: str) -> bool:
    """Copie un fichier local sur S3. Un echec est journalise sans bloquer l'utilisateur."""
    try:
        _s3_client().upload_file(
            default_storage.path(name), _bucket(), _key(url_prefix, name),
            ExtraArgs={"ContentType": mimetypes.guess_type(name)[0] or "application/octet-stream"},
        )
        return True
    except Exception:
        logger.exception("Copie S3 impossible pour %s", _key(url_prefix, name))
        return False


def backup_all(*, url_prefix: str) -> tuple[int, int]:
    """Copie sur S3 toutes les images deja presentes. Renvoie (reussies, echouees)."""
    if not _bucket():
        return (0, 0)
    results = [_backup(url_prefix, n) for n in default_storage.listdir("")[1] if _NAME.fullmatch(n)]
    return (results.count(True), results.count(False))


@require_safe
def restore_media(request, name: str):
    """Recupere dans S3 une image absente du disque, puis la sert."""
    if not _bucket() or not _NAME.fullmatch(name):
        raise Http404
    target = default_storage.path(name)
    if not os.path.exists(target):
        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
        handle, tmp = tempfile.mkstemp(dir=settings.MEDIA_ROOT, suffix=".part")
        os.close(handle)
        try:
            _s3_client().download_file(_bucket(), _key(settings.MEDIA_URL_PREFIX, name), tmp)
            os.chmod(tmp, 0o644)  # lisible par Nginx
            os.replace(tmp, target)
        except Exception as exc:
            logger.warning("Image introuvable sur S3 : %s (%s)", name, exc)
            raise Http404 from exc
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return FileResponse(open(target, "rb"), content_type=mimetypes.guess_type(name)[0])


def detect_image_extension(head: bytes) -> str | None:
    """Renvoie l'extension (.jpg, .png, .webp) d'apres les premiers octets, ou None si ce n'est pas une image acceptee."""
    for signature, ext in _SIGNATURES:
        if head.startswith(signature):
            return ext
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


MAX_IMAGE_PIXELS = 40_000_000  # ~ 7 700 x 5 200 : au-dela, refus (bombe de decompression)
MAX_IMAGE_COTE = 2048  # les images plus grandes sont reduites (affichage web)
_FORMATS_PIL = {".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


def reencoder_image(uploaded, ext: str):
    """R13 : decode l'image et la reencode dans le meme format, sans aucune metadonnee."""
    from io import BytesIO

    from django.core.files.base import ContentFile
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        uploaded.seek(0)
        with Image.open(uploaded) as img:
            if img.format != _FORMATS_PIL[ext]:
                raise UnprocessableProblem("Le contenu de l'image ne correspond pas à son format.")
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise UnprocessableProblem("Image trop grande (dimensions).")
            img.load()
            img = ImageOps.exif_transpose(img)  # applique la rotation avant de retirer l'EXIF
            if max(img.size) > MAX_IMAGE_COTE:
                img.thumbnail((MAX_IMAGE_COTE, MAX_IMAGE_COTE))
            # Copie des seuls pixels dans une image neuve : Pillow recopie sinon img.info
            # (commentaire JPEG, profils, blocs texte PNG) lors de l'enregistrement.
            pixels = img.convert("RGBA") if img.mode == "P" else img
            img = Image.new(pixels.mode, pixels.size)
            img.paste(pixels)
            sortie = BytesIO()
            if ext == ".jpg":
                img.convert("RGB").save(sortie, "JPEG", quality=85, optimize=True)
            elif ext == ".png":
                mode = img.mode if img.mode in ("RGB", "RGBA", "L", "LA", "P") else "RGBA"
                img.convert(mode).save(sortie, "PNG", optimize=True)
            else:
                mode = "RGBA" if "A" in img.getbands() or img.mode == "P" else "RGB"
                img.convert(mode).save(sortie, "WEBP", quality=85)
    except UnprocessableProblem:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise UnprocessableProblem("Image illisible ou endommagée.") from exc
    return ContentFile(sortie.getvalue())


def store_image(uploaded, *, url_prefix: str) -> str:
    """Valide et enregistre une image envoyee en multipart. Renvoie son URL publique (ex. /media/produits/<nom>.jpg)."""
    if uploaded is None:
        raise UnprocessableProblem("Ajoutez un fichier image (champ « file »).")
    if uploaded.size > MAX_IMAGE_BYTES:
        raise UnprocessableProblem("L'image doit peser 4 Mo au plus.")
    head = uploaded.read(12)
    uploaded.seek(0)
    ext = detect_image_extension(head)
    if not ext:
        raise UnprocessableProblem("Formats acceptés : JPEG, PNG ou WebP.")
    propre = reencoder_image(uploaded, ext)
    name = default_storage.save(f"{uuid.uuid4().hex}{ext}", propre)
    if _bucket():
        _backup(url_prefix, name)
    return f"{url_prefix.rstrip('/')}/{name}"


def delete_image(url: str | None, *, url_prefix: str) -> None:
    """Supprime une image precedemment enregistree par ce service (ignore toute autre URL)."""
    prefix = url_prefix.rstrip("/") + "/"
    if not url or not url.startswith(prefix):
        return
    name = url[len(prefix):]
    if "/" in name or not name:
        return
    if default_storage.exists(name):
        default_storage.delete(name)
    if _bucket():
        try:
            _s3_client().delete_object(Bucket=_bucket(), Key=_key(url_prefix, name))
        except Exception:
            logger.exception("Suppression S3 impossible pour %s", _key(url_prefix, name))
