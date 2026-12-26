"""R43 : jeton interne propre a chaque service, restriction des routes internes sensibles par appelant."""
import hashlib
import os
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from okok_common.events import call_internal_service
from shop.models import Commande

JETONS = {"livraison": "jeton-livraison-test", "paiement": "jeton-paiement-test", "auth": "jeton-auth-test"}
ACCEPTES = ",".join(f"{n}:{hashlib.sha256(j.encode()).hexdigest()}" for n, j in JETONS.items())


class JetonsInternesTests(TestCase):
    def setUp(self):
        self.cmd = Commande.objects.create(reference="OKK-INT1", montant_produits=1000, montant_total=1000, mode_remise="RETRAIT",
                                           id_creneau_ref=uuid.uuid4(), expire_reservation_a=timezone.now())
        self.url = f"/internal/commandes/{self.cmd.id_commande}/payment-info"  # reservee a paiement

    def _get(self, jeton):
        return self.client.get(self.url, HTTP_X_INTERNAL_SERVICE_TOKEN=jeton).status_code

    @patch.dict(os.environ, {"INTERNAL_TOKENS_ACCEPTES": ACCEPTES, "INTERNAL_SERVICE_TOKEN": "commun"})
    def test_jetons_separes(self):
        self.assertEqual(self._get(JETONS["paiement"]), 200)
        self.assertEqual(self._get(JETONS["livraison"]), 403)  # service connu, mais pas autorise sur cette route
        self.assertEqual(self._get("commun"), 403)  # l'ancien jeton commun n'est plus accepte
        self.assertEqual(self._get("inconnu"), 403)
        self.assertEqual(self._get(""), 403)
        # verify-pin : reservee a livraison
        pin = f"/internal/commandes/{self.cmd.id_commande}/verify-pin"
        poster = lambda j: self.client.post(pin, {"codePin": "0000"}, content_type="application/json", HTTP_X_INTERNAL_SERVICE_TOKEN=j).status_code
        self.assertNotEqual(poster(JETONS["livraison"]), 403)
        self.assertEqual(poster(JETONS["paiement"]), 403)

    @patch.dict(os.environ, {"INTERNAL_TOKENS_ACCEPTES": "", "INTERNAL_SERVICE_TOKEN": "commun"})
    def test_transition_jeton_commun(self):
        self.assertEqual(self._get("commun"), 200)
        self.assertEqual(self._get(JETONS["paiement"]), 403)

    @patch.dict(os.environ, {"INTERNAL_TOKEN": "mon-jeton", "INTERNAL_SERVICE_TOKEN": "commun"})
    def test_jeton_envoye_est_celui_du_service(self):
        with patch("urllib.request.urlopen", side_effect=OSError("pas de reseau")) as ouvrir:
            call_internal_service("http://x/internal/y", method="GET")
        self.assertEqual(ouvrir.call_args.args[0].get_header("X-internal-service-token"), "mon-jeton")
