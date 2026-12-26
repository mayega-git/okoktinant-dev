"""Tests ajoutes par la branche media (module separe pour eviter les conflits de fusion)."""
import os
import uuid
from datetime import timedelta
from unittest.mock import patch
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from django.core.management import call_command
from shop.models import Commande, EvenementOutbox, Produit
from shop.services import OUTBOX_MAX_TENTATIVES, BoutiqueService

from shop.tests import _PUB, _jwt  # noqa: E402


import shutil  # noqa: E402
import tempfile  # noqa: E402

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402

# Ancienne image de test : signature PNG valide mais donnees compressees endommagees.
# Depuis le reencodage (R13), elle est refusee (voir tests_reencodage.py).
PNG_ENDOMMAGEE = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _png(taille=(1, 1)) -> bytes:
    from io import BytesIO

    from PIL import Image

    sortie = BytesIO()
    Image.new("RGBA", taille, (255, 0, 0, 255)).save(sortie, "PNG")
    return sortie.getvalue()


PNG_1PX = _png()


class MediaUploadTests(APITestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        self.override = override_settings(JWT_PUBLIC_KEY=_PUB, MEDIA_ROOT=self.media)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def _post(self, role, upload):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), role)}")
        return self.client.post("/api/v1/medias", {"file": upload}, format="multipart")

    def test_supplier_uploads_png_and_gets_public_url(self):
        r = self._post("FOURNISSEUR", SimpleUploadedFile("plat.png", PNG_1PX, content_type="image/png"))
        self.assertEqual(r.status_code, 201)
        url = r.data["imageUrl"]
        self.assertRegex(url, r"^/media/produits/[0-9a-f]{32}\.png$")
        self.assertTrue(os.path.exists(os.path.join(self.media, url.rsplit("/", 1)[1])))

    def test_fake_image_is_rejected_whatever_its_name_and_type(self):
        r = self._post("ADMIN", SimpleUploadedFile("photo.jpg", b"<script>alert(1)</script>", content_type="image/jpeg"))
        self.assertEqual(r.status_code, 422)
        self.assertEqual(os.listdir(self.media), [])

    def test_too_big_and_missing_file_and_client_role_are_refused(self):
        big = SimpleUploadedFile("big.png", PNG_1PX + b"0" * (4 * 1024 * 1024), content_type="image/png")
        self.assertEqual(self._post("FOURNISSEUR", big).status_code, 422)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'FOURNISSEUR')}")
        self.assertEqual(self.client.post("/api/v1/medias", {}, format="multipart").status_code, 422)
        self.assertEqual(self._post("CLIENT", SimpleUploadedFile("p.png", PNG_1PX, content_type="image/png")).status_code, 403)
