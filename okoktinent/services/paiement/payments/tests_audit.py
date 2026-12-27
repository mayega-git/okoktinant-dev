"""R21 : remboursements et encaissements traces avec leur auteur, journal en ajout seul."""
import os
import uuid
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APITestCase

from payments.models import JournalAudit, Paiement
from payments.tests import _PUB, _jwt


def _paiement(**kw):
    base = dict(id_commande_ref=uuid.uuid4(), reference_transaction=f"TX-{uuid.uuid4().hex[:10]}", cle_idempotence=uuid.uuid4(),
                montant_fcfa=2000, mode_paiement="MOBILE_MONEY", operateur="SANDBOX", statut_paiement="PAYE")
    base.update(kw)
    return Paiement.objects.create(**base)


@override_settings(JWT_PUBLIC_KEY=_PUB, PAYMENT_MODE="SANDBOX")
@patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "s2s-audit"})
@patch("payments.services.call_internal_service", return_value=(200, {}))
@patch("payments.services.publish_domain_event")
class AuditPaiementTests(APITestCase):
    def test_remboursement_admin_trace(self, *_):
        admin = str(uuid.uuid4())
        p = _paiement()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin, 'ADMIN')}")
        r = self.client.post(f"/api/v1/paiements/{p.id_paiement}/rembourser", {"montantFcfa": 500, "motif": "Plat froid"}, format="json")
        self.assertIn(r.status_code, (200, 202))
        ligne = JournalAudit.objects.get()
        self.assertEqual((str(ligne.auteur_ref), ligne.role_auteur), (admin, "ADMIN"))
        self.assertEqual(ligne.donnees["corps"], {"montantFcfa": 500, "motif": "Plat froid"})
        self.assertEqual(ligne.donnees["cible"]["id_paiement"], str(p.id_paiement))

    def test_encaissement_especes_trace_avec_le_livreur(self, _evenement, appel_interne):
        livreur = str(uuid.uuid4())
        # Seul le livreur assigne peut encaisser : livraison renvoie la course a son nom.
        assignee = (200, {"id_utilisateur_livreur": livreur, "statut_livraison": "EN_COURS"})
        appel_interne.side_effect = lambda url, **kw: assignee if "/livraisons/by-commande/" in url else (200, {})
        p = _paiement(mode_paiement="ESPECES_LIVRAISON", operateur="ESPECES", statut_paiement="EN_ATTENTE")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(livreur, 'LIVREUR')}")
        r = self.client.post(f"/api/v1/paiements/{p.id_paiement}/encaisser-especes")
        self.assertEqual(r.status_code, 200, r.data)
        ligne = JournalAudit.objects.get()
        self.assertEqual((str(ligne.auteur_ref), ligne.role_auteur), (livreur, "LIVREUR"))
        self.assertIn("encaisser", ligne.chemin)

    def test_remboursement_interne_trace_comme_service(self, *_):
        p = _paiement()
        r = self.client.post("/internal/paiements/refund", {"idCommande": str(p.id_commande_ref), "motif": "Annulation"},
                             format="json", HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-audit")
        self.assertIn(r.status_code, (200, 202))
        ligne = JournalAudit.objects.get()
        self.assertEqual((ligne.auteur_ref, ligne.role_auteur), (None, "SERVICE"))

    def test_lecture_admin(self, *_):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'ADMIN')}")
        self.assertEqual(self.client.get("/api/v1/paiements/audit").status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(str(uuid.uuid4()), 'LIVREUR')}")
        self.assertEqual(self.client.get("/api/v1/paiements/audit").status_code, 403)
