"""R47 : consentement explicite a l'inscription, preuve enregistree, export des donnees personnelles."""
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import CompteUtilisateur, JournalActivite, VerificationOtp
from accounts.services import _hash_otp
from accounts.tests import _PRIV_PEM, _PUB_PEM

MDP = "SecretOkok123!"
INSCRIPTION = "/api/v1/auth/register"


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM, POLITIQUE_CONFIDENTIALITE_VERSION="test-v9")
class ConsentementTests(APITestCase):
    def _inscrire(self, tel, **extra):
        return self.client.post(INSCRIPTION, {"nom": "Ewane", "telephone": tel, "motDePasse": MDP, **extra}, format="json")

    def test_consentement_obligatoire_et_explicite(self):
        for extra in ({}, {"acceptePolitique": False}):
            r = self._inscrire("+237690400001", **extra)
            self.assertIn(r.status_code, (400, 422))
        self.assertFalse(CompteUtilisateur.objects.filter(telephone="+237690400001").exists())

    def test_preuve_du_consentement_enregistree(self):
        self.assertEqual(self._inscrire("+237690400002", acceptePolitique=True).status_code, 201)
        compte = CompteUtilisateur.objects.get(telephone="+237690400002")
        self.assertIsNotNone(compte.date_consentement)
        self.assertEqual(compte.version_politique, "test-v9")

    def test_export_des_donnees(self):
        tel = "+237690400003"
        self._inscrire(tel, acceptePolitique=True, email="ewane@example.com")
        otp = VerificationOtp.objects.get(telephone_cible=tel, motif="INSCRIPTION")
        otp.code_hache = _hash_otp("123456")
        otp.save(update_fields=["code_hache"])
        self.client.post("/api/v1/auth/verify-otp", {"telephone": tel, "codeOtp": "123456"}, format="json")
        jetons = self.client.post("/api/v1/auth/login", {"telephone": tel, "motDePasse": MDP}, format="json").data
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {jetons['accessToken']}")

        r = self.client.get("/api/v1/users/me/export")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["profil"]["telephone"], tel)
        self.assertEqual(r.data["profil"]["email"], "ewane@example.com")
        self.assertEqual(r.data["profil"]["version_politique"], "test-v9")
        self.assertIn("REGISTER_INITIATED", [j["type_action"] for j in r.data["journal"]])
        texte = str(r.data)
        for secret in ("mot_de_passe", "totp", "code_hache"):
            self.assertNotIn(secret, texte)
        self.assertTrue(JournalActivite.objects.filter(utilisateur__telephone=tel, type_action="EXPORT_DONNEES").exists())

        self.client.credentials()
        self.assertEqual(self.client.get("/api/v1/users/me/export").status_code, 401)
