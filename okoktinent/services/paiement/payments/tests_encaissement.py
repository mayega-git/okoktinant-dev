"""Section 1 : seul le livreur assigne a la livraison encaisse les especes de la commande."""
import os
import uuid
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from payments.models import Paiement
from payments.tests import _PUB, _jwt


@override_settings(JWT_PUBLIC_KEY=_PUB)
@patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "s2s"})
@patch("payments.services.publish_domain_event")
class EncaissementTests(APITestCase):
    def setUp(self):
        self.p = Paiement.objects.create(id_commande_ref=uuid.uuid4(), reference_transaction="TX-ENC1", cle_idempotence=uuid.uuid4(),
                                         montant_fcfa=2500, mode_paiement="ESPECES_LIVRAISON", operateur="ESPECES")
        self.livreur = str(uuid.uuid4())
        self.url = f"/api/v1/paiements/{self.p.id_paiement}/encaisser-especes"

    def _post(self, user, role, reponse_livraison):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(user, role)}")
        def appel(url, **kw):
            return reponse_livraison if "/livraisons/by-commande/" in url else (200, {})
        with patch("payments.services.call_internal_service", side_effect=appel) as m:
            r = self.client.post(self.url)
        return r.status_code, m

    def test_refus_autre_livreur_et_sans_livraison(self, _pub):
        assigne = (200, {"id_utilisateur_livreur": self.livreur, "statut_livraison": "EN_COURS"})
        self.assertEqual(self._post(str(uuid.uuid4()), "LIVREUR", assigne)[0], 403)
        self.assertEqual(self._post(self.livreur, "LIVREUR", (404, {}))[0], 403)
        self.assertEqual(self._post(self.livreur, "LIVREUR", (503, {}))[0], 503)
        annulee = (200, {"id_utilisateur_livreur": self.livreur, "statut_livraison": "ANNULEE"})
        self.assertEqual(self._post(self.livreur, "LIVREUR", annulee)[0], 409)
        self.p.refresh_from_db()
        self.assertEqual(self.p.statut_paiement, "EN_ATTENTE")

    def test_livreur_assigne(self, _pub):
        assigne = (200, {"id_utilisateur_livreur": self.livreur, "statut_livraison": "EN_COURS"})
        self.assertEqual(self._post(self.livreur, "LIVREUR", assigne)[0], 200)

    def test_admin_sans_verification_de_livraison(self, _pub):
        code, m = self._post(str(uuid.uuid4()), "ADMIN", (404, {}))
        self.assertEqual(code, 200)
        self.assertFalse(any("/livraisons/by-commande/" in c.args[0] for c in m.call_args_list))
