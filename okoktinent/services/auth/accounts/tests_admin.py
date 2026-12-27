"""Tests ajoutes par la branche admin (module separe pour eviter les conflits de fusion)."""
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

from accounts.tests import _PRIV_PEM, _PUB_PEM, connexion_admin  # noqa: E402


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM, OKOK_REDIS_CACHE=None)
class JournalActiviteAdminTests(APITestCase):
    def test_admin_reads_audit_log_without_secrets(self):
        with patch.dict(os.environ, {"SEED_ADMIN_TELEPHONE": "+237600000000", "SEED_ADMIN_PASSWORD": "SeedAdminPass123!"}, clear=False):
            call_command("seed_admin")
        self.client.post("/api/v1/auth/login", {"telephone": "+237600000000", "motDePasse": "mauvais-mdp-1"}, format="json")
        tok = connexion_admin(self.client, "+237600000000", "SeedAdminPass123!").data["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}")
        r = self.client.get("/api/v1/admin/journal")
        self.assertEqual(r.status_code, 200)
        actions = [x["type_action"] for x in r.data["data"]]
        self.assertIn("LOGIN_FAILED", actions)
        self.assertIn("LOGIN_SUCCESS", actions)
        self.assertNotIn("SeedAdminPass123!", str(r.data))
        self.assertNotIn("mauvais-mdp-1", str(r.data))
        r = self.client.get("/api/v1/admin/journal?typeAction=login_failed&depuis=2020-01-01")
        self.assertEqual({x["type_action"] for x in r.data["data"]}, {"LOGIN_FAILED"})
        self.assertEqual(self.client.get("/api/v1/admin/journal?depuis=hier").status_code, 422)
        self.assertEqual(self.client.get("/api/v1/admin/journal?idUtilisateur=abc").status_code, 422)

    def test_non_admin_refused(self):
        self.assertIn(self.client.get("/api/v1/admin/journal").status_code, (401, 403))
