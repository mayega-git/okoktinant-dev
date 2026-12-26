"""R21 : journal d'audit en ajout seul, avec auteur, pour les ecritures du personnel."""
import uuid

from django.test import override_settings
from rest_framework.test import APITestCase

from okok_common.audit import JournalImmuableError
from shop.models import Fournisseur, JournalAudit, Menu, Produit
from shop.tests import _PUB, _jwt


@override_settings(JWT_PUBLIC_KEY=_PUB)
class JournalAuditTests(APITestCase):
    def setUp(self):
        f = Fournisseur.objects.create(id_utilisateur_ref=uuid.uuid4(), nom_etablissement="Cuisine A", telephone="+237690000501")
        self.p = Produit.objects.create(menu=Menu.objects.create(nom="Okok", categorie="OKOK"), fournisseur=f, nom="Okok portion",
                                        prix_fcfa=1500, poids_net_g=450, stock_disponible=5)
        self.admin = str(uuid.uuid4())
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(self.admin, 'ADMIN')}")

    def test_changement_de_prix_trace_avec_auteur_et_ancien_prix(self):
        r = self.client.patch(f"/api/v1/produits/{self.p.id_produit}", {"prixFcfa": 1800}, format="json", HTTP_X_REAL_IP="10.0.0.7")
        self.assertEqual(r.status_code, 200)
        ligne = JournalAudit.objects.get()
        self.assertEqual((str(ligne.auteur_ref), ligne.role_auteur, ligne.adresse_ip), (self.admin, "ADMIN", "10.0.0.7"))
        self.assertEqual(ligne.avant["prix_fcfa"], "1500")
        self.assertEqual(ligne.donnees["corps"]["prixFcfa"], 1800)
        self.assertEqual(ligne.donnees["cible"]["id_produit"], str(self.p.id_produit))
        self.assertIn("PATCH", ligne.action)

    def test_echec_lecture_et_client_non_traces(self):
        self.client.patch(f"/api/v1/produits/{uuid.uuid4()}", {"prixFcfa": 1}, format="json")  # 404
        self.client.get("/api/v1/produits")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'CLIENT')}")
        self.client.post("/api/v1/panier/lignes", {"idProduit": str(self.p.id_produit), "quantite": 1}, format="json")
        self.assertFalse(JournalAudit.objects.exists())

    def test_secrets_masques(self):
        self.client.patch(f"/api/v1/produits/{self.p.id_produit}", {"prixFcfa": 1600, "motDePasse": "x", "codePin": "1234"}, format="json")
        corps = JournalAudit.objects.get().donnees["corps"]
        self.assertEqual((corps["motDePasse"], corps["codePin"]), ("***", "***"))

    def test_journal_non_modifiable_ni_supprimable(self):
        self.client.patch(f"/api/v1/produits/{self.p.id_produit}", {"prixFcfa": 1700}, format="json")
        ligne = JournalAudit.objects.get()
        ligne.action = "falsifie"
        with self.assertRaises(JournalImmuableError):
            ligne.save()
        with self.assertRaises(JournalImmuableError):
            ligne.delete()
        with self.assertRaises(JournalImmuableError):
            JournalAudit.objects.filter(pk=ligne.pk).update(action="x")
        with self.assertRaises(JournalImmuableError):
            JournalAudit.objects.all().delete()
        self.assertNotEqual(JournalAudit.objects.get().action, "falsifie")

    def test_lecture_reservee_admin(self):
        self.client.patch(f"/api/v1/produits/{self.p.id_produit}", {"prixFcfa": 1700}, format="json")
        r = self.client.get(f"/api/v1/admin/audit?auteur={self.admin}")
        self.assertEqual((r.status_code, len(r.data["data"])), (200, 1))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'FOURNISSEUR')}")
        self.assertEqual(self.client.get("/api/v1/admin/audit").status_code, 403)
