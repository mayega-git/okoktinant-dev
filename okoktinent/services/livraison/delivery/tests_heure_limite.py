"""R39 : heure limite de commande verifiee avec l'heure du serveur."""
import os
import uuid
from datetime import date, datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from delivery.models import CreneauHoraire
from delivery.services import creneau_ferme_a_la_commande

DLA = ZoneInfo("Africa/Douala")
MARDI_11H = datetime(2026, 12, 22, 11, 0, tzinfo=DLA)  # mardi (weekday 1)


class HeureLimiteTests(TestCase):
    def setUp(self):
        self.mardi = CreneauHoraire.objects.create(jour_semaine=1, heure_debut=time(12, 0), heure_fin=time(14, 0))
        self.jeudi = CreneauHoraire.objects.create(jour_semaine=3, heure_debut=time(12, 0), heure_fin=time(14, 0))

    def test_recurrent(self):
        self.assertFalse(creneau_ferme_a_la_commande(self.mardi, MARDI_11H))
        self.assertTrue(creneau_ferme_a_la_commande(self.mardi, MARDI_11H.replace(hour=12)))
        self.assertTrue(creneau_ferme_a_la_commande(self.mardi, MARDI_11H.replace(hour=15)))
        self.assertFalse(creneau_ferme_a_la_commande(self.jeudi, MARDI_11H.replace(hour=15)))  # prochaine occurrence

    @override_settings(CRENEAU_DELAI_COMMANDE_MIN=90)
    def test_delai(self):
        self.assertTrue(creneau_ferme_a_la_commande(self.mardi, MARDI_11H))
        self.assertFalse(creneau_ferme_a_la_commande(self.mardi, MARDI_11H.replace(hour=10, minute=29)))

    def test_date_precise(self):
        hier = CreneauHoraire.objects.create(date_specifique=date(2026, 12, 21), heure_debut=time(12, 0), heure_fin=time(14, 0))
        demain = CreneauHoraire.objects.create(date_specifique=date(2026, 12, 23), heure_debut=time(9, 0), heure_fin=time(10, 0))
        self.assertTrue(creneau_ferme_a_la_commande(hier, MARDI_11H))
        self.assertFalse(creneau_ferme_a_la_commande(demain, MARDI_11H))

    def test_fuseau_du_serveur(self):
        # 10h30 UTC = 11h30 a Douala : encore ouvert ; 11h05 UTC = 12h05 a Douala : ferme
        self.assertFalse(creneau_ferme_a_la_commande(self.mardi, datetime(2026, 12, 22, 10, 30, tzinfo=ZoneInfo("UTC"))))
        self.assertTrue(creneau_ferme_a_la_commande(self.mardi, datetime(2026, 12, 22, 11, 5, tzinfo=ZoneInfo("UTC"))))

    @patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "s2s-r39"})
    def test_reservation_et_disponibilite_refusees_apres_heure_limite(self):
        h = {"HTTP_X_INTERNAL_SERVICE_TOKEN": "s2s-r39"}
        with patch("delivery.services._maintenant_local", return_value=MARDI_11H.replace(hour=13)):
            r = self.client.post(f"/internal/creneaux/{self.mardi.id_creneau}/reserve", {"idCommande": str(uuid.uuid4()), "ttlMin": 15},
                                 content_type="application/json", **h)
            self.assertEqual(r.status_code, 409)
            d = self.client.get(f"/internal/creneaux/{self.mardi.id_creneau}/disponibilite", **h).json()
            self.assertEqual((d["disponible"], d["ouvertALaCommande"]), (False, False))
            self.assertFalse(next(c for c in self.client.get("/api/v1/creneaux").json()["data"] if c["id_creneau"] == str(self.mardi.id_creneau))["ouvert_a_la_commande"])
            r = self.client.post(f"/internal/creneaux/{self.jeudi.id_creneau}/reserve", {"idCommande": str(uuid.uuid4()), "ttlMin": 15},
                                 content_type="application/json", **h)
            self.assertEqual(r.status_code, 201)
        self.mardi.refresh_from_db()
        self.assertEqual(self.mardi.reservations_actuelles, 0)
