from datetime import timedelta
from io import StringIO
import logging
import os
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from okok_common.middleware import PIIRedactionFilter
from okok_common.settings_helper import build_https_security_settings
from rest_framework.test import APITestCase

from accounts.app_key_service import AppKeyService, hash_app_key
from accounts.models import ApplicationClient, CompteUtilisateur, JetonRafraichissement, JournalActivite, LimiteEssais, RoleActeur, VerificationOtp
from accounts.services import _hash_otp

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIV_PEM = _KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
_PUB_PEM = _KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def connexion_admin(client, telephone: str, mot_de_passe: str):
    """Connexion d'un ADMIN en deux etapes (mot de passe puis code TOTP calcule ici), R29."""
    from accounts import totp

    r = client.post("/api/v1/auth/login", {"telephone": telephone, "motDePasse": mot_de_passe}, format="json")
    if r.status_code != 200 or not r.data.get("totpRequis"):
        return r
    user = CompteUtilisateur.objects.get(telephone=telephone)
    secret = r.data.get("secretTotp") or totp.dechiffrer(user.totp_secret_chiffre)
    CompteUtilisateur.objects.filter(pk=user.pk).update(totp_dernier_pas=None)  # plusieurs connexions dans le meme pas de 30 s
    code = totp.code_au_pas(secret, totp.pas_courant())
    return client.post("/api/v1/auth/login/totp", {"jetonTotp": r.data["jetonTotp"], "code": code}, format="json")


class _FakeRedisCache:
    def __init__(self):
        self.store: dict[str, str] = {}

    def setex(self, key: str, _ttl: int, val: str):
        self.store[key] = str(val)

    def exists(self, key: str) -> int:
        return 1 if key in self.store else 0

    def get(self, key: str):
        return self.store.get(key)

    def delete(self, key: str):
        self.store.pop(key, None)


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM)
class AuthEndpointsTests(APITestCase):
    def _register_and_activate(self, tel: str, pwd: str = "SecretOkok123!", nom: str = "Mbarga"):
        r = self.client.post(
            "/api/v1/auth/register",
            {"nom": nom, "telephone": tel, "motDePasse": pwd, "confirmationMotDePasse": pwd},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        otp = VerificationOtp.objects.filter(telephone_cible=tel, est_consomme=False).latest("date_creation")
        otp.code_hache = _hash_otp("123456")
        otp.save(update_fields=["code_hache"])
        ro = self.client.post("/api/v1/auth/verify-otp", {"telephone": tel, "codeOtp": "123456"}, format="json")
        self.assertEqual(ro.status_code, 200)
        return ro.data

    def test_register_resend_otp_3_strikes_and_lockout_persists(self):
        r = self.client.post(
            "/api/v1/auth/register",
            {"nom": "Ndi", "telephone": "+237690000101", "motDePasse": "SecretOkok123!"},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["statut_compte"], "NON_ACTIVE")

        # R31 : meme reponse pour un numero deja inscrit ; pas de nouveau code avant 60 s (ni a l'inscription, ni au renvoi)
        dup = self.client.post(
            "/api/v1/auth/register",
            {"nom": "Ndi", "telephone": "+237690000101", "motDePasse": "SecretOkok123!"},
            format="json",
        )
        self.assertEqual(dup.status_code, 201)
        self.assertEqual(dup.data, r.data)
        r_resend = self.client.post("/api/v1/auth/resend-otp", {"telephone": "+237690000101"}, format="json")
        self.assertEqual(r_resend.status_code, 200)
        self.assertEqual(VerificationOtp.objects.filter(telephone_cible="+237690000101").count(), 1)

        # Backdate OTP to allow resend after 60s
        VerificationOtp.objects.filter(telephone_cible="+237690000101").update(date_creation=timezone.now() - timedelta(seconds=70))
        self.assertEqual(
            self.client.post("/api/v1/auth/resend-otp", {"telephone": "+237690000101"}, format="json").status_code,
            200,
        )
        self.assertEqual(VerificationOtp.objects.filter(telephone_cible="+237690000101").count(), 2)

        # 3 wrong OTPs must persist nombre_tentatives despite 422 rollback guard
        for _ in range(3):
            bad = self.client.post("/api/v1/auth/verify-otp", {"telephone": "+237690000101", "codeOtp": "000000"}, format="json")
            self.assertEqual(bad.status_code, 422)
        otp = VerificationOtp.objects.filter(telephone_cible="+237690000101", est_consomme=False).latest("date_creation")
        self.assertEqual(otp.nombre_tentatives, 3)

        # Code epuise : meme message generique ; au 10e echec sur le numero -> 429 (R02)
        for _ in range(6):
            self.assertEqual(
                self.client.post("/api/v1/auth/verify-otp", {"telephone": "+237690000101", "codeOtp": "000000"}, format="json").status_code,
                422,
            )
        locked = self.client.post("/api/v1/auth/verify-otp", {"telephone": "+237690000101", "codeOtp": "000000"}, format="json")
        self.assertEqual(locked.status_code, 429)

    def test_login_lockout_refresh_rotation_and_redis_revocation(self):
        fake_redis = _FakeRedisCache()
        with override_settings(OKOK_REDIS_CACHE=fake_redis):
            self._register_and_activate("+237690000202")
            # 4 wrong passwords -> 401, 5th -> 429 lockout
            for i in range(4):
                self.assertEqual(
                    self.client.post("/api/v1/auth/login", {"telephone": "+237690000202", "motDePasse": "WrongPass!"}, format="json").status_code,
                    401,
                    f"attempt {i}",
                )
            self.assertEqual(
                self.client.post("/api/v1/auth/login", {"telephone": "+237690000202", "motDePasse": "WrongPass!"}, format="json").status_code,
                429,
            )

            # Expire lock window -> must allow login again and reset counter
            LimiteEssais.objects.filter(cle="login:tel:+237690000202").update(bloque_jusqua=timezone.now() - timedelta(minutes=1))
            r_login = self.client.post("/api/v1/auth/login", {"telephone": "+237690000202", "motDePasse": "SecretOkok123!"}, format="json")
            self.assertEqual(r_login.status_code, 200)
            acc = r_login.data["accessToken"]
            ref = r_login.data["refreshToken"]

            # Refresh rotates token: old refresh fails afterward
            r_ref = self.client.post("/api/v1/auth/refresh", {"refreshToken": ref}, format="json")
            self.assertEqual(r_ref.status_code, 200)
            self.assertNotEqual(r_ref.data["refreshToken"], ref)
            self.assertEqual(self.client.post("/api/v1/auth/refresh", {"refreshToken": ref}, format="json").status_code, 401)

            # Inactivity timeout (> 30 min) -> 401
            new_ref = r_ref.data["refreshToken"]
            JetonRafraichissement.objects.filter(est_revoque=False).update(derniere_activite=timezone.now() - timedelta(minutes=35))
            self.assertEqual(self.client.post("/api/v1/auth/refresh", {"refreshToken": new_ref}, format="json").status_code, 401)

            # Logout revokes access token in Redis
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {acc}")
            self.assertEqual(self.client.post("/api/v1/auth/logout", {}, format="json").status_code, 200)
            self.assertEqual(self.client.get("/api/v1/users/me").status_code, 401)

    @patch("accounts.services.call_internal_service")
    def test_profile_patch_202_and_delete_account_security_and_rgpd(self, mock_internal):
        fake_redis = _FakeRedisCache()
        with override_settings(OKOK_REDIS_CACHE=fake_redis):
            self._register_and_activate("+237690000303")
            r_login = self.client.post("/api/v1/auth/login", {"telephone": "+237690000303", "motDePasse": "SecretOkok123!"}, format="json")
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r_login.data['accessToken']}")

            # PATCH adresse -> 200
            r_patch = self.client.patch("/api/v1/users/me", {"adresse": "Ngoa-Ekelle Yaoundé"}, format="json")
            self.assertEqual(r_patch.status_code, 200)
            self.assertEqual(r_patch.data["adresse"], "Ngoa-Ekelle Yaoundé")

            # PATCH telephone -> 202 OTP pending
            r_chg = self.client.patch("/api/v1/users/me", {"telephone": "+237690000399"}, format="json")
            self.assertEqual(r_chg.status_code, 202)

            # 2 wrong passwords on delete must persist attempts before 3rd locks out -> 429
            self.assertEqual(self.client.delete("/api/v1/users/me", {"motDePasse": "Bad1!"}, format="json").status_code, 400)
            self.assertEqual(self.client.delete("/api/v1/users/me", {"motDePasse": "Bad2!"}, format="json").status_code, 400)
            self.assertEqual(self.client.delete("/api/v1/users/me", {"motDePasse": "Bad3!"}, format="json").status_code, 429)

            # Unblock and test active order protection from Boutique internal check -> 409
            CompteUtilisateur.objects.filter(telephone="+237690000303").update(bloque_jusqua=None, tentatives_echec_connexion=0)
            mock_internal.return_value = (200, {"hasActiveOrders": True})
            r_block = self.client.delete("/api/v1/users/me", {"motDePasse": "SecretOkok123!", "hasActiveOrders": False}, format="json")
            self.assertEqual(r_block.status_code, 409)

            # No active orders -> 200 + RGPD anonymization + Redis revocation
            mock_internal.return_value = (200, {"hasActiveOrders": False})
            r_del = self.client.delete("/api/v1/users/me", {"motDePasse": "SecretOkok123!", "motif": "Test"}, format="json")
            self.assertEqual(r_del.status_code, 200)
            u = CompteUtilisateur.objects.get(id_utilisateur=r_patch.data["id_utilisateur"])
            self.assertEqual(u.statut_compte, "SUPPRIME")
            self.assertTrue(u.telephone.startswith("DEL-"))
            self.assertEqual(self.client.get("/api/v1/users/me").status_code, 401)

    @patch("accounts.services.call_internal_service")
    @patch("accounts.services.publish_domain_event")
    def test_staff_provisioning_change_password_and_admin_suspend(self, mock_pub, mock_internal):
        fake_redis = _FakeRedisCache()
        with override_settings(OKOK_REDIS_CACHE=fake_redis):
            mock_internal.return_value = (201, {"ok": True})
            admin_data = self._register_and_activate("+237690000400", nom="Admin")
            CompteUtilisateur.objects.filter(id_utilisateur=admin_data["id_utilisateur"]).update(
                role=CompteUtilisateur.objects.get(id_utilisateur=admin_data["id_utilisateur"]).role
            )
            from accounts.models import RoleActeur
            admin_role, _ = RoleActeur.objects.get_or_create(code_role="ADMIN", defaults={"libelle": "Admin", "permissions_json": {"all": True}})
            CompteUtilisateur.objects.filter(id_utilisateur=admin_data["id_utilisateur"]).update(role=admin_role)

            admin_tok = connexion_admin(self.client, "+237690000400", "SecretOkok123!").data["accessToken"]
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")

            # POST /users/staff creates NON_ACTIVE staff & publishes temp_password
            r_staff = self.client.post("/api/v1/users/staff", {
                "role": "LIVREUR",
                "nom": "Tchoupo",
                "telephone": "+237690000444",
                "infosMetier": {"vehicule": "Moto", "plaque": "CE-999"},
            }, format="json")
            self.assertEqual(r_staff.status_code, 201)
            self.assertEqual(r_staff.data["statut_compte"], "NON_ACTIVE")
            self.assertTrue(r_staff.data["doit_changer_mdp"])
            staff_id = r_staff.data["id_utilisateur"]

            # Verify temp password was emitted in notification event
            sent_evt = mock_pub.call_args[0][1]
            temp_pwd = sent_evt["variables"]["password"]

            # GET /users/staff list & PATCH /users/staff/{id}
            self.assertEqual(len(self.client.get("/api/v1/users/staff?role=LIVREUR").data["data"]), 1)
            self.assertEqual(self.client.patch(f"/api/v1/users/staff/{staff_id}", {"adresse": "Melen"}, format="json").status_code, 200)

            # Staff logs in with temp password & activates via /auth/change-password
            self.client.credentials()
            r_slogin = self.client.post("/api/v1/auth/login", {"telephone": "+237690000444", "motDePasse": temp_pwd}, format="json")
            self.assertEqual(r_slogin.status_code, 200)
            staff_tok = r_slogin.data["accessToken"]
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {staff_tok}")
            r_chpwd = self.client.post("/api/v1/auth/change-password", {
                "ancienMotDePasse": temp_pwd,
                "nouveauMotDePasse": "NewStaffPass123!",
            }, format="json")
            self.assertEqual(r_chpwd.status_code, 200)
            self.assertEqual(r_chpwd.data["statut_compte"], "ACTIF")

            # Admin suspends staff -> revokes staff active tokens immediately via Redis
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")
            self.assertEqual(self.client.post(f"/api/v1/users/{staff_id}/statut", {"action": "SUSPENDRE"}, format="json").status_code, 200)
            r_slogin2 = self.client.post("/api/v1/auth/login", {"telephone": "+237690000444", "motDePasse": "NewStaffPass123!"}, format="json")
            self.assertEqual(r_slogin2.status_code, 403)
            self.assertEqual(self.client.post(f"/api/v1/users/{staff_id}/statut", {"action": "REACTIVER"}, format="json").status_code, 200)

            # B-15 : GET /users?role=CLIENT&q=... + GET /users/{id} + /internal/users/{id}
            client_u = self._register_and_activate("+237690000555", nom="Fotsing")
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")
            r_ulist = self.client.get("/api/v1/users?role=CLIENT&q=Fotsing")
            self.assertEqual(r_ulist.status_code, 200)
            self.assertEqual(len(r_ulist.data["data"]), 1)
            r_udet = self.client.get(f"/api/v1/users/{client_u['id_utilisateur']}")
            self.assertEqual(r_udet.status_code, 200)
            self.assertNotIn("mot_de_passe_hache", r_udet.data)

    def test_pii_redaction_masks_cameroonian_phone_numbers(self):
        filt = PIIRedactionFilter()

        def rendu(msg, *args):
            rec = logging.LogRecord("test", logging.INFO, __file__, 1, msg, args, None)
            filt.filter(rec)
            return rec.getMessage()

        for numero in (
            "+237690009999",
            "+237 690 00 99 99",
            "00237690009999",
            "237690009999",
            "%2B237690009999",
            "690009999",
            "6 90 00 99 99",
            "690-00-99-99",
            "222231234",
        ):
            self.assertEqual(rendu("client %s.", numero), "client [REDACTED].", numero)
        self.assertEqual(rendu("GET /x?telephone=690009999&a=1"), "GET /x?telephone=[REDACTED]&a=1")

        for texte in (
            "montant 15000 FCFA, stock 42, HTTP 200",
            "horodatage 1766750000, reference 123456789",
            "transaction 1690009999123, solde 12.690009999",
            "id 690a0b1c-1234-4abc-8def-690009999123",
            "id 69000999-9123-4567-8901-234567890123",
            "id 12345678-6900-0999-9000-000000000000",
            "commande CMD-690009999",
        ):
            self.assertEqual(rendu(texte), texte)


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM)
class AppKeyAndSeedTests(APITestCase):
    def test_seed_admin_idempotence_and_missing_password(self):
        with patch.dict(os.environ, {"SEED_ADMIN_TELEPHONE": "+237600000000", "SEED_ADMIN_PASSWORD": ""}, clear=False):
            with self.assertRaises(CommandError):
                call_command("seed_admin")

        with patch.dict(
            os.environ,
            {"SEED_ADMIN_TELEPHONE": "+237600000000", "SEED_ADMIN_PASSWORD": "SeedAdminPass123!", "SEED_ADMIN_NOM": "SuperAdmin"},
            clear=False,
        ):
            sortie = StringIO()
            call_command("seed_admin", stdout=sortie)
            call_command("seed_admin", stdout=sortie)

        self.assertNotIn("600000000", sortie.getvalue())
        self.assertNotIn("600000000", str(list(JournalActivite.objects.filter(type_action="SEED_ADMIN_INIT").values())))
        admins = CompteUtilisateur.objects.filter(role__code_role="ADMIN")
        self.assertEqual(admins.count(), 1)
        admin = admins.first()
        self.assertEqual(admin.statut_compte, "ACTIF")
        self.assertTrue(admin.doit_changer_mdp)
        self.assertEqual(admin.telephone, "+237600000000")

    def test_seed_bootstrap_app_key_idempotence(self):
        with patch.dict(
            os.environ,
            {"APP_KEY_PEPPER": "test-pepper-secret", "BOOTSTRAP_APP_KEY": "ok_app_bootstrap_test_token_123456"},
            clear=False,
        ):
            call_command("seed_bootstrap_app_key")
            call_command("seed_bootstrap_app_key")
            apps = ApplicationClient.objects.filter(nom="bootstrap")
            self.assertEqual(apps.count(), 1)
            self.assertEqual(apps.first().cle_hachee, hash_app_key("ok_app_bootstrap_test_token_123456"))
            self.assertTrue(AppKeyService.verify("ok_app_bootstrap_test_token_123456"))

    def test_app_key_lifecycle_redis_verify_and_rbac(self):
        fake_redis = _FakeRedisCache()
        with override_settings(OKOK_REDIS_CACHE=fake_redis):
            with patch.dict(
                os.environ,
                {
                    "INTERNAL_SERVICE_TOKEN": "test_s2s_secret",
                    "APP_KEY_PEPPER": "test-pepper-secret",
                    "SEED_ADMIN_TELEPHONE": "+237600000000",
                    "SEED_ADMIN_PASSWORD": "SeedAdminPass123!",
                },
                clear=False,
            ):
                call_command("seed_admin")
                # Client non-admin interdit (403)
                RoleActeur.objects.get_or_create(code_role="CLIENT", defaults={"libelle": "Client", "permissions_json": {}})
                self.client.post("/api/v1/auth/register", {"nom": "User", "telephone": "+237690009999", "motDePasse": "SecretOkok123!"}, format="json")
                otp = VerificationOtp.objects.filter(telephone_cible="+237690009999").latest("date_creation")
                otp.code_hache = _hash_otp("123456")
                otp.save(update_fields=["code_hache"])
                self.client.post("/api/v1/auth/verify-otp", {"telephone": "+237690009999", "codeOtp": "123456"}, format="json")
                user_tok = self.client.post("/api/v1/auth/login", {"telephone": "+237690009999", "motDePasse": "SecretOkok123!"}, format="json").data["accessToken"]
                self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {user_tok}")
                self.assertEqual(self.client.get("/api/v1/admin/app-keys").status_code, 403)

                # Admin seed login + creation cle
                self.client.credentials()
                admin_tok = connexion_admin(self.client, "+237600000000", "SeedAdminPass123!").data["accessToken"]
                self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")

                r_create = self.client.post("/api/v1/admin/app-keys", {"nom": "front-angular", "description": "SPA Angular"}, format="json")
                self.assertEqual(r_create.status_code, 201)
                plain_key = r_create.data["cle"]
                app_id = r_create.data["id_application"]
                self.assertTrue(plain_key.startswith("ok_app_"))

                # Duplicate nom -> 409 Conflict
                self.assertEqual(self.client.post("/api/v1/admin/app-keys", {"nom": "front-angular"}, format="json").status_code, 409)

                # Listing ne doit jamais exposer cle ni cle_hachee
                r_list = self.client.get("/api/v1/admin/app-keys")
                self.assertEqual(r_list.status_code, 200)
                self.assertEqual(len(r_list.data["data"]), 1)
                self.assertNotIn("cle", r_list.data["data"][0])
                self.assertNotIn("cle_hachee", r_list.data["data"][0])

                # /internal/app-keys/verify sans token S2S -> 403
                self.client.credentials()
                self.assertEqual(self.client.get("/internal/app-keys/verify", HTTP_X_APP_KEY=plain_key).status_code, 403)

                # /internal/app-keys/verify valide -> 204 ; absent -> 401
                self.assertEqual(
                    self.client.get(
                        "/internal/app-keys/verify",
                        HTTP_X_INTERNAL_SERVICE_TOKEN="test_s2s_secret",
                        HTTP_X_APP_KEY=plain_key,
                    ).status_code,
                    204,
                )
                self.assertEqual(
                    self.client.get(
                        "/internal/app-keys/verify",
                        HTTP_X_INTERNAL_SERVICE_TOKEN="test_s2s_secret",
                    ).status_code,
                    401,
                )

                # Rotation invalide ancienne cle dans Redis et active la nouvelle
                self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")
                r_rot = self.client.post(f"/api/v1/admin/app-keys/{app_id}/rotate", {}, format="json")
                self.assertEqual(r_rot.status_code, 200)
                new_key = r_rot.data["cle"]
                self.assertNotEqual(new_key, plain_key)

                self.client.credentials()
                self.assertEqual(
                    self.client.get(
                        "/internal/app-keys/verify",
                        HTTP_X_INTERNAL_SERVICE_TOKEN="test_s2s_secret",
                        HTTP_X_APP_KEY=plain_key,
                    ).status_code,
                    401,
                )
                self.assertEqual(
                    self.client.get(
                        "/internal/app-keys/verify",
                        HTTP_X_INTERNAL_SERVICE_TOKEN="test_s2s_secret",
                        HTTP_X_APP_KEY=new_key,
                    ).status_code,
                    204,
                )

                # Revocation -> 204 DELETE puis 401 immediat
                self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")
                self.assertEqual(self.client.delete(f"/api/v1/admin/app-keys/{app_id}").status_code, 204)
                self.client.credentials()
                self.assertEqual(
                    self.client.get(
                        "/internal/app-keys/verify",
                        HTTP_X_INTERNAL_SERVICE_TOKEN="test_s2s_secret",
                        HTTP_X_APP_KEY=new_key,
                    ).status_code,
                    401,
                )
                self.assertTrue(JournalActivite.objects.filter(type_action="CREATION_CLE_APP").exists())
                self.assertTrue(JournalActivite.objects.filter(type_action="ROTATION_CLE_APP").exists())
                self.assertTrue(JournalActivite.objects.filter(type_action="REVOCATION_CLE_APP").exists())

    def test_pii_redaction_covers_app_key_and_https_settings(self):
        filt = PIIRedactionFilter()
        rec = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Header X-App-Key: ok_app_secret123 et cle_application=ok_app_abc",
            args=(),
            exc_info=None,
        )
        filt.filter(rec)
        self.assertNotIn("ok_app_secret123", rec.getMessage())
        self.assertNotIn("ok_app_abc", rec.getMessage())

        with patch.dict(os.environ, {"HTTPS_ENABLED": "true"}, clear=False):
            sec = build_https_security_settings()
            self.assertEqual(sec["SECURE_PROXY_SSL_HEADER"], ("HTTP_X_FORWARDED_PROTO", "https"))
            self.assertEqual(sec["SECURE_HSTS_SECONDS"], 31536000)
            self.assertTrue(sec["SESSION_COOKIE_SECURE"])
            self.assertTrue(sec["CSRF_COOKIE_SECURE"])


class SeedTestAccountsTests(APITestCase):
    @patch("accounts.management.commands.seed_test_accounts.call_internal_service", return_value=(201, {}))
    def test_creates_one_active_account_per_role_and_is_idempotent(self, mock_int):
        from io import StringIO

        out = StringIO()
        call_command("seed_test_accounts", "--email", "CLIENT=client.test@example.com", stdout=out)
        roles = dict(CompteUtilisateur.objects.filter(telephone__startswith="+23769900000").values_list("role__code_role", "statut_compte"))
        self.assertEqual(roles, {"CLIENT": "ACTIF", "FOURNISSEUR": "ACTIF", "LIVREUR": "ACTIF"})
        self.assertEqual(CompteUtilisateur.objects.get(telephone="+237699000001").email, "client.test@example.com")
        urls = [c.args[0] for c in mock_int.call_args_list]
        self.assertTrue(any(u.endswith("/fournisseurs") for u in urls) and any(u.endswith("/livreurs") for u in urls))

        # Le mot de passe affiche permet de se connecter.
        ligne = next(l for l in out.getvalue().splitlines() if l.startswith("CLIENT"))
        pwd = ligne.split()[2]
        self.assertTrue(CompteUtilisateur.objects.get(telephone="+237699000001").mot_de_passe_hache)
        from django.contrib.auth.hashers import check_password
        self.assertTrue(check_password(pwd, CompteUtilisateur.objects.get(telephone="+237699000001").mot_de_passe_hache))

        # Second passage : rien de cree, aucun mot de passe reaffiche.
        out2 = StringIO()
        call_command("seed_test_accounts", stdout=out2)
        self.assertEqual(CompteUtilisateur.objects.filter(telephone__startswith="+23769900000").count(), 3)
        self.assertFalse(CompteUtilisateur.objects.filter(role__code_role="ADMIN", telephone__startswith="+23769900000").exists())
        self.assertNotIn(pwd, out2.getvalue())
        self.assertIn("(inchange)", out2.getvalue())

        # --reset-passwords : nouveau mot de passe, l'ancien ne marche plus.
        out3 = StringIO()
        call_command("seed_test_accounts", "--reset-passwords", stdout=out3)
        new_pwd = next(l for l in out3.getvalue().splitlines() if l.startswith("CLIENT")).split()[2]
        self.assertNotEqual(pwd, new_pwd)
        self.assertFalse(check_password(pwd, CompteUtilisateur.objects.get(telephone="+237699000001").mot_de_passe_hache))


class SeedSharedPasswordTests(APITestCase):
    @patch("accounts.management.commands.seed_test_accounts.call_internal_service", return_value=(201, {}))
    def test_shared_password_from_environment_applies_to_all_accounts(self, _mock):
        from io import StringIO
        from django.contrib.auth.hashers import check_password

        with patch.dict(os.environ, {"SEED_TEST_PASSWORD": "Mot2Passe-Commun-Test"}, clear=False):
            call_command("seed_test_accounts", stdout=StringIO())
        comptes = CompteUtilisateur.objects.filter(telephone__startswith="+23769900000")
        self.assertEqual(comptes.count(), 3)
        self.assertTrue(all(check_password("Mot2Passe-Commun-Test", c.mot_de_passe_hache) for c in comptes))

    def test_too_short_shared_password_is_refused(self):
        from django.core.management.base import CommandError

        with patch.dict(os.environ, {"SEED_TEST_PASSWORD": "court"}, clear=False):
            with self.assertRaises(CommandError):
                call_command("seed_test_accounts")
        self.assertEqual(CompteUtilisateur.objects.filter(telephone__startswith="+23769900000").count(), 0)


class SeedRandomTestAccountsTests(APITestCase):
    PATCH = "accounts.management.commands.seed_test_accounts.call_internal_service"

    def _run(self, *args, env=None):
        from io import StringIO

        with patch(self.PATCH, return_value=(201, {})), patch.dict(os.environ, env or {}, clear=False):
            call_command("seed_random_test_accounts", *args, stdout=StringIO(), stderr=StringIO())

    def test_creates_requested_count_with_rotating_roles_and_unique_phones(self):
        self._run("--count", "6")
        comptes = CompteUtilisateur.objects.filter(telephone__startswith="+2376991")
        self.assertEqual(comptes.count(), 6)
        self.assertEqual(len({c.telephone for c in comptes}), 6)
        self.assertEqual(sorted(c.role.code_role for c in comptes), ["CLIENT"] * 2 + ["FOURNISSEUR"] * 2 + ["LIVREUR"] * 2)
        self.assertTrue(all(c.statut_compte == CompteUtilisateur.Statut.ACTIF and not c.doit_changer_mdp for c in comptes))

    def test_role_option_restricts_roles(self):
        self._run("--count", "3", "--role", "CLIENT")
        roles = set(CompteUtilisateur.objects.filter(telephone__startswith="+2376991").values_list("role__code_role", flat=True))
        self.assertEqual(roles, {"CLIENT"})

    def test_shared_password_applies_and_login_hash_matches(self):
        from django.contrib.auth.hashers import check_password

        self._run("--count", "2", env={"SEED_TEST_PASSWORD": "Mot2Passe-Commun-Test"})
        for c in CompteUtilisateur.objects.filter(telephone__startswith="+2376991"):
            self.assertTrue(check_password("Mot2Passe-Commun-Test", c.mot_de_passe_hache))

    def test_count_out_of_range_is_refused(self):
        from django.core.management.base import CommandError

        for bad in ("0", "51"):
            with self.assertRaises(CommandError):
                self._run("--count", bad)
        self.assertEqual(CompteUtilisateur.objects.filter(telephone__startswith="+2376991").count(), 0)

    def test_purge_removes_only_random_range(self):
        self._run()
        fixe = CompteUtilisateur.objects.create(
            role=RoleActeur.objects.get(code_role="CLIENT"), nom="Fixe", telephone="+237699000001",
            mot_de_passe_hache="x", statut_compte=CompteUtilisateur.Statut.ACTIF,
        )
        self._run("--purge")
        self.assertEqual(CompteUtilisateur.objects.filter(telephone__startswith="+2376991").count(), 0)
        self.assertTrue(CompteUtilisateur.objects.filter(pk=fixe.pk).exists())


@override_settings(JWT_PRIVATE_KEY=_PRIV_PEM, JWT_PUBLIC_KEY=_PUB_PEM)
class OtpEmailCopyTests(APITestCase):
    """Un compte avec e-mail recoit son code OTP par e-mail plutot que par SMS (EMAIL_AVANT_SMS)."""

    @staticmethod
    def _events(mock_pub):
        return [c.args[1] for c in mock_pub.call_args_list if c.args and c.args[0] == "events:notification"]

    def _register_with_email(self, mock_pub):
        r = self.client.post(
            "/api/v1/auth/register",
            {"nom": "Ndi", "telephone": "+237690004001", "email": "ndi@example.com", "motDePasse": "SecretOkok123!", "confirmationMotDePasse": "SecretOkok123!"},
            format="json",
        )
        self.assertEqual(r.status_code, 201)
        return [e for e in self._events(mock_pub) if e["code_evenement"] == "OTP_INSCRIPTION"]

    @patch.dict("os.environ", {"EMAIL_AVANT_SMS": "true"})
    @patch("accounts.services.publish_domain_event")
    def test_register_with_email_publishes_email_only(self, mock_pub):
        otp_events = self._register_with_email(mock_pub)
        self.assertEqual([(e["canal"], e["contact_destinataire"]) for e in otp_events], [("EMAIL", "ndi@example.com")])

    @patch.dict("os.environ", {"EMAIL_AVANT_SMS": "false"})
    @patch("accounts.services.publish_domain_event")
    def test_register_with_email_sms_first_publishes_sms_and_email(self, mock_pub):
        otp_events = self._register_with_email(mock_pub)
        self.assertEqual({(e["canal"], e["contact_destinataire"]) for e in otp_events}, {("SMS", "+237690004001"), ("EMAIL", "ndi@example.com")})
        self.assertEqual(otp_events[0]["variables"], otp_events[1]["variables"])  # meme code sur les deux canaux

    @patch("accounts.services.publish_domain_event")
    def test_register_without_email_publishes_sms_only(self, mock_pub):
        self.client.post(
            "/api/v1/auth/register",
            {"nom": "Ndi", "telephone": "+237690004002", "motDePasse": "SecretOkok123!", "confirmationMotDePasse": "SecretOkok123!"},
            format="json",
        )
        self.assertEqual([e["canal"] for e in self._events(mock_pub) if e["code_evenement"] == "OTP_INSCRIPTION"], ["SMS"])

    @patch.dict("os.environ", {"INTERNAL_SERVICE_TOKEN": "test_s2s_secret"})
    def test_internal_user_detail_exposes_email_for_notification(self):
        role = RoleActeur.objects.get_or_create(code_role="CLIENT", defaults={"libelle": "Client"})[0]
        avec = CompteUtilisateur.objects.create(role=role, nom="Avec", telephone="+237690004010", email="avec@example.com", mot_de_passe_hache="x")
        sans = CompteUtilisateur.objects.create(role=role, nom="Sans", telephone="+237690004011", mot_de_passe_hache="x")
        for compte, attendu in ((avec, "avec@example.com"), (sans, "")):
            r = self.client.get(f"/internal/users/{compte.id_utilisateur}", HTTP_X_INTERNAL_SERVICE_TOKEN="test_s2s_secret")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["email"], attendu)
        self.assertEqual(self.client.get(f"/internal/users/{avec.id_utilisateur}").status_code, 403)
