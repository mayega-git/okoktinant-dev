"""R04 : mot de passe oublie, code par e-mail (aleatoire, usage unique, 15 min, stocke hache)."""
from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import VerificationOtp
from accounts.services import _hash_otp
from accounts.tests import _PRIV_PEM, _PUB_PEM

MDP = "SecretOkok123!"
NOUVEAU = "Nouveau!Okok42"
DEMANDE = "/api/v1/auth/password-reset/request"
CONFIRME = "/api/v1/auth/password-reset/confirm"


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM)
class ReinitialisationTests(APITestCase):
    def setUp(self):
        self.tel, self.email = "+237690200001", "client.reinit@example.com"
        self.client.post("/api/v1/auth/register", {"acceptePolitique": True, "nom": "Ngo", "telephone": self.tel, "email": self.email, "motDePasse": MDP}, format="json")
        otp = VerificationOtp.objects.get(telephone_cible=self.tel, motif="INSCRIPTION")
        otp.code_hache = _hash_otp("123456")
        otp.save(update_fields=["code_hache"])
        self.client.post("/api/v1/auth/verify-otp", {"telephone": self.tel, "codeOtp": "123456"}, format="json")

    def _demander(self, identifiant):
        with patch("accounts.services.publish_domain_event") as pub:
            r = self.client.post(DEMANDE, {"identifiant": identifiant}, format="json")
        return r, [c.args[1] for c in pub.call_args_list]

    def _code_connu(self, code="654321"):
        otp = VerificationOtp.objects.filter(utilisateur__telephone=self.tel, motif="REINITIALISATION_MDP").latest("date_creation")
        otp.code_hache = _hash_otp(code)
        otp.save(update_fields=["code_hache"])
        return otp

    def _login(self, mdp):
        return self.client.post("/api/v1/auth/login", {"telephone": self.tel, "motDePasse": mdp}, format="json")

    def test_parcours_complet_par_email(self):
        session = self._login(MDP).data["refreshToken"]
        r, evts = self._demander(self.email.upper())
        self.assertEqual(r.status_code, 200)
        self.assertEqual([(e["code_evenement"], e["canal"], e["contact_destinataire"]) for e in evts], [("REINITIALISATION_MDP", "EMAIL", self.email)])
        otp = self._code_connu()
        self.assertNotIn("654321", otp.code_hache)  # stocke hache
        self.assertLessEqual(otp.date_expiration - timezone.now(), timedelta(minutes=15))

        with patch("accounts.services.publish_domain_event") as pub:
            ok = self.client.post(CONFIRME, {"identifiant": self.email, "code": "654321", "nouveauMotDePasse": NOUVEAU}, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(pub.call_args.args[1]["code_evenement"], "MOT_DE_PASSE_MODIFIE")
        self.assertEqual(self._login(MDP).status_code, 401)
        self.assertEqual(self._login(NOUVEAU).status_code, 200)
        # Sessions fermees et code a usage unique
        self.assertEqual(self.client.post("/api/v1/auth/refresh", {"refreshToken": session}, format="json").status_code, 401)
        rejeu = self.client.post(CONFIRME, {"identifiant": self.email, "code": "654321", "nouveauMotDePasse": "Autre!Okok77"}, format="json")
        self.assertEqual(rejeu.status_code, 422)

    def test_demande_meme_reponse_compte_inconnu_et_rien_envoye(self):
        connu, evts_connu = self._demander(self.tel)
        inconnu, evts_inconnu = self._demander("+237690299998")
        self.assertEqual((connu.status_code, connu.data), (inconnu.status_code, inconnu.data))
        self.assertEqual(len(evts_connu), 1)
        self.assertEqual(evts_inconnu, [])
        # Au plus un code par minute
        _, evts_bis = self._demander(self.tel)
        self.assertEqual(evts_bis, [])

    def test_code_expire_ou_faux_refuse_puis_blocage(self):
        self._demander(self.tel)
        otp = self._code_connu()
        VerificationOtp.objects.filter(pk=otp.pk).update(date_expiration=timezone.now() - timedelta(seconds=1))
        expire = self.client.post(CONFIRME, {"identifiant": self.tel, "code": "654321", "nouveauMotDePasse": NOUVEAU}, format="json")
        self.assertEqual(expire.status_code, 422)
        inconnu = self.client.post(CONFIRME, {"identifiant": "+237690299998", "code": "654321", "nouveauMotDePasse": NOUVEAU}, format="json")
        self.assertEqual(inconnu.data["detail"], expire.data["detail"])
        codes = [self.client.post(CONFIRME, {"identifiant": self.tel, "code": "000000", "nouveauMotDePasse": NOUVEAU}, format="json").status_code for _ in range(9)]
        self.assertEqual(codes[:8], [422] * 8)
        self.assertEqual(codes[8], 429)

    def test_mot_de_passe_trop_simple_refuse_sans_consommer_le_code(self):
        self._demander(self.tel)
        self._code_connu()
        faible = self.client.post(CONFIRME, {"identifiant": self.tel, "code": "654321", "nouveauMotDePasse": "password123"}, format="json")
        self.assertEqual(faible.status_code, 422)
        bon = self.client.post(CONFIRME, {"identifiant": self.tel, "code": "654321", "nouveauMotDePasse": NOUVEAU}, format="json")
        self.assertEqual(bon.status_code, 200)

    def test_code_de_reinitialisation_inutilisable_pour_verify_otp(self):
        self._demander(self.tel)
        self._code_connu("111111")
        r = self.client.post("/api/v1/auth/verify-otp", {"telephone": self.tel, "codeOtp": "111111"}, format="json")
        self.assertEqual(r.status_code, 422)
