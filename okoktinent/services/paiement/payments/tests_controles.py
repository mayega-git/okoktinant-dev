"""Section 1 : paiement refuse si Boutique ne repond pas ; montant et devise du webhook controles."""
import json
import os
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from payments.models import Paiement
from payments.tests import _PUB, _jwt, _sign

SECRETS = {"MOMO_WEBHOOK_SECRET": "momo-secret-test", "INTERNAL_SERVICE_TOKEN": "s2s-test"}


@override_settings(JWT_PUBLIC_KEY=_PUB)
@patch.dict(os.environ, SECRETS)
@patch("payments.services.publish_domain_event")
@patch("payments.services.call_internal_service")
class ControlesPaiementTests(APITestCase):
    def _initier(self, mock_internal, code=200):
        cmd = str(uuid.uuid4())
        mock_internal.return_value = (code, {"idCommande": cmd, "idClientRef": None, "montantTotal": "3000",
                                             "statutCommande": "EN_ATTENTE_PAIEMENT",
                                             "expireReservationA": (timezone.now() + timedelta(minutes=10)).isoformat()})
        return self.client.post("/api/v1/paiements", {"idCommande": cmd, "montantFcfa": 3000, "operateur": "MTN_MOMO",
                                                      "telPayeur": "+237690000111"}, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()), format="json")

    def test_boutique_injoignable_aucun_paiement(self, mock_internal, _pub):
        for code in (503, 500, 0):
            self.assertEqual(self._initier(mock_internal, code).status_code, 503)
        self.assertFalse(Paiement.objects.exists())

    def _webhook(self, payload):
        ts = str(int(timezone.now().timestamp()))
        raw = json.dumps(payload).encode()
        return self.client.post("/api/v1/webhooks/momo", data=raw, content_type="application/json",
                                HTTP_X_SIGNATURE_HMAC=_sign(b"momo-secret-test", ts, raw), HTTP_X_WEBHOOK_TIMESTAMP=ts)

    def test_webhook_succes_sans_montant_ou_mauvaise_devise(self, mock_internal, _pub):
        ref = self._initier(mock_internal).data["reference_transaction"]
        base = {"referenceTransaction": ref, "statut": "SUCCES"}
        self.assertEqual(self._webhook({**base, "idEvenementOperateur": "e1"}).status_code, 422)
        self.assertEqual(self._webhook({**base, "idEvenementOperateur": "e2", "montantFcfa": 3000, "devise": "EUR"}).status_code, 409)
        self.assertEqual(self._webhook({**base, "idEvenementOperateur": "e3", "montantFcfa": 2999}).status_code, 409)
        self.assertEqual(Paiement.objects.get().statut_paiement, "EN_ATTENTE")
        r = self._webhook({**base, "idEvenementOperateur": "e4", "montantFcfa": 3000, "devise": "XAF"})
        self.assertEqual((r.status_code, r.data["statut_paiement"]), (200, "PAYE"))
