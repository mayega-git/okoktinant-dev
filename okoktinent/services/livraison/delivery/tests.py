import os
import uuid
from datetime import timedelta
from unittest.mock import patch

from decimal import Decimal

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from delivery.models import CreneauHoraire, IncidentLivraison, Livraison, Livreur, ReservationCreneau, ZoneLivraison
from delivery.services import LivraisonService


def _DIMANCHE_MATIN():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime(2026, 12, 27, 8, 0, tzinfo=ZoneInfo("Africa/Douala"))

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIV = _KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
_PUB = _KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def _jwt(sub: str, role: str) -> str:
    now = timezone.now()
    return jwt.encode(
        {"iss": "okoktinent-auth", "sub": sub, "role": role, "jti": str(uuid.uuid4()), "token_type": "access", "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=15)).timestamp())},
        _PRIV,
        algorithm="RS256",
    )


@override_settings(JWT_PUBLIC_KEY=_PUB)
@patch("delivery.services._maintenant_local", _DIMANCHE_MATIN)  # R39 : horloge fixe, creneaux de semaine ouverts
class LivraisonTests(APITestCase):
    @patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "test-s2s-secret"})
    @patch("delivery.views.call_internal_service")
    @patch("delivery.services.call_internal_service")
    def test_slots_enf03_gps_pin_lockout_hotchain_incidents_and_cancel(self, mock_svc_int, mock_view_int):
        admin_id = str(uuid.uuid4())
        livreur_user_id = str(uuid.uuid4())
        client_id = str(uuid.uuid4())

        # 1. Zone & slots + overlap + patch constraints (UC-22)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        rz = self.client.post("/api/v1/zones", {"nomZone": "Bastos / Ngoa-Ekelle", "tarifFcfa": 1000}, format="json")
        self.assertEqual(rz.status_code, 201)
        zone = ZoneLivraison.objects.get(id_zone=rz.data["id_zone"])
        self.assertEqual(self.client.post("/api/v1/zones", {"nomZone": "Bastos / Ngoa-Ekelle", "tarifFcfa": 1000}, format="json").status_code, 409)

        rc1 = self.client.post("/api/v1/creneaux", {"jourSemaine": 2, "heureDebut": "12:00:00", "heureFin": "14:00:00", "capaciteMax": 1}, format="json")
        self.assertEqual(rc1.status_code, 201)
        self.assertEqual(self.client.post("/api/v1/creneaux", {"jourSemaine": 2, "heureDebut": "13:00:00", "heureFin": "15:00:00", "capaciteMax": 5}, format="json").status_code, 409)
        self.assertEqual(len(self.client.get("/api/v1/creneaux").data["data"]), 1)

        # 2. Internal endpoints: zone fee, livreur provision, slot reservation & TTL expiry reclamation
        self.client.credentials()
        self.assertEqual(int(self.client.get(f"/internal/zones/{zone.id_zone}", HTTP_X_INTERNAL_SERVICE_TOKEN="test-s2s-secret").data["tarif_fcfa"]), 1000)
        self.assertEqual(
            self.client.post("/internal/livreurs", {"idUtilisateur": livreur_user_id, "idZone": str(zone.id_zone), "nom": "Tchoupo", "telephone": "+237691111111"}, HTTP_X_INTERNAL_SERVICE_TOKEN="test-s2s-secret", format="json").status_code,
            201,
        )

        cmd_id = str(uuid.uuid4())
        r_res = self.client.post(f"/internal/creneaux/{rc1.data['id_creneau']}/reserve", {"idCommande": cmd_id, "ttlMin": 15}, HTTP_X_INTERNAL_SERVICE_TOKEN="test-s2s-secret", format="json")
        self.assertEqual(r_res.status_code, 201)
        self.assertEqual(self.client.post(f"/internal/creneaux/{rc1.data['id_creneau']}/reserve", {"idCommande": cmd_id, "ttlMin": 15}, HTTP_X_INTERNAL_SERVICE_TOKEN="test-s2s-secret", format="json").status_code, 200)
        # Cannot reduce capacity below active reservations -> 409
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        self.assertEqual(self.client.patch(f"/api/v1/creneaux/{rc1.data['id_creneau']}", {"statutCreneau": "INACTIF"}, format="json").status_code, 409)

        # Expired TTL reservation automatically reclaimed when another order reserves
        ReservationCreneau.objects.filter(id_commande_ref=cmd_id).update(expire_a=timezone.now() - timedelta(minutes=1))
        self.client.credentials()
        cmd_ok_id = str(uuid.uuid4())
        self.assertEqual(self.client.post(f"/internal/creneaux/{rc1.data['id_creneau']}/reserve", {"idCommande": cmd_ok_id, "ttlMin": 15}, HTTP_X_INTERNAL_SERVICE_TOKEN="test-s2s-secret", format="json").status_code, 201)

        # 3. Auto-create Livraison via internal route + ENF-03 driver race + GPS + Tracking privacy
        rl1 = self.client.post(
            "/internal/livraisons",
            {"idCommande": cmd_ok_id, "referenceCommande": "OKK-LIVE1", "idClientRef": client_id, "idCreneauRef": rc1.data["id_creneau"], "idZoneRef": str(zone.id_zone), "telDestinataire": "+237690000111"},
            HTTP_X_INTERNAL_SERVICE_TOKEN="test-s2s-secret",
            format="json",
        )
        self.assertEqual(rl1.status_code, 201)
        liv1_id = rl1.data["id_livraison"]
        cr = CreneauHoraire.objects.get(id_creneau=rc1.data["id_creneau"])
        liv2 = Livraison.objects.create(id_commande_ref=uuid.uuid4(), reference_commande="OKK-LIVE2", creneau=cr, zone=zone)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(livreur_user_id, 'LIVREUR')}")
        self.assertEqual(len(self.client.get("/api/v1/livraisons/disponibles").data["data"]), 2)
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv1_id}/accepter").status_code, 200)
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv2.id_livraison}/accepter").status_code, 409)

        # GPS bounds check + valid position transitions ASSIGNEE -> EN_COURS
        mock_svc_int.return_value = (200, {"ok": True})
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv1_id}/position", {"latitude": 999, "longitude": 11.5}, format="json").status_code, 422)
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv1_id}/position", {"latitude": 3.866, "longitude": 11.516}, format="json").status_code, 200)

        # R32 : suivi visiteur par jeton du lien de suivi (verifie par Boutique), pas par reference + telephone
        self.client.credentials()
        self.assertEqual(self.client.get(f"/api/v1/livraisons/{liv1_id}/suivi").status_code, 403)
        with patch("okok_common.suivi.call_internal_service", return_value=(200, {"valide": False})):
            self.assertEqual(self.client.get(f"/api/v1/livraisons/{liv1_id}/suivi?reference=OKK-LIVE1&telephone=%2B237690000111").status_code, 403)
        with patch("okok_common.suivi.call_internal_service", return_value=(200, {"valide": True})) as verif:
            r_suivi = self.client.get(f"/api/v1/livraisons/{liv1_id}/suivi", HTTP_X_SUIVI_TOKEN="jeton-suivi")
        self.assertTrue(verif.call_args.args[0].endswith(f"/commandes/{cmd_ok_id}/verifier-suivi"))
        self.assertEqual(r_suivi.status_code, 200)
        self.assertTrue(r_suivi.data["carteDisponible"])

        # 4. Missing tempArriveeC rejected 422; wrong PIN persists attempts despite 422!
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(livreur_user_id, 'LIVREUR')}")
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv1_id}/terminer", {"codeRemise": "1234"}, format="json").status_code, 422)
        mock_svc_int.return_value = (422, {"detail": "Bad PIN"})
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv1_id}/terminer", {"codeRemise": "0000", "tempArriveeC": 66.0}, format="json").status_code, 422)
        self.assertEqual(Livraison.objects.get(id_livraison=liv1_id).tentatives_pin, 1)

        # 5. Temp < 60C persists IncidentLivraison & INCIDENT status despite 422 rollback guard
        mock_svc_int.return_value = (200, {"valid": True})
        r_cold = self.client.post(f"/api/v1/livraisons/{liv1_id}/terminer", {"codeRemise": "1234", "integriteScelle": True, "tempArriveeC": 55.0}, format="json")
        self.assertEqual(r_cold.status_code, 422)
        self.assertEqual(Livraison.objects.get(id_livraison=liv1_id).statut_livraison, "INCIDENT")
        self.assertEqual(IncidentLivraison.objects.filter(livraison_id=liv1_id, repas_isole=True).count(), 1)

        # 6. Admin cancels liv2 -> frees slot & 409 if already cancelled
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        mock_svc_int.return_value = (200, {"ok": True})
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv2.id_livraison}/annuler", {"motifAnnulation": "Client absent"}, format="json").status_code, 200)
        self.assertEqual(self.client.post(f"/api/v1/livraisons/{liv2.id_livraison}/annuler", {"motifAnnulation": "Double"}, format="json").status_code, 409)

        # 7. B-08..B-11, B-14, B-17 : Driver active/historique/tournee/me + Admin lists & zones/incidents
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(livreur_user_id, 'LIVREUR')}")
        r_active = self.client.get("/api/v1/livraisons/active")
        self.assertEqual(r_active.status_code, 200)
        self.assertEqual(r_active.data["id_livraison"], liv1_id)
        # B-14 : Cannot disable availability while active delivery exists -> 409
        self.assertEqual(self.client.patch("/api/v1/livreurs/me", {"disponibilite": False}, format="json").status_code, 409)
        self.assertEqual(self.client.get("/api/v1/zones?inclureInactives=true").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/livreurs/me").status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/livraisons/historique").data["data"]), 1)
        self.assertEqual(len(self.client.get("/api/v1/livraisons/tournee").data["data"]), 1)

        # B-11 / R32 : suivi visiteur par commande + jeton du lien de suivi & internal by-commande
        self.client.credentials()
        self.assertEqual(self.client.get("/api/v1/livraisons/suivi?reference=OKK-LIVE1&telephone=%2B237690000111").status_code, 404)
        with patch("okok_common.suivi.call_internal_service", return_value=(200, {"valide": True})):
            self.assertEqual(self.client.get(f"/api/v1/livraisons/suivi?idCommande={cmd_ok_id}", HTTP_X_SUIVI_TOKEN="jeton-suivi").status_code, 200)
        with patch("okok_common.suivi.call_internal_service", return_value=(200, {"valide": False})):
            self.assertEqual(self.client.get(f"/api/v1/livraisons/suivi?idCommande={cmd_ok_id}", HTTP_X_SUIVI_TOKEN="faux").status_code, 404)
        self.assertEqual(
            self.client.get(f"/internal/livraisons/by-commande/{cmd_ok_id}", HTTP_X_INTERNAL_SERVICE_TOKEN="test-s2s-secret").status_code,
            200,
        )

        # B-10 & B-17 : Admin livraisons/incidents/decision + PATCH zone & inclureInactives
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        self.assertEqual(len(self.client.get("/api/v1/livraisons").data["data"]), 2)
        self.assertEqual(self.client.get(f"/api/v1/livraisons/{liv1_id}").status_code, 200)
        incs = self.client.get("/api/v1/incidents?statut=EN_ANALYSE").data["data"]
        self.assertEqual(len(incs), 1)
        self.assertEqual(
            self.client.patch(f"/api/v1/incidents/{incs[0]['id_incident']}", {"decisionAdmin": "REMBOURSEMENT", "commentaireAdmin": "Validé"}, format="json").status_code,
            200,
        )
        self.assertEqual(self.client.patch(f"/api/v1/zones/{zone.id_zone}", {"tarifFcfa": 1200, "active": False}, format="json").status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/zones?inclureInactives=true").data["data"]), 1)


class OpenApiContractTests(APITestCase):
    """Garde-fou : chaque opération d'écriture documente son corps, chaque opération a un résumé clair."""

    def test_schema_contract(self):
        import re

        from drf_spectacular.generators import SchemaGenerator

        schema = SchemaGenerator().get_schema(request=None, public=True)
        self.assertTrue(schema["paths"])
        for path, methods in schema["paths"].items():
            for method, op in methods.items():
                if method not in {"get", "post", "put", "patch", "delete"}:
                    continue
                where = f"{method.upper()} {path}"
                self.assertTrue(op.get("summary"), f"summary manquant: {where}")
                texts = f"{op.get('summary', '')} {op.get('description', '')}"
                self.assertIsNone(re.search(r"\b(UC|B)-\d", texts), f"code interne dans la doc: {where}")
                if method in {"post", "put", "patch"} and not path.endswith("/accepter"):
                    self.assertIn("requestBody", op, f"requestBody manquant: {where}")


class SeedDemoTests(APITestCase):
    def test_seed_demo_creates_zones_and_tuesday_thursday_slots_once(self):
        from django.core.management import call_command

        call_command("seed_demo", stdout=open(os.devnull, "w"))
        call_command("seed_demo", stdout=open(os.devnull, "w"))
        self.assertEqual(ZoneLivraison.objects.count(), 2)
        self.assertEqual(sorted(CreneauHoraire.objects.values_list("jour_semaine", flat=True)), [1, 3])


@patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "test-s2s-secret"})
@patch("delivery.services._maintenant_local", _DIMANCHE_MATIN)  # R39 : horloge fixe, creneaux de semaine ouverts
class ReservationConfirmationTests(APITestCase):
    """Une reservation payee ne doit plus expirer ni rendre sa place."""

    H = {"HTTP_X_INTERNAL_SERVICE_TOKEN": "test-s2s-secret"}

    def setUp(self):
        self.creneau = CreneauHoraire.objects.create(
            jour_semaine=1, heure_debut="12:00:00", heure_fin="14:00:00", capacite_max=1, statut_creneau="ACTIF"
        )

    def _reserve(self, cmd_id):
        return self.client.post(
            f"/internal/creneaux/{self.creneau.id_creneau}/reserve", {"idCommande": cmd_id, "ttlMin": 15}, format="json", **self.H
        )

    def _confirm(self, cmd_id):
        return self.client.post(f"/internal/creneaux/reservations/{cmd_id}/confirm", format="json", **self.H)

    def _places(self):
        self.creneau.refresh_from_db()
        return self.creneau.reservations_actuelles

    def test_confirmed_reservation_is_not_reclaimed_after_ttl(self):
        paid = str(uuid.uuid4())
        self.assertEqual(self._reserve(paid).status_code, 201)
        r = self._confirm(paid)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["statut"], "CONFIRMEE")
        self.assertEqual(self._confirm(paid).status_code, 200)  # idempotent

        ReservationCreneau.objects.filter(id_commande_ref=paid).update(expire_a=timezone.now() - timedelta(minutes=5))
        # Le creneau (capacite 1) reste occupe par la commande payee : une autre commande est refusee.
        self.assertEqual(self._reserve(str(uuid.uuid4())).status_code, 409)
        self.assertEqual(ReservationCreneau.objects.get(id_commande_ref=paid).statut_reservation, "CONFIRMEE")
        self.assertEqual(self._places(), 1)

    def test_late_confirmation_takes_the_place_back(self):
        late = str(uuid.uuid4())
        self._reserve(late)
        ReservationCreneau.objects.filter(id_commande_ref=late).update(expire_a=timezone.now() - timedelta(minutes=5))
        other = str(uuid.uuid4())
        self.assertEqual(self._reserve(other).status_code, 201)  # reclaims the expired place
        self.assertEqual(ReservationCreneau.objects.get(id_commande_ref=late).statut_reservation, "EXPIREE")

        self.assertEqual(self._confirm(late).status_code, 200)
        self.assertEqual(ReservationCreneau.objects.get(id_commande_ref=late).statut_reservation, "CONFIRMEE")
        self.assertEqual(self._places(), 2)  # surcapacite assumee et journalisee : le client a paye

    def test_release_frees_a_confirmed_reservation(self):
        paid = str(uuid.uuid4())
        self._reserve(paid)
        self._confirm(paid)
        r = self.client.delete(f"/internal/creneaux/reservations/{paid}", **self.H)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(ReservationCreneau.objects.get(id_commande_ref=paid).statut_reservation, "LIBEREE")
        self.assertEqual(self._places(), 0)

    def test_confirm_unknown_order_returns_404_and_requires_token(self):
        self.assertEqual(self._confirm(str(uuid.uuid4())).status_code, 404)
        r = self.client.post(f"/internal/creneaux/reservations/{uuid.uuid4()}/confirm", format="json")
        self.assertEqual(r.status_code, 403)


@override_settings(JWT_PUBLIC_KEY=_PUB)
class RowLockTests(APITestCase):
    """BUG-01 : FOR UPDATE ne doit pas porter sur la jointure livreur (nullable).

    SQLite ignore FOR UPDATE : ces tests ne detectent la regression que sur PostgreSQL.
    """

    def setUp(self):
        zone = ZoneLivraison.objects.create(nom_zone="Zone verrou", tarif_fcfa=500)
        creneau = CreneauHoraire.objects.create(jour_semaine=1, heure_debut="12:00", heure_fin="14:00")
        self.user_id = str(uuid.uuid4())
        self.livreur = Livreur.objects.create(
            id_utilisateur_ref=self.user_id, zone_principale=zone, nom="L", telephone="+237690000000"
        )
        self.liv = Livraison.objects.create(
            id_commande_ref=uuid.uuid4(), livreur=self.livreur, creneau=creneau, zone=zone, statut_livraison="ASSIGNEE"
        )

    @patch("delivery.services.call_internal_service", return_value=(200, {}))
    def test_gps_position_starts_the_delivery(self, _svc):
        LivraisonService.record_gps(liv=self.liv, id_utilisateur_livreur=self.user_id, lat=Decimal("3.86"), lon=Decimal("11.50"))
        self.liv.refresh_from_db()
        self.assertEqual(self.liv.statut_livraison, "EN_COURS")

    @patch("delivery.services.call_internal_service", return_value=(200, {}))
    def test_courier_can_cancel_own_delivery(self, _svc):
        LivraisonService.cancel_delivery(
            id_livraison=str(self.liv.id_livraison), actor_id=self.user_id, actor_role="LIVREUR", motif="Panne"
        )
        self.liv.refresh_from_db()
        self.assertEqual(self.liv.statut_livraison, "ANNULEE")

    @patch("delivery.views.call_internal_service", return_value=(200, {}))
    def test_courier_can_report_incident(self, _svc):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(self.user_id, 'LIVREUR')}")
        r = self.client.post(f"/api/v1/livraisons/{self.liv.id_livraison}/incidents", {"description": "Retard"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
