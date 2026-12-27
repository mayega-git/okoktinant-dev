"""Rendu des messages : variable absente rendue vide, lien de suivi (R32) ajoute au message de commande."""
from django.test import SimpleTestCase

from notifications.services import DEFAULT_TEMPLATES, _render_safe


class RenduTests(SimpleTestCase):
    def test_variable_absente_rendue_vide(self):
        self.assertEqual(_render_safe("Commande {reference}.{suivi}", {"reference": "OKK-1"}, "X"), "Commande OKK-1.")

    def test_message_de_commande_avec_et_sans_lien(self):
        corps = DEFAULT_TEMPLATES[("COMMANDE_CREEE", "fr", "SMS")][1]
        sans = _render_safe(corps, {"reference": "OKK-1", "montant": "1000", "suivi": ""}, "COMMANDE_CREEE")
        avec = _render_safe(corps, {"reference": "OKK-1", "montant": "1000", "suivi": " Suivi : https://x/suivi/1#j"}, "COMMANDE_CREEE")
        self.assertTrue(sans.endswith("sous 15 min."))
        self.assertTrue(avec.endswith("Suivi : https://x/suivi/1#j"))
