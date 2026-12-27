"""R32 : suivi visiteur par lien secret (jeton de 192 bits), la reference seule ne suffit pas."""
import os
import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from shop.models import Commande
from shop.services import texte_lien_suivi


def _cmd(**kw):
    base = dict(reference=f"OKK-{uuid.uuid4().hex[:6]}", montant_produits=1000, montant_total=1000, mode_remise="RETRAIT",
                id_creneau_ref=uuid.uuid4(), expire_reservation_a=timezone.now(), tel_visiteur="+237690555111")
    base.update(kw)
    return Commande.objects.create(**base)


@patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "s2s-suivi"})
class LienSuiviTests(TestCase):
    def test_jeton_aleatoire_unique_et_assez_long(self):
        a, b = _cmd(), _cmd()
        self.assertNotEqual(a.jeton_suivi, b.jeton_suivi)
        self.assertGreaterEqual(len(a.jeton_suivi), 32)  # 24 octets en base64 url : 192 bits

    def test_route_interne_de_verification(self):
        cmd = _cmd()
        url = f"/internal/commandes/{cmd.id_commande}/verifier-suivi"
        h = {"HTTP_X_INTERNAL_SERVICE_TOKEN": "s2s-suivi"}
        self.assertTrue(self.client.post(url, {"jeton": cmd.jeton_suivi}, content_type="application/json", **h).json()["valide"])
        self.assertFalse(self.client.post(url, {"jeton": "faux"}, content_type="application/json", **h).json()["valide"])
        self.assertFalse(self.client.post(url, {}, content_type="application/json", **h).json()["valide"])
        inconnue = f"/internal/commandes/{uuid.uuid4()}/verifier-suivi"
        self.assertFalse(self.client.post(inconnue, {"jeton": cmd.jeton_suivi}, content_type="application/json", **h).json()["valide"])
        self.assertEqual(self.client.post(url, {"jeton": cmd.jeton_suivi}, content_type="application/json").status_code, 403)

    def test_suivi_public_sans_jeton_ou_avec_reference_refuse(self):
        cmd = _cmd()
        self.assertEqual(self.client.get("/api/v1/commandes/suivi").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/commandes/suivi?reference={cmd.reference}&telephone=%2B237690555111").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/commandes/suivi", HTTP_X_SUIVI_TOKEN="x" * 32).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/commandes/{cmd.id_commande}/livraison", HTTP_X_SUIVI_TOKEN="x" * 32).status_code, 404)

    def test_lien_dans_le_message_seulement_si_adresse_configuree(self):
        cmd = _cmd()
        with override_settings(FRONTEND_BASE_URL=""):
            self.assertEqual(texte_lien_suivi(cmd), "")
        with override_settings(FRONTEND_BASE_URL="https://okok.example/"):
            self.assertEqual(texte_lien_suivi(cmd), f" Suivi : https://okok.example/suivi/{cmd.id_commande}#{cmd.jeton_suivi}")
