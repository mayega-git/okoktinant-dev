"""R41 : mode de paiement public, pour le bandeau de demonstration du site."""
from django.test import override_settings
from rest_framework.test import APITestCase


class ModePaiementTests(APITestCase):
    @override_settings(PAYMENT_MODE="SANDBOX")
    def test_sandbox(self):
        r = self.client.get("/api/v1/paiements/mode")
        self.assertEqual((r.status_code, r.data), (200, {"mode": "SANDBOX", "paiementsReels": False}))

    @override_settings(PAYMENT_MODE="production")
    def test_reel(self):
        self.assertEqual(self.client.get("/api/v1/paiements/mode").data, {"mode": "PRODUCTION", "paiementsReels": True})
