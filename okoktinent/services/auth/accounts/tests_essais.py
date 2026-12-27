"""R02 (limitation des essais) et R31 (pas de fuite sur l'existence d'un compte, mots de passe courants refuses)."""
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import CompteUtilisateur, LimiteEssais, VerificationOtp
from accounts.services import _hash_otp
from accounts.tests import _PRIV_PEM, _PUB_PEM

MDP = "SecretOkok123!"


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM)
class EssaisEtEnumerationTests(APITestCase):
    def _inscrire(self, tel, email=None, mdp=MDP, nom="Mbarga"):
        body = {"nom": nom, "telephone": tel, "motDePasse": mdp, "acceptePolitique": True}
        if email:
            body["email"] = email
        return self.client.post("/api/v1/auth/register", body, format="json")

    def _activer(self, tel, email=None):
        self.assertEqual(self._inscrire(tel, email).status_code, 201)
        otp = VerificationOtp.objects.filter(telephone_cible=tel, est_consomme=False).latest("date_creation")
        otp.code_hache = _hash_otp("123456")
        otp.save(update_fields=["code_hache"])
        self.assertEqual(self.client.post("/api/v1/auth/verify-otp", {"telephone": tel, "codeOtp": "123456"}, format="json").status_code, 200)

    def _login(self, tel, mdp, ip="10.0.0.1"):
        return self.client.post("/api/v1/auth/login", {"telephone": tel, "motDePasse": mdp}, format="json", HTTP_X_REAL_IP=ip)

    # R02 / R31 : connexion
    def test_numero_inconnu_et_mauvais_mot_de_passe_meme_reponse_et_meme_blocage(self):
        self._activer("+237690100001")
        for tel in ("+237690100001", "+237690100999"):
            reponses = [self._login(tel, "Mauvais!123") for _ in range(5)]
            self.assertEqual([r.status_code for r in reponses], [401, 401, 401, 401, 429], tel)
            self.assertEqual(reponses[0].data["detail"], "Identifiants invalides.")
            self.assertTrue(reponses[4].data["detail"].startswith("Trop d'échecs."))
            # Bloque : meme le bon mot de passe est refuse
            self.assertEqual(self._login(tel, MDP).status_code, 429)

    def test_blocage_progressif_double_a_chaque_fois(self):
        self._activer("+237690100002")
        cle = "login:tel:+237690100002"
        durees = []
        for _ in range(3):
            for _ in range(5):
                self._login("+237690100002", "Mauvais!123")
            lim = LimiteEssais.objects.get(cle=cle)
            durees.append(round((lim.bloque_jusqua - timezone.now()).total_seconds() / 60))
            LimiteEssais.objects.filter(cle=cle).update(bloque_jusqua=timezone.now() - timedelta(seconds=1))
        self.assertEqual(durees, [15, 30, 60])
        # Un succes remet le compteur a zero
        self.assertEqual(self._login("+237690100002", MDP).status_code, 200)
        self.assertFalse(LimiteEssais.objects.filter(cle=cle).exists())

    def test_blocage_par_adresse_ip(self):
        codes = [self._login(f"+2376902{i:05d}", "Mauvais!123", ip="10.9.9.9").status_code for i in range(20)]
        self.assertEqual(codes[:19], [401] * 19)
        self.assertEqual(codes[19], 429)
        self.assertEqual(self._login("+237690299999", "Mauvais!123", ip="10.9.9.9").status_code, 429)
        self.assertEqual(self._login("+237690299999", "Mauvais!123", ip="10.9.9.8").status_code, 401)

    # R31 : inscription et codes
    @patch("accounts.services.publish_domain_event")
    def test_inscription_numero_ou_email_existant_meme_reponse_et_titulaire_prevenu(self, pub):
        self._activer("+237690100003", email="titulaire@example.com")
        neuf = self._inscrire("+237690100004", email="nouveau@example.com")
        pub.reset_mock()
        meme_tel = self._inscrire("+237690100003", email="autre@example.com")
        meme_email = self._inscrire("+237690100005", email="titulaire@example.com")
        for r in (meme_tel, meme_email):
            self.assertEqual(r.status_code, 201)
            self.assertEqual(set(r.data), set(neuf.data))
            self.assertEqual((r.data["statut_compte"], r.data["message"]), (neuf.data["statut_compte"], neuf.data["message"]))
        self.assertFalse(CompteUtilisateur.objects.filter(telephone="+237690100005").exists())
        self.assertFalse(CompteUtilisateur.objects.filter(email="autre@example.com").exists())
        evts = [c.args[1] for c in pub.call_args_list]
        self.assertEqual([e["code_evenement"] for e in evts], ["INSCRIPTION_COMPTE_EXISTANT"] * 2)
        self.assertTrue(all(e["contact_destinataire"] == "titulaire@example.com" for e in evts))

    def test_renvoi_et_verification_de_code_ne_revelent_rien(self):
        self._activer("+237690100006")
        inconnu = self.client.post("/api/v1/auth/resend-otp", {"telephone": "+237690100998"}, format="json")
        actif = self.client.post("/api/v1/auth/resend-otp", {"telephone": "+237690100006"}, format="json")
        self.assertEqual((inconnu.status_code, inconnu.data), (actif.status_code, actif.data))
        self._inscrire("+237690100007")
        v_inconnu = self.client.post("/api/v1/auth/verify-otp", {"telephone": "+237690100998", "codeOtp": "000000"}, format="json")
        v_attendu = self.client.post("/api/v1/auth/verify-otp", {"telephone": "+237690100007", "codeOtp": "000000"}, format="json")
        self.assertEqual((v_inconnu.status_code, v_inconnu.data["detail"]), (v_attendu.status_code, v_attendu.data["detail"]))

    # R31 : mots de passe
    def test_mots_de_passe_courants_numeriques_ou_personnels_refuses(self):
        for mdp in ("password123", "azertyuiop", "12345678901", "Mbarga2026!", "x7#Pq"):
            r = self._inscrire("+237690100008", mdp=mdp)
            self.assertIn(r.status_code, (400, 422), mdp)
        self.assertFalse(CompteUtilisateur.objects.filter(telephone="+237690100008").exists())
        long_mdp = "Une phrase de passe assez longue pour okok, 64 caracteres ou plus !!"
        self.assertGreaterEqual(len(long_mdp), 64)
        self.assertEqual(self._inscrire("+237690100009", mdp=long_mdp).status_code, 201)

    def test_changement_de_mot_de_passe_limite_et_valide(self):
        self._activer("+237690100010")
        tok = self._login("+237690100010", MDP).data["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}")
        url = "/api/v1/auth/change-password"
        courant = self.client.post(url, {"ancienMotDePasse": MDP, "nouveauMotDePasse": "password123"}, format="json")
        self.assertEqual(courant.status_code, 422)
        codes = [self.client.post(url, {"ancienMotDePasse": "Faux!1234", "nouveauMotDePasse": "Nouveau!Okok42"}, format="json").status_code for _ in range(5)]
        self.assertEqual(codes, [400, 400, 400, 400, 429])
        self.assertEqual(self.client.post(url, {"ancienMotDePasse": MDP, "nouveauMotDePasse": "Nouveau!Okok42"}, format="json").status_code, 429)
