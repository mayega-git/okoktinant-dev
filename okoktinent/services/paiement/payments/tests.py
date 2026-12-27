import hashlib
import hmac
import json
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

from payments.models import EcritureComptable, EvenementOutbox, Paiement

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIV = _KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
_PUB = _KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def _jwt(sub: str, role: str) -> str:
    now = timezone.now()
    return jwt.encode(
        {"iss": "okoktinent-auth", "sub": sub, "role": role, "jti": str(uuid.uuid4()), "token_type": "access", "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=15)).timestamp())},
        _PRIV,
        algorithm="RS256",
    )


def _sign(secret: bytes, ts: str, raw: bytes) -> str:
    return hmac.new(secret, f"{ts}.".encode("utf-8") + raw, hashlib.sha256).hexdigest()


@override_settings(JWT_PUBLIC_KEY=_PUB, PAYMENT_MODE="SANDBOX")
class PaiementTests(APITestCase):
    @patch.dict(os.environ, {"MOMO_WEBHOOK_SECRET": "momo-secret-test", "OM_WEBHOOK_SECRET": "om-secret-test", "INTERNAL_SERVICE_TOKEN": "s2s-test"})
    @patch("payments.services.call_internal_service")
    def test_payment_validation_webhook_antireplay_outbox_cash_and_refund(self, mock_internal):
        client_id = str(uuid.uuid4())
        cmd_id = str(uuid.uuid4())
        mock_internal.return_value = (200, {
            "idCommande": cmd_id,
            "idClientRef": client_id,
            "montantTotal": "5000",
            "statutCommande": "EN_ATTENTE_PAIEMENT",
            "expireReservationA": (timezone.now() + timedelta(minutes=10)).isoformat(),
        })

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(client_id, 'CLIENT')}")
        # Amount mismatch against Boutique order -> 422
        r_bad_amt = self.client.post(
            "/api/v1/paiements",
            {"idCommande": cmd_id, "montantFcfa": 100, "operateur": "MTN_MOMO", "telPayeur": "+237690000111"},
            HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
            format="json",
        )
        self.assertEqual(r_bad_amt.status_code, 422)

        r_init = self.client.post(
            "/api/v1/paiements",
            {"idCommande": cmd_id, "montantFcfa": 5000, "operateur": "MTN_MOMO", "telPayeur": "+237690000111"},
            HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
            format="json",
        )
        self.assertEqual(r_init.status_code, 202)
        p_id = r_init.data["id_paiement"]
        ref_tx = r_init.data["reference_transaction"]

        # GET /paiements/{id} owner -> 200; other client -> 403
        self.assertEqual(self.client.get(f"/api/v1/paiements/{p_id}").status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'CLIENT')}")
        self.assertEqual(self.client.get(f"/api/v1/paiements/{p_id}").status_code, 403)

        # Cross-operator webhook (OM on MTN_MOMO tx) -> 409
        self.client.credentials()
        now_ts = str(int(timezone.now().timestamp()))
        payload = {"idEvenementOperateur": "evt-momo-1", "referenceTransaction": ref_tx, "statut": "SUCCES", "montantFcfa": 5000}
        raw = json.dumps(payload).encode("utf-8")
        sig_om = _sign(b"om-secret-test", now_ts, raw)
        self.assertEqual(
            self.client.post("/api/v1/webhooks/om", data=raw, content_type="application/json", HTTP_X_SIGNATURE_HMAC=sig_om, HTTP_X_WEBHOOK_TIMESTAMP=now_ts).status_code,
            409,
        )

        # Invalid/expired HMAC -> 401
        self.assertEqual(
            self.client.post("/api/v1/webhooks/momo", data=raw, content_type="application/json", HTTP_X_SIGNATURE_HMAC="bad", HTTP_X_WEBHOOK_TIMESTAMP=now_ts).status_code,
            401,
        )

        # Valid HMAC -> 200 & Outbox retry scheduled when Boutique returns 503 (C-02)
        mock_internal.return_value = (503, {"detail": "down"})
        sig_momo = _sign(b"momo-secret-test", now_ts, raw)
        r_ok = self.client.post("/api/v1/webhooks/momo", data=raw, content_type="application/json", HTTP_X_SIGNATURE_HMAC=sig_momo, HTTP_X_WEBHOOK_TIMESTAMP=now_ts)
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.data["statut_paiement"], "PAYE")
        self.assertEqual(EvenementOutbox.objects.first().statut_publication, "EN_ATTENTE")
        self.assertEqual(EcritureComptable.objects.count(), 2)

        # Replay same event -> 409
        self.assertEqual(
            self.client.post("/api/v1/webhooks/momo", data=raw, content_type="application/json", HTTP_X_SIGNATURE_HMAC=sig_momo, HTTP_X_WEBHOOK_TIMESTAMP=now_ts).status_code,
            409,
        )

        # Internal refund -> 200 in SANDBOX
        r_ref = self.client.post("/internal/paiements/refund", {"idCommande": cmd_id, "motif": "Annulation"}, HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-test", format="json")
        self.assertEqual(r_ref.status_code, 200)
        self.assertEqual(r_ref.data["statut_remboursement"], "EFFECTUE")

        # Cash-on-delivery encaisser-especes notifies Boutique + Admin refund
        cmd_cash = str(uuid.uuid4())
        mock_internal.return_value = (200, {
            "idCommande": cmd_cash,
            "idClientRef": client_id,
            "montantTotal": "3000",
            "statutCommande": "EN_ATTENTE_PAIEMENT",
            "expireReservationA": (timezone.now() + timedelta(minutes=10)).isoformat(),
        })
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(client_id, 'CLIENT')}")
        rcash = self.client.post("/api/v1/paiements", {"idCommande": cmd_cash, "montantFcfa": 3000, "operateur": "ESPECES"}, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()), format="json")
        self.assertEqual(rcash.status_code, 201)
        cash_pid = rcash.data["id_paiement"]

        # Seul le livreur assigne a la livraison encaisse (un autre livreur : 403)
        livreur_id = str(uuid.uuid4())
        mock_internal.return_value = (200, {"ok": True, "id_utilisateur_livreur": livreur_id, "statut_livraison": "EN_COURS"})
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'LIVREUR')}")
        self.assertEqual(self.client.post(f"/api/v1/paiements/{cash_pid}/encaisser-especes").status_code, 403)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(livreur_id, 'LIVREUR')}")
        r_enc = self.client.post(f"/api/v1/paiements/{cash_pid}/encaisser-especes")
        self.assertEqual(r_enc.status_code, 200)
        self.assertEqual(r_enc.data["statut_paiement"], "PAYE")
        self.assertTrue(any("/payment-confirmed" in c[0][0] for c in mock_internal.call_args_list))

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'ADMIN')}")
        self.assertEqual(self.client.post(f"/api/v1/paiements/{cash_pid}/rembourser", {"montantFcfa": 0}, format="json").status_code, 422)
        self.assertEqual(self.client.post(f"/api/v1/paiements/{cash_pid}/rembourser", {"montantFcfa": 1500, "motif": "Partiel"}, format="json").status_code, 200)

        # B-12 & B-13 : Visitor payment polling by ?telephone + ADMIN list + internal by-commande
        self.client.credentials()
        cmd_vis = str(uuid.uuid4())
        mock_internal.return_value = (200, {
            "idCommande": cmd_vis,
            "idClientRef": None,
            "telDestinataire": "+237690777888",
            "montantTotal": "2500",
            "statutCommande": "EN_ATTENTE_PAIEMENT",
            "expireReservationA": (timezone.now() + timedelta(minutes=10)).isoformat(),
        })
        r_vis = self.client.post("/api/v1/paiements", {"idCommande": cmd_vis, "montantFcfa": 2500, "operateur": "MTN_MOMO", "telPayeur": "+237690777888"}, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()), format="json")
        v_pid = r_vis.data["id_paiement"]
        self.assertEqual(self.client.get(f"/api/v1/paiements/{v_pid}").status_code, 404)
        # R32 : le telephone ne suffit plus ; le jeton du lien de suivi est verifie par Boutique
        self.assertEqual(self.client.get(f"/api/v1/paiements/{v_pid}?telephone=%2B237690777888").status_code, 404)
        with patch("okok_common.suivi.call_internal_service", return_value=(200, {"valide": False})):
            self.assertEqual(self.client.get(f"/api/v1/paiements/{v_pid}", HTTP_X_SUIVI_TOKEN="mauvais").status_code, 404)
        with patch("okok_common.suivi.call_internal_service", return_value=(200, {"valide": True})) as verif:
            self.assertEqual(self.client.get(f"/api/v1/paiements/{v_pid}", HTTP_X_SUIVI_TOKEN="bon-jeton").status_code, 200)
        self.assertTrue(verif.call_args.args[0].endswith(f"/commandes/{cmd_vis}/verifier-suivi"))
        self.assertEqual(verif.call_args.kwargs["payload"], {"jeton": "bon-jeton"})
        with patch("okok_common.suivi.call_internal_service", return_value=(503, {})):
            self.assertEqual(self.client.get(f"/api/v1/paiements/{v_pid}", HTTP_X_SUIVI_TOKEN="bon-jeton").status_code, 404)
        self.assertEqual(self.client.get(f"/internal/paiements/by-commande/{cmd_vis}", HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-test").status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'ADMIN')}")
        self.assertGreaterEqual(len(self.client.get("/api/v1/paiements?statut=EN_ATTENTE").data["data"]), 1)


class OpenApiContractTests(APITestCase):
    """Garde-fou : le contrat Swagger doit rester exploitable par un développeur sans cahier d'analyse."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from drf_spectacular.generators import SchemaGenerator

        cls.schema = SchemaGenerator().get_schema(request=None, public=True)

    def _operations(self):
        for path, methods in self.schema["paths"].items():
            for method, op in methods.items():
                if method in {"get", "post", "put", "patch", "delete"}:
                    yield path, method, op

    def test_every_operation_has_a_french_summary_without_internal_codes(self):
        import re

        for path, method, op in self._operations():
            text = f"{op.get('summary', '')} {op.get('description', '')}"
            self.assertTrue(op.get("summary"), f"{method.upper()} {path} sans summary")
            self.assertIsNone(re.search(r"\b(UC-\d|B-\d)", text), f"{method.upper()} {path} contient un code interne")

    def test_every_write_operation_declares_a_request_body_unless_bodyless(self):
        bodyless = {
            "/api/v1/paiements/{id_paiement}/encaisser-especes",
            "/api/v1/notifications/{id_notification}/lire",
        }
        for path, method, op in self._operations():
            if method in {"post", "put", "patch"} and not any(path.rstrip("/").endswith(b.split("/")[-1]) for b in bodyless):
                self.assertIn("requestBody", op, f"{method.upper()} {path} sans corps de requête documenté")
