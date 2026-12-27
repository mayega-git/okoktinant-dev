"""R37 / R38 : quantites bornees, commandes non payees limitees par telephone et par adresse IP."""
import uuid
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from okok_common.exceptions import TooManyRequestsProblem
from shop.models import Commande, Fournisseur, Menu, Produit
from shop.services import _limiter_commandes_en_attente


class QuantitesTests(APITestCase):
    def setUp(self):
        f = Fournisseur.objects.create(id_utilisateur_ref=uuid.uuid4(), nom_etablissement="C", telephone="+237690000601")
        self.p = Produit.objects.create(menu=Menu.objects.create(nom="Okok", categorie="OKOK"), fournisseur=f, nom="Okok",
                                        prix_fcfa=1500, poids_net_g=450, stock_disponible=10000, statut_publication="PUBLIE")
        self.h = {}

    def _ajouter(self, q):
        r = self.client.post("/api/v1/panier/lignes", {"idProduit": str(self.p.id_produit), "quantite": q}, format="json", **self.h)
        if r.status_code == 200 and not self.h:
            self.h = {"HTTP_X_VISITOR_TOKEN": r.data["jeton_visiteur"]}
        return r

    def test_quantites_bornees(self):
        for q in (-1, 0, 10000, 21):
            self.assertEqual(self._ajouter(q).status_code, 422, q)
        self.assertEqual(self._ajouter(20).status_code, 200)
        self.assertEqual(self._ajouter(1).status_code, 422)  # cumul au-dela de 20


def _commande(**kw):
    base = dict(reference=f"OKK-{uuid.uuid4().hex[:8]}", montant_produits=1, montant_total=1, mode_remise="RETRAIT",
                id_creneau_ref=uuid.uuid4(), statut_commande="EN_ATTENTE_PAIEMENT",
                expire_reservation_a=timezone.now() + timedelta(minutes=10), tel_visiteur="+237690000777")
    base.update(kw)
    return Commande.objects.create(**base)


@override_settings(COMMANDES_EN_ATTENTE_MAX=3, OKOK_REDIS_CACHE=None)
class CommandesEnAttenteTests(APITestCase):
    def test_limite_par_telephone(self):
        for _ in range(2):
            _commande()
        _commande(statut_commande="CONFIRMEE")  # payee : ne compte pas
        _commande(expire_reservation_a=timezone.now() - timedelta(minutes=1))  # expiree : ne compte pas
        _limiter_commandes_en_attente(user_id=None, telephone="+237690000777", ip="")
        _commande()
        with self.assertRaises(TooManyRequestsProblem):
            _limiter_commandes_en_attente(user_id=None, telephone="+237690000777", ip="")
        _limiter_commandes_en_attente(user_id=None, telephone="+237690000888", ip="")

    def test_limite_par_compte(self):
        client = uuid.uuid4()
        for _ in range(3):
            _commande(id_client_ref=client, tel_visiteur="")
        with self.assertRaises(TooManyRequestsProblem):
            _limiter_commandes_en_attente(user_id=str(client), telephone="", ip="")

    @override_settings(COMMANDES_PAR_IP_MAX_15MIN=2)
    def test_limite_par_ip(self):
        redis = MagicMock()
        redis.incr.side_effect = [1, 2, 3]
        with override_settings(OKOK_REDIS_CACHE=redis):
            _limiter_commandes_en_attente(user_id=None, telephone="", ip="10.0.0.9")
            _limiter_commandes_en_attente(user_id=None, telephone="", ip="10.0.0.9")
            with self.assertRaises(TooManyRequestsProblem):
                _limiter_commandes_en_attente(user_id=None, telephone="", ip="10.0.0.9")
        redis.expire.assert_called_once_with("okok:commandes:ip:10.0.0.9", 900)
