"""Tests ajoutes par la branche media (module separe pour eviter les conflits de fusion)."""
from datetime import timedelta
import logging
import os
from unittest.mock import patch
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from okok_common.middleware import PIIRedactionFilter
from okok_common.settings_helper import build_https_security_settings
from rest_framework.test import APITestCase
from accounts.app_key_service import AppKeyService, hash_app_key
from accounts.models import ApplicationClient, CompteUtilisateur, JetonRafraichissement, JournalActivite, RoleActeur, VerificationOtp
from accounts.services import _hash_otp

from accounts import tests as base_tests  # module importe, pas la classe : ses tests ne tournent pas deux fois  # noqa: E402
from accounts.tests import _PRIV_PEM, _PUB_PEM  # noqa: E402


import shutil  # noqa: E402
import tempfile  # noqa: E402

from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402

def _vraie_webp() -> bytes:
    from io import BytesIO

    from PIL import Image

    sortie = BytesIO()
    Image.new("RGB", (4, 4), (30, 120, 30)).save(sortie, "WEBP")
    return sortie.getvalue()


WEBP_HEAD = _vraie_webp()  # une vraie image : depuis R13 le fichier est decode puis reencode


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM)
class ProfilePhotoTests(APITestCase):
    _register_and_activate = base_tests.AuthEndpointsTests._register_and_activate

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def test_photo_upload_replace_and_delete(self):
        self._register_and_activate("+237690004100")
        login = self.client.post("/api/v1/auth/login", {"telephone": "+237690004100", "motDePasse": "SecretOkok123!"}, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['accessToken']}")
        r1 = self.client.post("/api/v1/users/me/photo", {"file": SimpleUploadedFile("a.webp", WEBP_HEAD)}, format="multipart")
        self.assertEqual(r1.status_code, 200, r1.data)
        self.assertRegex(r1.data["photo_url"], r"^/media/profils/[0-9a-f]{32}\.webp$")
        r2 = self.client.post("/api/v1/users/me/photo", {"file": SimpleUploadedFile("b.webp", WEBP_HEAD)}, format="multipart")
        self.assertEqual(os.listdir(self.media), [r2.data["photo_url"].rsplit("/", 1)[1]])  # ancienne supprimee
        self.assertEqual(self.client.get("/api/v1/users/me").data["photo_url"], r2.data["photo_url"])
        self.assertEqual(self.client.post("/api/v1/users/me/photo", {"file": SimpleUploadedFile("c.png", b"pas une image")}, format="multipart").status_code, 422)
        r3 = self.client.delete("/api/v1/users/me/photo")
        self.assertEqual((r3.status_code, r3.data["photo_url"]), (200, ""))
        self.assertEqual(os.listdir(self.media), [])
        self.client.credentials()
        self.assertEqual(self.client.post("/api/v1/users/me/photo", {}, format="multipart").status_code, 401)
