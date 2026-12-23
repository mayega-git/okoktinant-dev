"""Validation des avis et confidentialite de la lecture publique."""
import uuid

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from shop.models import Commande, Fournisseur, LigneCommande, Menu, Produit
from shop.tests import _PUB, _jwt


@override_settings(JWT_PUBLIC_KEY=_PUB)
class ReviewValidationTests(APITestCase):
    def setUp(self):
        self.client_id = str(uuid.uuid4())
        fournisseur = Fournisseur.objects.create(id_utilisateur_ref=uuid.uuid4(), nom_etablissement="F", telephone="+237690000002")
        menu = Menu.objects.create(nom="M", categorie="OKOK")
        self.prod = Produit.objects.create(
            menu=menu, fournisseur=fournisseur, nom="P", prix_fcfa=1500, poids_net_g=300,
            stock_disponible=5, statut_publication="PUBLIE",
        )
        self.cmd = Commande.objects.create(
            reference="OKK-AVIS", id_client_ref=self.client_id, statut_commande="LIVREE",
            montant_produits=1500, montant_total=1500,
            id_creneau_ref=uuid.uuid4(), expire_reservation_a=timezone.now(),
        )
        LigneCommande.objects.create(commande=self.cmd, produit=self.prod, quantite=1, nom_produit_snapshot="P", prix_unitaire_snapshot=1500, sous_total=1500)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(self.client_id, 'CLIENT')}")
        self.url = f"/api/v1/produits/{self.prod.pk}/avis"

    def _post(self, **extra):
        return self.client.post(self.url, {"idCommande": str(self.cmd.pk), "note": 4, **extra}, format="json")

    def test_rejects_non_integer_note(self):
        for note in (4.7, True, 0, 6, "4.5"):
            self.assertEqual(self._post(note=note).status_code, 422, note)

    def test_rejects_comment_over_1000_characters(self):
        self.assertEqual(self._post(commentaire="a" * 1001).status_code, 422)

    def test_null_comment_is_stored_empty(self):
        r = self._post(commentaire=None)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["commentaire"], "")

    def test_withdrawn_product_cannot_be_reviewed(self):
        Produit.objects.filter(pk=self.prod.pk).update(statut_publication="RETIRE")
        self.assertEqual(self._post().status_code, 404)

    def test_public_list_hides_the_order(self):
        self.assertEqual(self._post(commentaire="Bon").status_code, 201)
        self.client.credentials()
        item = self.client.get(self.url).data["data"][0]
        self.assertNotIn("commande", item)
