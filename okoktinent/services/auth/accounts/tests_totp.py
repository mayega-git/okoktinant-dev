"""R29 : second facteur TOTP obligatoire pour les administrateurs."""
import os
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from accounts import totp
from accounts.models import CompteUtilisateur
from accounts.tests import _PRIV_PEM, _PUB_PEM, connexion_admin

TEL, MDP = "+237600000001", "SeedAdminPass123!"
TEL2 = "+237600000002"


class TotpAlgorithmeTests(SimpleTestCase):
    def test_vecteurs_rfc6238(self):
        # RFC 6238 annexe B (SHA1, secret ASCII "12345678901234567890"), 6 derniers chiffres.
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        for t, attendu in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (2000000000, "279037")):
            self.assertEqual(totp.code_au_pas(secret, t // 30), attendu)

    def test_tolerance_un_pas_et_pas_de_rejeu(self):
        secret = totp.nouveau_secret()
        t = 1_800_000_000
        pas = t // 30
        self.assertEqual(totp.verifier(secret, totp.code_au_pas(secret, pas - 1), dernier_pas=None, maintenant=t), pas - 1)
        self.assertIsNone(totp.verifier(secret, totp.code_au_pas(secret, pas - 2), dernier_pas=None, maintenant=t))
        self.assertIsNone(totp.verifier(secret, totp.code_au_pas(secret, pas), dernier_pas=pas, maintenant=t))

    def test_secret_chiffre(self):
        secret = totp.nouveau_secret()
        chiffre = totp.chiffrer(secret)
        self.assertNotIn(secret, chiffre)
        self.assertEqual(totp.dechiffrer(chiffre), secret)


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM, OKOK_REDIS_CACHE=None)
class TotpConnexionTests(APITestCase):
    def setUp(self):
        with patch.dict(os.environ, {"SEED_ADMIN_TELEPHONE": TEL, "SEED_ADMIN_PASSWORD": MDP}, clear=False):
            call_command("seed_admin")
        admin = CompteUtilisateur.objects.get(telephone=TEL)
        CompteUtilisateur.objects.create(
            role=admin.role, nom="Admin deux", telephone=TEL2, mot_de_passe_hache=admin.mot_de_passe_hache, statut_compte="ACTIF"
        )

    def _login(self, tel=TEL):
        return self.client.post("/api/v1/auth/login", {"telephone": tel, "motDePasse": MDP}, format="json")

    def _code(self, secret, decalage=0):
        return totp.code_au_pas(secret, totp.pas_courant() + decalage)

    def test_admin_sans_code_ne_recoit_aucun_jeton(self):
        r = self._login()
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("accessToken", r.data)
        self.assertTrue(r.data["totpRequis"])
        self.assertTrue(r.data["totpAConfigurer"])
        self.assertTrue(r.data["otpauthUri"].startswith("otpauth://totp/OkokTinent"))
        # Le secret est stocke chiffre
        self.assertNotIn(r.data["secretTotp"], CompteUtilisateur.objects.get(telephone=TEL).totp_secret_chiffre)

    def test_activation_puis_connexion_avec_code_et_sans_rejeu(self):
        r = self._login()
        secret = r.data["secretTotp"]
        faux = self.client.post("/api/v1/auth/login/totp", {"jetonTotp": r.data["jetonTotp"], "code": "000000"}, format="json")
        self.assertEqual(faux.status_code, 401)
        ok = self.client.post("/api/v1/auth/login/totp", {"jetonTotp": r.data["jetonTotp"], "code": self._code(secret)}, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertIn("accessToken", ok.data)
        self.assertTrue(CompteUtilisateur.objects.get(telephone=TEL).totp_actif)

        r2 = self._login()
        self.assertFalse(r2.data["totpAConfigurer"])
        self.assertNotIn("secretTotp", r2.data)  # le secret n'est plus jamais renvoye
        rejeu = self.client.post("/api/v1/auth/login/totp", {"jetonTotp": r2.data["jetonTotp"], "code": self._code(secret)}, format="json")
        self.assertEqual(rejeu.status_code, 401)
        suivant = self.client.post("/api/v1/auth/login/totp", {"jetonTotp": r2.data["jetonTotp"], "code": self._code(secret, 1)}, format="json")
        self.assertEqual(suivant.status_code, 200)

    def test_jeton_falsifie_refuse_et_blocage_apres_5_codes_faux(self):
        self.assertEqual(self.client.post("/api/v1/auth/login/totp", {"jetonTotp": "faux", "code": "123456"}, format="json").status_code, 401)
        jeton = self._login().data["jetonTotp"]
        codes = [self.client.post("/api/v1/auth/login/totp", {"jetonTotp": jeton, "code": "000000"}, format="json").status_code for _ in range(5)]
        self.assertEqual(codes, [401, 401, 401, 401, 429])

    def test_un_client_ne_passe_pas_par_le_totp(self):
        r = self.client.post("/api/v1/auth/register", {"acceptePolitique": True, "nom": "Cli", "telephone": "+237690300001", "motDePasse": "SecretOkok123!"}, format="json")
        self.assertEqual(r.status_code, 201)
        CompteUtilisateur.objects.filter(telephone="+237690300001").update(statut_compte="ACTIF")
        login = self.client.post("/api/v1/auth/login", {"telephone": "+237690300001", "motDePasse": "SecretOkok123!"}, format="json")
        self.assertIn("accessToken", login.data)
        # Et ne peut pas obtenir de jeton admin avec un jeton TOTP fabrique pour lui
        from django.core import signing

        uid = str(CompteUtilisateur.objects.get(telephone="+237690300001").id_utilisateur)
        jeton = signing.dumps({"uid": uid}, salt="okok-login-totp")
        self.assertEqual(self.client.post("/api/v1/auth/login/totp", {"jetonTotp": jeton, "code": "123456"}, format="json").status_code, 401)

    def test_reinitialisation_par_un_autre_admin_et_par_commande(self):
        tok = connexion_admin(self.client, TEL, MDP).data["accessToken"]
        connexion_admin(self.client, TEL2, MDP)
        cible = CompteUtilisateur.objects.get(telephone=TEL2)
        self.assertTrue(cible.totp_actif)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}")
        moi = CompteUtilisateur.objects.get(telephone=TEL)
        self.assertEqual(self.client.post(f"/api/v1/users/{moi.id_utilisateur}/totp/reset").status_code, 403)
        self.assertEqual(self.client.post(f"/api/v1/users/{cible.id_utilisateur}/totp/reset").status_code, 200)
        self.assertFalse(CompteUtilisateur.objects.get(pk=cible.pk).totp_actif)
        self.client.credentials()
        self.assertTrue(self._login(TEL2).data["totpAConfigurer"])

        call_command("reset_totp", TEL, stdout=open(os.devnull, "w"))
        self.assertFalse(CompteUtilisateur.objects.get(telephone=TEL).totp_actif)
