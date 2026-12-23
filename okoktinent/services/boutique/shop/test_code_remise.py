"""Nouveau code de remise affiche au proprietaire de la commande."""
import uuid

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from shop.models import Commande
from shop.services import BoutiqueService
from shop.tests import _PUB, _jwt


@override_settings(JWT_PUBLIC_KEY=_PUB)
class CodeRemiseTests(APITestCase):
    def setUp(self):
        self.owner = str(uuid.uuid4())
        self.cmd = Commande.objects.create(
            reference="OKK-PIN", id_client_ref=self.owner, statut_commande="CONFIRMEE",
            montant_produits=1500, montant_total=1500,
            id_creneau_ref=uuid.uuid4(), expire_reservation_a=timezone.now(),
        )
        self.url = f"/api/v1/commandes/{self.cmd.pk}/code-remise"

    def _as(self, user_id, role="CLIENT"):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(user_id, role)}")
        return self.client.post(self.url)

    def test_owner_gets_a_new_working_code(self):
        first = self._as(self.owner).data["codeRemise"]
        second = self._as(self.owner).data["codeRemise"]
        self.assertRegex(second, r"^\d{4}$")
        self.cmd.refresh_from_db()
        self.assertTrue(BoutiqueService.verify_pin(cmd=self.cmd, code_pin=second))
        if first != second:
            self.assertFalse(BoutiqueService.verify_pin(cmd=self.cmd, code_pin=first))

    def test_nobody_else_can_get_it(self):
        for role in ("CLIENT", "LIVREUR", "FOURNISSEUR", "ADMIN"):
            self.assertEqual(self._as(str(uuid.uuid4()), role).status_code, 404, role)

    def test_anonymous_is_refused(self):
        self.client.credentials()
        self.assertIn(self.client.post(self.url).status_code, (401, 403))

    def test_refused_outside_delivery_window(self):
        for statut in ("EN_ATTENTE_PAIEMENT", "LIVREE", "ANNULEE", "EXPIREE"):
            Commande.objects.filter(pk=self.cmd.pk).update(statut_commande=statut)
            self.assertEqual(self._as(self.owner).status_code, 409, statut)
