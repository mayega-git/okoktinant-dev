"""Especes a la livraison : la commande est confirmee des le choix des especes (module separe)."""
import os
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from payments import tests as base_tests
from payments.models import Paiement


def _info(cmd_id, client_id, statut="EN_ATTENTE_PAIEMENT"):
    return {
        "idCommande": cmd_id,
        "idClientRef": client_id,
        "montantTotal": "5000",
        "statutCommande": statut,
        "expireReservationA": (timezone.now() + timedelta(minutes=10)).isoformat(),
    }


@override_settings(JWT_PUBLIC_KEY=base_tests._PUB, PAYMENT_MODE="SANDBOX")
@patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "s2s-test"})
class EspecesConfirmeCommandeTests(APITestCase):
    def setUp(self):
        self.client_id = str(uuid.uuid4())
        self.cmd_id = str(uuid.uuid4())
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {base_tests._jwt(self.client_id, 'CLIENT')}")

    def _payer(self):
        return self.client.post(
            "/api/v1/paiements",
            {"idCommande": self.cmd_id, "montantFcfa": 5000, "operateur": "ESPECES"},
            HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
            format="json",
        )

    def _boutique(self, statut_info="EN_ATTENTE_PAIEMENT", code_confirmation=200):
        def repondre(url, **kwargs):
            if url.endswith("/payment-info"):
                return 200, _info(self.cmd_id, self.client_id, statut_info)
            if url.endswith("/payment-confirmed"):
                return code_confirmation, {"ok": code_confirmation == 200}
            return 200, {}
        return repondre

    @patch("payments.services.call_internal_service")
    def test_choix_especes_confirme_la_commande(self, mock_internal):
        mock_internal.side_effect = self._boutique()
        r = self._payer()
        self.assertEqual((r.status_code, r.data["statut_paiement"]), (201, "EN_ATTENTE"))
        urls = [c.args[0] for c in mock_internal.call_args_list]
        self.assertTrue(any(u.endswith(f"/commandes/{self.cmd_id}/payment-confirmed") for u in urls))

    @patch("payments.services.call_internal_service")
    def test_boutique_en_erreur_rien_n_est_enregistre(self, mock_internal):
        mock_internal.side_effect = self._boutique(code_confirmation=503)
        self.assertEqual(self._payer().status_code, 503)
        self.assertFalse(Paiement.objects.filter(id_commande_ref=self.cmd_id).exists())

    @patch("payments.services.call_internal_service")
    def test_commande_expiree_entre_temps(self, mock_internal):
        mock_internal.side_effect = self._boutique(code_confirmation=409)
        self.assertEqual(self._payer().status_code, 409)
        self.assertFalse(Paiement.objects.filter(id_commande_ref=self.cmd_id).exists())

    @patch("payments.services.call_internal_service")
    def test_reprise_apres_reponse_perdue(self, mock_internal):
        # Boutique a confirme mais la reponse n'est pas arrivee : le nouvel essai est accepte une fois.
        mock_internal.side_effect = self._boutique(statut_info="CONFIRMEE")
        self.assertEqual(self._payer().status_code, 201)
        self.assertEqual(self._payer().status_code, 409)

    @patch("payments.services.call_internal_service")
    def test_mobile_money_sur_commande_confirmee_reste_refuse(self, mock_internal):
        mock_internal.side_effect = self._boutique(statut_info="CONFIRMEE")
        r = self.client.post(
            "/api/v1/paiements",
            {"idCommande": self.cmd_id, "montantFcfa": 5000, "operateur": "MTN_MOMO", "telPayeur": "+237690000111"},
            HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
            format="json",
        )
        self.assertEqual(r.status_code, 409)

    @patch("payments.services.call_internal_service")
    def test_annulation_avant_encaissement_clot_le_paiement(self, mock_internal):
        mock_internal.side_effect = self._boutique()
        id_paiement = self._payer().data["id_paiement"]
        self.client.credentials()
        r = self.client.post(
            "/internal/paiements/refund", {"idCommande": self.cmd_id, "motif": "Annulation"},
            format="json", HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-test",
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Paiement.objects.get(id_paiement=id_paiement).statut_paiement, "ECHOUE")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {base_tests._jwt(str(uuid.uuid4()), 'LIVREUR')}")
        self.assertEqual(self.client.post(f"/api/v1/paiements/{id_paiement}/encaisser-especes").status_code, 409)
