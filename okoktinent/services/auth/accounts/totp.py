"""Second facteur TOTP pour les administrateurs (R29), RFC 6238 : HMAC-SHA1, 6 chiffres, pas de 30 s.

Compatible avec Google Authenticator, Aegis, FreeOTP, Microsoft Authenticator...
Le secret est stocke chiffre (Fernet, cle derivee de DJANGO_SECRET_KEY). Si cette cle change,
les secrets deviennent illisibles : reinitialiser le second facteur (commande reset_totp).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

PAS_SECONDES = 30
CHIFFRES = 6
EMETTEUR = "OkokTinent"


def _fernet() -> Fernet:
    cle = hashlib.sha256(f"okok-totp:{settings.SECRET_KEY}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(cle))


def nouveau_secret() -> str:
    """Secret base32 de 160 bits (recommandation RFC 4226)."""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def chiffrer(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def dechiffrer(secret_chiffre: str) -> str | None:
    try:
        return _fernet().decrypt(secret_chiffre.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def code_au_pas(secret: str, pas: int) -> str:
    cle = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    mac = hmac.new(cle, struct.pack(">Q", pas), hashlib.sha1).digest()
    decalage = mac[-1] & 0x0F
    valeur = struct.unpack(">I", mac[decalage:decalage + 4])[0] & 0x7FFFFFFF
    return str(valeur % (10 ** CHIFFRES)).zfill(CHIFFRES)


def pas_courant(maintenant: float | None = None) -> int:
    return int((maintenant if maintenant is not None else time.time()) // PAS_SECONDES)


def verifier(secret: str, code: str, *, dernier_pas: int | None, maintenant: float | None = None) -> int | None:
    """Renvoie le pas accepte (tolerance d'un pas avant ou apres), ou None.

    Un code deja utilise (pas <= dernier_pas) est refuse : pas de rejeu.
    """
    code = (code or "").strip().replace(" ", "")
    if len(code) != CHIFFRES or not code.isdigit():
        return None
    courant = pas_courant(maintenant)
    for pas in (courant - 1, courant, courant + 1):
        if dernier_pas is not None and pas <= dernier_pas:
            continue
        if hmac.compare_digest(code_au_pas(secret, pas), code):
            return pas
    return None


def uri_otpauth(secret: str, compte: str) -> str:
    """URI a scanner ou ouvrir dans l'application d'authentification."""
    libelle = quote(f"{EMETTEUR}:{compte}")
    return f"otpauth://totp/{libelle}?secret={secret}&issuer={quote(EMETTEUR)}&algorithm=SHA1&digits={CHIFFRES}&period={PAS_SECONDES}"
