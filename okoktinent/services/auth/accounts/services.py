"""Business services for Auth microservice (JWT RS256, OTP, RBAC, Lockout, Audit, RGPD)."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import uuid
from datetime import timedelta
from typing import Any

import jwt
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from okok_common.auth import is_jti_revoked, load_jwt_public_key
from okok_common.events import call_internal_service, publish_domain_event
from okok_common.exceptions import (
    BadRequestProblem,
    ConflictProblem,
    ForbiddenProblem,
    NotFoundProblem,
    TooManyRequestsProblem,
    UnauthorizedProblem,
    UnprocessableProblem,
)

from . import limites, totp
from .models import (
    CompteUtilisateur,
    JetonRafraichissement,
    JournalActivite,
    RoleActeur,
    VerificationOtp,
)

DEFAULT_ROLES = [
    ("CLIENT", "Client", {"panier": True, "commande": True, "avis": True}),
    ("FOURNISSEUR", "Fournisseur", {"catalogue": True, "preparation": True}),
    ("LIVREUR", "Livreur", {"courses": True, "gps": True, "remise": True}),
    ("ADMIN", "Administrateur", {"all": True}),
    ("SUPERVISEUR", "Superviseur", {"incidents": True, "audit": True}),
]


def ensure_default_roles() -> None:
    if RoleActeur.objects.count() >= len(DEFAULT_ROLES):
        return
    for code, libelle, perms in DEFAULT_ROLES:
        RoleActeur.objects.get_or_create(
            code_role=code,
            defaults={"libelle": libelle, "permissions_json": perms},
        )


def _hash_otp(code: str) -> str:
    salt = settings.SECRET_KEY.encode("utf-8")
    return hmac.new(salt, code.encode("utf-8"), hashlib.sha256).hexdigest()


def _load_private_key() -> str:
    val = getattr(settings, "JWT_PRIVATE_KEY", "")
    if val:
        return val
    env_pem = os.environ.get("JWT_PRIVATE_KEY_PEM", "").strip()
    if env_pem:
        return env_pem.replace("\\n", "\n")
    path = os.environ.get("JWT_PRIVATE_KEY_FILE", "")
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    raise RuntimeError("Clé privée JWT RS256 absente.")


def _log_audit(user: CompteUtilisateur | None, action: str, ip: str, details: dict[str, Any] | None = None) -> None:
    JournalActivite.objects.create(
        utilisateur=user,
        type_action=action,
        adresse_ip=ip or "",
        details_json=details or {},
    )


def _revoke_in_redis(jti: str, ttl_sec: int = 900) -> None:
    rc = getattr(settings, "OKOK_REDIS_CACHE", None)
    if rc is not None and jti:
        try:
            rc.setex(f"jwt:revoked:{jti}", max(ttl_sec, 60), "1")
        except Exception:
            pass


def _revoke_all_user_tokens_in_redis(user_id: Any) -> None:
    rc = getattr(settings, "OKOK_REDIS_CACHE", None)
    if rc is not None:
        try:
            ttl = getattr(settings, "JWT_REFRESH_TTL_DAYS", 7) * 86400
            rc.setex(f"jwt:user_revoked_after:{user_id}", ttl, str(int(timezone.now().timestamp())))
        except Exception:
            pass


def _issue_otp(user: CompteUtilisateur, telephone_cible: str, motif: str, duree_min: int = 10) -> str:
    VerificationOtp.objects.filter(
        utilisateur=user,
        motif=motif,
        est_consomme=False,
    ).update(est_consomme=True)
    code = f"{secrets.randbelow(1000000):06d}"
    VerificationOtp.objects.create(
        utilisateur=user,
        telephone_cible=telephone_cible,
        code_hache=_hash_otp(code),
        motif=motif,
        date_expiration=timezone.now() + timedelta(minutes=duree_min),
    )
    return code


def _notifier_email_ou_sms(event: dict[str, Any], email: str | None) -> None:
    """Envoie le message par e-mail si le compte a une adresse, sinon par SMS.

    Aucun fournisseur SMS n'est paye pour la preuve de concept : l'e-mail est le canal qui atteint
    vraiment l'utilisateur (code OTP, identifiants provisoires). EMAIL_AVANT_SMS=false remet le SMS
    en canal principal, avec une copie par e-mail.
    """
    email_avant_sms = os.environ.get("EMAIL_AVANT_SMS", "true").lower() == "true"
    if email and email_avant_sms:
        publish_domain_event("events:notification", {**event, "canal": "EMAIL", "contact_destinataire": email})
        return
    publish_domain_event("events:notification", event)
    if email:
        publish_domain_event("events:notification", {**event, "canal": "EMAIL", "contact_destinataire": email})


MSG_TROP_D_ECHECS = "Trop d'échecs."
MOTIFS_ACTIVATION = ("INSCRIPTION", "CHANGEMENT_NUMERO")
SEL_TOTP = "okok-login-totp"
DUREE_JETON_TOTP_SEC = 300
MOTIF_REINIT = "REINITIALISATION_MDP"
DUREE_CODE_REINIT_MIN = 15
MSG_TROP_DE_CODES = "Trop de codes incorrects."
MSG_CODE_INVALIDE = "Code incorrect ou expiré. Demandez un nouveau code si besoin."

_HASH_FACTICE: str | None = None


def _hash_factice() -> str:
    """Hachage de reference pour un numero inconnu : la verification prend le meme temps (R31)."""
    global _HASH_FACTICE
    if _HASH_FACTICE is None:
        _HASH_FACTICE = make_password(secrets.token_urlsafe(16))
    return _HASH_FACTICE


def valider_mot_de_passe(mdp: str, *, nom: str = "", prenom: str = "", telephone: str = "", email: str = "") -> None:
    """Refuse les mots de passe courts, courants, uniquement numeriques ou reprenant nom, numero ou e-mail (R31)."""
    try:
        validate_password(mdp)
    except ValidationError as exc:
        raise UnprocessableProblem(
            "Mot de passe trop simple ou trop courant : choisissez-en un autre, d'au moins 8 caractères."
        ) from exc
    bas = mdp.lower()
    chiffres_tel = "".join(c for c in telephone if c.isdigit())
    reprises = [nom, prenom, email.split("@")[0], chiffres_tel[-8:]]
    if any(len(r) >= 4 and r.lower() in bas for r in reprises if r):
        raise UnprocessableProblem("Le mot de passe ne doit pas reprendre votre nom, votre numéro ou votre e-mail.")


def _prevenir_titulaire(user: CompteUtilisateur, email: str | None) -> None:
    """Previent le titulaire d'un numero ou d'un e-mail qu'une inscription a ete tentee avec (R31)."""
    _notifier_email_ou_sms(
        {
            "id_evenement_source": f"register-existing:{user.id_utilisateur}:{int(timezone.now().timestamp()) // 600}",
            "code_evenement": "INSCRIPTION_COMPTE_EXISTANT",
            "id_utilisateur_ref": str(user.id_utilisateur),
            "canal": "SMS",
            "contact_destinataire": user.telephone,
            "langue": user.langue_preferee,
            "variables": {"nom": user.nom},
        },
        email=email or None,
    )


class AuthService:
    """Implements all Auth endpoints and rules cleanly."""

    @staticmethod
    def register_client(
        *,
        nom: str,
        prenom: str,
        telephone: str,
        email: str | None,
        adresse: str = "",
        mot_de_passe: str,
        langue: str,
        ip: str,
    ) -> None:
        """Inscription. La reponse est la meme que le numero ou l'e-mail soit libre ou deja pris (R31).

        - numero libre (et e-mail libre) : compte cree, code OTP envoye ;
        - numero en attente d'activation : informations mises a jour, nouveau code (au plus un par minute) ;
        - numero ou e-mail deja utilise par un compte actif : rien n'est cree, le titulaire est prevenu.
        """
        ensure_default_roles()
        valider_mot_de_passe(mot_de_passe, nom=nom, prenom=prenom, telephone=telephone, email=email or "")
        existing = CompteUtilisateur.objects.filter(telephone=telephone).first()
        email_pris = (
            CompteUtilisateur.objects.filter(email=email).exclude(telephone=telephone).first() if email else None
        )

        if existing and existing.statut_compte != CompteUtilisateur.Statut.NON_ACTIVE:
            _prevenir_titulaire(existing, existing.email)
            _log_audit(existing, "REGISTER_EXISTING_PHONE", ip)
            return
        if email_pris:
            _prevenir_titulaire(email_pris, email)
            _log_audit(email_pris, "REGISTER_EXISTING_EMAIL", ip)
            return

        if existing:
            # Compte jamais active : la personne qui recevra le code en deviendra titulaire.
            recent = VerificationOtp.objects.filter(
                utilisateur=existing, motif="INSCRIPTION", date_creation__gt=timezone.now() - timedelta(seconds=60)
            ).exists()
            if recent:
                return
            existing.nom, existing.prenom, existing.adresse = nom, prenom, adresse
            existing.email = email or None
            existing.mot_de_passe_hache = make_password(mot_de_passe)
            existing.langue_preferee = langue
            existing.date_consentement = timezone.now()
            existing.version_politique = settings.POLITIQUE_CONFIDENTIALITE_VERSION
            try:
                with transaction.atomic():
                    existing.save(
                        update_fields=[
                            "nom", "prenom", "adresse", "email", "mot_de_passe_hache", "langue_preferee",
                            "date_consentement", "version_politique",
                        ]
                    )
                    code = _issue_otp(existing, telephone, "INSCRIPTION")
            except IntegrityError:
                return
            user = existing
        else:
            role_client = RoleActeur.objects.get(code_role="CLIENT")
            try:
                with transaction.atomic():
                    user = CompteUtilisateur.objects.create(
                        role=role_client,
                        nom=nom,
                        prenom=prenom,
                        telephone=telephone,
                        email=email or None,
                        adresse=adresse,
                        mot_de_passe_hache=make_password(mot_de_passe),
                        statut_compte=CompteUtilisateur.Statut.NON_ACTIVE,
                        langue_preferee=langue,
                        date_consentement=timezone.now(),
                        version_politique=settings.POLITIQUE_CONFIDENTIALITE_VERSION,
                    )
                    code = _issue_otp(user, telephone, "INSCRIPTION")
            except IntegrityError:
                # Inscription concurrente sur le meme numero ou e-mail : meme reponse que les autres cas.
                return

        _notifier_email_ou_sms(
            {
                "id_evenement_source": f"otp:{user.id_utilisateur}:{int(timezone.now().timestamp())}",
                "code_evenement": "OTP_INSCRIPTION",
                "id_utilisateur_ref": str(user.id_utilisateur),
                "canal": "SMS",
                "contact_destinataire": telephone,
                "langue": langue,
                "variables": {"code": code, "nom": nom},
            },
            email=email or None,
        )
        _log_audit(user, "REGISTER_INITIATED", ip)

    @staticmethod
    def resend_otp(*, telephone: str, ip: str) -> None:
        """Renvoie un code. Sans effet visible (meme reponse) si aucun code n'est attendu pour ce numero (R31)."""
        user = CompteUtilisateur.objects.filter(telephone=telephone).first()
        target_motif = "INSCRIPTION"
        if not user:
            pending_chg = VerificationOtp.objects.select_related("utilisateur").filter(
                telephone_cible=telephone,
                motif="CHANGEMENT_NUMERO",
                est_consomme=False,
            ).order_by("-date_creation").first()
            if not pending_chg:
                return
            user = pending_chg.utilisateur
            target_motif = "CHANGEMENT_NUMERO"
        elif user.statut_compte != CompteUtilisateur.Statut.NON_ACTIVE:
            return

        recent = VerificationOtp.objects.filter(
            telephone_cible=telephone,
            motif=target_motif,
            date_creation__gt=timezone.now() - timedelta(seconds=60),
        ).exists()
        if recent:
            return

        code = _issue_otp(user, telephone, target_motif)
        event_code = "OTP_INSCRIPTION" if target_motif == "INSCRIPTION" else "OTP_CHANGEMENT_NUMERO"
        _notifier_email_ou_sms(
            {
                "id_evenement_source": f"otp-resend:{user.id_utilisateur}:{int(timezone.now().timestamp())}",
                "code_evenement": event_code,
                "id_utilisateur_ref": str(user.id_utilisateur),
                "canal": "SMS",
                "contact_destinataire": telephone,
                "langue": user.langue_preferee,
                "variables": {"code": code, "nom": user.nom},
            },
            email=user.email,
        )
        _log_audit(user, "OTP_RESENT", ip, {"motif": target_motif})

    @staticmethod
    def verify_otp(*, telephone: str, code_otp: str, ip: str) -> CompteUtilisateur:
        cle = f"otp:tel:{telephone}"
        limites.verifier(cle, message=MSG_TROP_DE_CODES)
        # Etape 1 : verifier le code ; l'echec est enregistre meme si la suite echoue.
        with transaction.atomic():
            otp = (
                VerificationOtp.objects.select_for_update()
                .select_related("utilisateur")
                .filter(telephone_cible=telephone, est_consomme=False, motif__in=MOTIFS_ACTIVATION)
                .order_by("-date_creation")
                .first()
            )
            valide = bool(
                otp
                and otp.date_expiration >= timezone.now()
                and otp.nombre_tentatives < 3
                and hmac.compare_digest(otp.code_hache, _hash_otp(code_otp))
            )
            if otp and not valide:
                otp.nombre_tentatives += 1
                otp.save(update_fields=["nombre_tentatives"])

        if not valide:
            # Meme message que le numero existe ou non (R31) ; au-dela de 10 echecs, blocage progressif (R02).
            limites.echec(cle, seuil=10, message=MSG_TROP_DE_CODES)
            raise UnprocessableProblem(MSG_CODE_INVALIDE)

        user = otp.utilisateur
        if user.statut_compte in (CompteUtilisateur.Statut.SUSPENDU, CompteUtilisateur.Statut.SUPPRIME):
            raise ForbiddenProblem(f"Action impossible : compte {user.statut_compte}.")

        # Etape 2 : consommer le code et activer le compte
        try:
            with transaction.atomic():
                otp = VerificationOtp.objects.select_for_update().select_related("utilisateur").get(id_otp=otp.id_otp)
                if otp.est_consomme:
                    raise ConflictProblem("Code OTP déjà consommé.")
                otp.est_consomme = True
                otp.save(update_fields=["est_consomme"])
                user = otp.utilisateur
                if otp.motif == "CHANGEMENT_NUMERO":
                    user.telephone = otp.telephone_cible
                user.statut_compte = CompteUtilisateur.Statut.ACTIF
                user.save(update_fields=["telephone", "statut_compte"])
        except IntegrityError as exc:
            raise ConflictProblem("Ce numéro de téléphone vient d'être attribué à un autre compte.") from exc

        limites.reussite(cle)
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"activated:{user.id_utilisateur}:{int(timezone.now().timestamp())}",
                "code_evenement": "COMPTE_ACTIVE",
                "id_utilisateur_ref": str(user.id_utilisateur),
                "canal": "IN_APP",
                "contact_destinataire": user.telephone,
                "langue": user.langue_preferee,
                "variables": {"nom": user.nom},
            },
        )
        _log_audit(user, "OTP_VERIFIED", ip, {"motif": otp.motif})
        return user

    @staticmethod
    def _issue_tokens(user: CompteUtilisateur) -> dict[str, Any]:
        priv = _load_private_key()
        now = timezone.now()
        jti_access = str(uuid.uuid4())
        jti_refresh = str(uuid.uuid4())

        access_payload = {
            "iss": settings.JWT_ISSUER,
            "sub": str(user.id_utilisateur),
            "role": user.role.code_role,
            "lang": user.langue_preferee,
            "jti": jti_access,
            "token_type": "access",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=settings.JWT_ACCESS_TTL_MIN)).timestamp()),
        }
        refresh_exp = now + timedelta(days=settings.JWT_REFRESH_TTL_DAYS)
        refresh_payload = {
            "iss": settings.JWT_ISSUER,
            "sub": str(user.id_utilisateur),
            "role": user.role.code_role,
            "jti": jti_refresh,
            "token_type": "refresh",
            "iat": int(now.timestamp()),
            "exp": int(refresh_exp.timestamp()),
        }
        JetonRafraichissement.objects.create(
            utilisateur=user,
            identifiant_jti=jti_refresh,
            date_expiration=refresh_exp,
        )
        return {
            "accessToken": jwt.encode(access_payload, priv, algorithm="RS256"),
            "refreshToken": jwt.encode(refresh_payload, priv, algorithm="RS256"),
            "expiresIn": settings.JWT_ACCESS_TTL_MIN * 60,
            "role": user.role.code_role,
            "doitChangerMdp": user.doit_changer_mdp,
        }

    @staticmethod
    def login(*, telephone: str, mot_de_passe: str, ip: str) -> dict[str, Any]:
        """Connexion. Numero inconnu et mot de passe faux donnent la meme reponse (R31).

        Blocage progressif apres 5 echecs sur un numero, ou 20 echecs depuis une adresse IP (R02).
        """
        cle_tel = f"login:tel:{telephone}"
        cle_ip = f"login:ip:{ip}" if ip else ""
        limites.verifier(*[c for c in (cle_tel, cle_ip) if c], message=MSG_TROP_D_ECHECS)

        user = CompteUtilisateur.objects.select_related("role").filter(telephone=telephone).first()
        # Hachage calcule aussi pour un numero inconnu : meme temps de reponse.
        mot_de_passe_ok = check_password(mot_de_passe, user.mot_de_passe_hache if user else _hash_factice())
        if not user or not mot_de_passe_ok:
            if user:
                _log_audit(user, "LOGIN_FAILED", ip)
            else:
                _log_audit(None, "LOGIN_FAILED_UNKNOWN", ip, {"tel": telephone[-4:]})
            if cle_ip:
                limites.echec(cle_ip, seuil=20, message=MSG_TROP_D_ECHECS)
            limites.echec(cle_tel, seuil=5, message=MSG_TROP_D_ECHECS)
            raise UnauthorizedProblem("Identifiants invalides.")

        if user.expiration_provisoire and user.expiration_provisoire < timezone.now() and user.doit_changer_mdp:
            raise UnauthorizedProblem("Identifiants provisoires expirés (72 h). Contactez un administrateur.")

        # UC-06: provisional staff starts NON_ACTIVE and activates on password change
        is_provisional_staff = (
            user.statut_compte == CompteUtilisateur.Statut.NON_ACTIVE
            and user.doit_changer_mdp
            and user.role.code_role in {"LIVREUR", "FOURNISSEUR"}
        )
        if user.statut_compte != CompteUtilisateur.Statut.ACTIF and not is_provisional_staff:
            raise ForbiddenProblem(f"Compte {user.statut_compte}. Accès refusé.")

        limites.reussite(cle_tel)
        if user.role.code_role == "ADMIN":
            # R29 : un administrateur ne recoit ses jetons qu'apres le code TOTP (login/totp).
            _log_audit(user, "LOGIN_PASSWORD_OK_TOTP_PENDING", ip)
            return AuthService._defi_totp(user)
        tokens = AuthService._issue_tokens(user)
        _log_audit(user, "LOGIN_SUCCESS", ip)
        return tokens

    @staticmethod
    def _defi_totp(user: CompteUtilisateur) -> dict[str, Any]:
        defi: dict[str, Any] = {
            "totpRequis": True,
            "totpAConfigurer": not user.totp_actif,
            "jetonTotp": signing.dumps({"uid": str(user.id_utilisateur)}, salt=SEL_TOTP),
            "role": user.role.code_role,
        }
        if not user.totp_actif:
            secret = totp.dechiffrer(user.totp_secret_chiffre) if user.totp_secret_chiffre else None
            if not secret:
                secret = totp.nouveau_secret()
                user.totp_secret_chiffre = totp.chiffrer(secret)
                user.totp_dernier_pas = None
                user.save(update_fields=["totp_secret_chiffre", "totp_dernier_pas"])
            defi["secretTotp"] = secret
            defi["otpauthUri"] = totp.uri_otpauth(secret, user.telephone)
        return defi

    @staticmethod
    def login_totp(*, jeton_totp: str, code: str, ip: str) -> dict[str, Any]:
        """Deuxieme etape de connexion d'un administrateur : verifie le code TOTP (R29)."""
        try:
            data = signing.loads(jeton_totp, salt=SEL_TOTP, max_age=DUREE_JETON_TOTP_SEC)
        except signing.BadSignature as exc:
            raise UnauthorizedProblem("Étape expirée : reconnectez-vous avec votre mot de passe.") from exc
        cle = f"totp:user:{data.get('uid')}"
        limites.verifier(cle, message=MSG_TROP_D_ECHECS)
        with transaction.atomic():
            user = (
                CompteUtilisateur.objects.select_for_update().select_related("role")
                .filter(id_utilisateur=data.get("uid"), statut_compte=CompteUtilisateur.Statut.ACTIF, role__code_role="ADMIN")
                .first()
            )
            secret = totp.dechiffrer(user.totp_secret_chiffre) if user and user.totp_secret_chiffre else None
            if not user or not secret:
                raise UnauthorizedProblem("Étape expirée : reconnectez-vous avec votre mot de passe.")
            pas = totp.verifier(secret, code, dernier_pas=user.totp_dernier_pas)
            if pas is not None:
                premiere_fois = not user.totp_actif
                user.totp_dernier_pas = pas
                user.totp_actif = True
                user.save(update_fields=["totp_dernier_pas", "totp_actif"])
        if pas is None:
            _log_audit(user, "LOGIN_TOTP_FAILED", ip)
            limites.echec(cle, seuil=5, message=MSG_TROP_D_ECHECS)
            raise UnauthorizedProblem("Code de vérification incorrect.")
        limites.reussite(cle)
        if premiere_fois:
            _log_audit(user, "TOTP_ENROLLED", ip)
        tokens = AuthService._issue_tokens(user)
        _log_audit(user, "LOGIN_SUCCESS", ip, {"totp": True})
        return tokens

    @staticmethod
    def reset_totp(*, id_utilisateur: str, acteur: CompteUtilisateur | None, ip: str) -> CompteUtilisateur:
        """Retire le second facteur d'un administrateur (telephone perdu) : il le reconfigurera a sa prochaine connexion."""
        user = CompteUtilisateur.objects.select_related("role").filter(id_utilisateur=id_utilisateur).first()
        if not user:
            raise NotFoundProblem("Compte utilisateur introuvable.")
        if acteur is not None and acteur.id_utilisateur == user.id_utilisateur:
            raise ForbiddenProblem("Un autre administrateur doit réinitialiser votre second facteur.")
        user.totp_secret_chiffre = ""
        user.totp_actif = False
        user.totp_dernier_pas = None
        user.save(update_fields=["totp_secret_chiffre", "totp_actif", "totp_dernier_pas"])
        JetonRafraichissement.objects.filter(utilisateur=user).update(est_revoque=True)
        _revoke_all_user_tokens_in_redis(user.id_utilisateur)
        _log_audit(acteur, "TOTP_RESET", ip, {"cible": str(user.id_utilisateur)})
        return user

    @staticmethod
    def change_password(*, user: CompteUtilisateur, ancien_mdp: str, nouveau_mdp: str, access_jti: str, ip: str) -> CompteUtilisateur:
        cle = f"mdp:user:{user.id_utilisateur}"
        limites.verifier(cle, message=MSG_TROP_D_ECHECS)
        if not check_password(ancien_mdp, user.mot_de_passe_hache):
            limites.echec(cle, seuil=5, message=MSG_TROP_D_ECHECS)
            # 400 et non 401 : la session est valide. Un 401 ferait rafraichir le jeton au frontend et rejouer la requete.
            raise BadRequestProblem("Mot de passe actuel incorrect.")
        valider_mot_de_passe(nouveau_mdp, nom=user.nom, prenom=user.prenom, telephone=user.telephone, email=user.email or "")
        limites.reussite(cle)
        user.mot_de_passe_hache = make_password(nouveau_mdp)
        user.doit_changer_mdp = False
        user.expiration_provisoire = None
        if user.statut_compte == CompteUtilisateur.Statut.NON_ACTIVE:
            user.statut_compte = CompteUtilisateur.Statut.ACTIF
        user.save(update_fields=["mot_de_passe_hache", "doit_changer_mdp", "expiration_provisoire", "statut_compte"])
        JetonRafraichissement.objects.filter(utilisateur=user).update(est_revoque=True)
        _revoke_in_redis(access_jti, ttl_sec=settings.JWT_ACCESS_TTL_MIN * 60)
        _log_audit(user, "PASSWORD_CHANGED", ip)
        return user

    @staticmethod
    def _compte_pour_reinit(identifiant: str) -> CompteUtilisateur | None:
        ident = identifiant.strip()
        if not ident:
            return None
        qs = CompteUtilisateur.objects.select_related("role")
        user = qs.filter(email__iexact=ident).first() if "@" in ident else qs.filter(telephone=ident).first()
        if not user:
            return None
        staff_provisoire = user.statut_compte == CompteUtilisateur.Statut.NON_ACTIVE and user.doit_changer_mdp
        return user if user.statut_compte == CompteUtilisateur.Statut.ACTIF or staff_provisoire else None

    @staticmethod
    def request_password_reset(*, identifiant: str, ip: str) -> None:
        """Mot de passe oublie : envoie un code a usage unique (15 min, stocke hache) par e-mail, ou par SMS
        si le compte n'a pas d'adresse. Meme reponse que le compte existe ou non (R04, R31)."""
        user = AuthService._compte_pour_reinit(identifiant)
        if not user:
            return
        recent = VerificationOtp.objects.filter(
            utilisateur=user, motif=MOTIF_REINIT, date_creation__gt=timezone.now() - timedelta(seconds=60)
        ).exists()
        if recent:
            return
        code = _issue_otp(user, user.telephone, MOTIF_REINIT, duree_min=DUREE_CODE_REINIT_MIN)
        _notifier_email_ou_sms(
            {
                "id_evenement_source": f"reinit:{user.id_utilisateur}:{int(timezone.now().timestamp())}",
                "code_evenement": "REINITIALISATION_MDP",
                "id_utilisateur_ref": str(user.id_utilisateur),
                "canal": "SMS",
                "contact_destinataire": user.telephone,
                "langue": user.langue_preferee,
                "variables": {"code": code, "nom": user.nom, "minutes": DUREE_CODE_REINIT_MIN},
            },
            email=user.email,
        )
        _log_audit(user, "PASSWORD_RESET_REQUESTED", ip)

    @staticmethod
    def confirm_password_reset(*, identifiant: str, code: str, nouveau_mdp: str, ip: str) -> None:
        cle = f"reinit:{identifiant.strip().lower()}"
        limites.verifier(cle, message=MSG_TROP_DE_CODES)
        user = AuthService._compte_pour_reinit(identifiant)
        with transaction.atomic():
            otp = (
                VerificationOtp.objects.select_for_update()
                .filter(utilisateur=user, motif=MOTIF_REINIT, est_consomme=False)
                .order_by("-date_creation")
                .first()
                if user
                else None
            )
            valide = bool(
                otp
                and otp.date_expiration >= timezone.now()
                and otp.nombre_tentatives < 3
                and hmac.compare_digest(otp.code_hache, _hash_otp(code))
            )
            if otp and not valide:
                otp.nombre_tentatives += 1
                otp.save(update_fields=["nombre_tentatives"])
        if not valide:
            limites.echec(cle, seuil=10, message=MSG_TROP_DE_CODES)
            raise UnprocessableProblem(MSG_CODE_INVALIDE)

        valider_mot_de_passe(nouveau_mdp, nom=user.nom, prenom=user.prenom, telephone=user.telephone, email=user.email or "")
        with transaction.atomic():
            otp = VerificationOtp.objects.select_for_update().get(id_otp=otp.id_otp)
            if otp.est_consomme:
                raise UnprocessableProblem(MSG_CODE_INVALIDE)
            otp.est_consomme = True
            otp.save(update_fields=["est_consomme"])
            user = CompteUtilisateur.objects.select_for_update().get(id_utilisateur=user.id_utilisateur)
            user.mot_de_passe_hache = make_password(nouveau_mdp)
            user.doit_changer_mdp = False
            user.expiration_provisoire = None
            if user.statut_compte == CompteUtilisateur.Statut.NON_ACTIVE:
                user.statut_compte = CompteUtilisateur.Statut.ACTIF
            user.save(update_fields=["mot_de_passe_hache", "doit_changer_mdp", "expiration_provisoire", "statut_compte"])
            JetonRafraichissement.objects.filter(utilisateur=user).update(est_revoque=True)

        _revoke_all_user_tokens_in_redis(user.id_utilisateur)
        limites.reussite(cle, f"login:tel:{user.telephone}")
        _notifier_email_ou_sms(
            {
                "id_evenement_source": f"mdp-modifie:{user.id_utilisateur}:{int(timezone.now().timestamp())}",
                "code_evenement": "MOT_DE_PASSE_MODIFIE",
                "id_utilisateur_ref": str(user.id_utilisateur),
                "canal": "SMS",
                "contact_destinataire": user.telephone,
                "langue": user.langue_preferee,
                "variables": {"nom": user.nom},
            },
            email=user.email,
        )
        _log_audit(user, "PASSWORD_RESET_DONE", ip)

    @staticmethod
    def refresh_session(*, refresh_token: str, ip: str = "") -> dict[str, Any]:
        try:
            claims = jwt.decode(
                refresh_token,
                load_jwt_public_key(),
                algorithms=["RS256"],
                issuer=settings.JWT_ISSUER,
                options={"require": ["exp", "sub", "jti", "token_type"]},
            )
        except jwt.InvalidTokenError as exc:
            raise UnauthorizedProblem("Jeton de rafraîchissement invalide ou expiré.") from exc

        if claims.get("token_type") != "refresh":
            raise UnauthorizedProblem("Type de jeton invalide.")

        jti = str(claims["jti"])
        if is_jti_revoked(jti, fail_closed=True, user_id=str(claims["sub"]), iat=claims.get("iat")):
            raise UnauthorizedProblem("Session révoquée.")

        with transaction.atomic():
            session = (
                JetonRafraichissement.objects.select_for_update()
                .select_related("utilisateur__role")
                .filter(identifiant_jti=jti)
                .first()
            )
            if not session or session.est_revoque or session.date_expiration < timezone.now():
                raise UnauthorizedProblem("Session révoquée ou expirée.")

            user = session.utilisateur
            if user.statut_compte != CompteUtilisateur.Statut.ACTIF and not user.doit_changer_mdp:
                session.est_revoque = True
                session.save(update_fields=["est_revoque"])
                raise ForbiddenProblem(f"Compte {user.statut_compte}.")

            if session.derniere_activite < timezone.now() - timedelta(minutes=settings.INACTIVITY_TIMEOUT_MIN):
                session.est_revoque = True
                session.save(update_fields=["est_revoque"])
                inactive_expired = True
            else:
                inactive_expired = False
                # Rotate refresh token (revoke old JTI and issue fresh access + refresh)
                session.est_revoque = True
                session.save(update_fields=["est_revoque"])

        if inactive_expired:
            _revoke_in_redis(jti, ttl_sec=settings.JWT_REFRESH_TTL_DAYS * 86400)
            _log_audit(user, "SESSION_EXPIRED_INACTIVITY", ip)
            raise UnauthorizedProblem("Session expirée après 30 minutes d'inactivité (UC-03).")

        _revoke_in_redis(jti, ttl_sec=settings.JWT_REFRESH_TTL_DAYS * 86400)
        return AuthService._issue_tokens(user)

    @staticmethod
    def logout(*, access_jti: str, refresh_token: str | None, user_id: str, ip: str) -> None:
        _revoke_in_redis(access_jti, ttl_sec=settings.JWT_ACCESS_TTL_MIN * 60)
        if refresh_token:
            try:
                claims = jwt.decode(
                    refresh_token,
                    load_jwt_public_key(),
                    algorithms=["RS256"],
                    issuer=settings.JWT_ISSUER,
                    options={"verify_exp": False},
                )
                if claims.get("token_type") == "refresh" and str(claims.get("sub")) == str(user_id):
                    r_jti = str(claims.get("jti", ""))
                    JetonRafraichissement.objects.filter(identifiant_jti=r_jti, utilisateur_id=user_id).update(est_revoque=True)
                    _revoke_in_redis(r_jti, ttl_sec=settings.JWT_REFRESH_TTL_DAYS * 86400)
            except jwt.InvalidTokenError:
                pass
        user = CompteUtilisateur.objects.filter(id_utilisateur=user_id).first()
        _log_audit(user, "LOGOUT", ip)

    @staticmethod
    @transaction.atomic
    def update_profile(*, user: CompteUtilisateur, validated_data: dict[str, Any], ip: str) -> tuple[CompteUtilisateur, bool]:
        new_phone = validated_data.pop("telephone", None)
        for field in ("nom", "prenom", "adresse", "langue_preferee"):
            if field in validated_data:
                setattr(user, field, validated_data[field])
        user.save()

        otp_required = False
        if new_phone and new_phone != user.telephone:
            if CompteUtilisateur.objects.filter(telephone=new_phone).exists():
                raise ConflictProblem("Ce numéro de téléphone est déjà attribué à un autre compte.")
            recent = VerificationOtp.objects.filter(
                utilisateur=user,
                motif="CHANGEMENT_NUMERO",
                date_creation__gt=timezone.now() - timedelta(seconds=60),
            ).exists()
            if recent:
                raise TooManyRequestsProblem("Veuillez patienter 60 secondes avant de redemander un OTP.", retry_after=60)
            code = _issue_otp(user, new_phone, "CHANGEMENT_NUMERO")
            _notifier_email_ou_sms(
                {
                    "id_evenement_source": f"otp-chg:{user.id_utilisateur}:{int(timezone.now().timestamp())}",
                    "code_evenement": "OTP_CHANGEMENT_NUMERO",
                    "id_utilisateur_ref": str(user.id_utilisateur),
                    "canal": "SMS",
                    "contact_destinataire": new_phone,
                    "langue": user.langue_preferee,
                    "variables": {"code": code},
                },
                email=user.email,
            )
            otp_required = True

        _log_audit(user, "PROFILE_UPDATED", ip, {"otp_required": otp_required})
        return user, otp_required

    @staticmethod
    def delete_own_account(*, user: CompteUtilisateur, mot_de_passe: str, motif: str, access_jti: str, ip: str, correlation_id: str = "") -> None:
        if user.role.code_role.upper() != "CLIENT":
            raise ForbiddenProblem("Seul un compte CLIENT peut demander son auto-suppression.")

        # Step 1: Verify password and persist lockout outside rollback
        with transaction.atomic():
            locked_user = CompteUtilisateur.objects.select_for_update().get(id_utilisateur=user.id_utilisateur)
            now = timezone.now()
            if locked_user.bloque_jusqua and locked_user.bloque_jusqua > now:
                raise TooManyRequestsProblem("Action bloquée 15 minutes suite à 3 mots de passe erronés.", retry_after=900)
            if locked_user.bloque_jusqua and locked_user.bloque_jusqua <= now:
                locked_user.tentatives_echec_connexion = 0
                locked_user.bloque_jusqua = None

            if not check_password(mot_de_passe, locked_user.mot_de_passe_hache):
                locked_user.tentatives_echec_connexion += 1
                fields = ["tentatives_echec_connexion", "bloque_jusqua"]
                blocked_now = False
                if locked_user.tentatives_echec_connexion >= 3:
                    locked_user.bloque_jusqua = now + timedelta(minutes=15)
                    blocked_now = True
                locked_user.save(update_fields=fields)
                bad_pwd = True
            else:
                bad_pwd = False

        if bad_pwd:
            if blocked_now:
                raise TooManyRequestsProblem("3 mots de passe incorrects : blocage de 15 minutes.", retry_after=900)
            raise BadRequestProblem("Mot de passe de confirmation incorrect.")

        # Step 2: Check active orders server-side via Boutique internal endpoint (UC-05 5a)
        code_http, resp_btq = call_internal_service(
            f"{settings.BOUTIQUE_INTERNAL_URL}/clients/{user.id_utilisateur}/active-orders",
            method="GET",
            correlation_id=correlation_id,
        )
        if code_http == 200 and resp_btq.get("hasActiveOrders"):
            raise ConflictProblem("Impossible de supprimer le compte tant qu'une commande est en cours.")

        # Step 3: Anonymize & suspend/delete cleanly
        with transaction.atomic():
            locked_user = CompteUtilisateur.objects.select_for_update().get(id_utilisateur=user.id_utilisateur)
            locked_user.statut_compte = CompteUtilisateur.Statut.SUPPRIME
            locked_user.nom = "Compte supprimé"
            locked_user.prenom = ""
            locked_user.adresse = ""
            locked_user.email = None
            locked_user.telephone = f"DEL-{str(locked_user.id_utilisateur)[:15]}"
            locked_user.mot_de_passe_hache = make_password(None)
            locked_user.save()
            VerificationOtp.objects.filter(utilisateur=locked_user).update(
                telephone_cible=f"DEL-{str(locked_user.id_utilisateur)[:15]}",
                est_consomme=True,
            )
            JetonRafraichissement.objects.filter(utilisateur=locked_user).update(est_revoque=True)

        _revoke_in_redis(access_jti, ttl_sec=settings.JWT_ACCESS_TTL_MIN * 60)
        _revoke_all_user_tokens_in_redis(user.id_utilisateur)
        _log_audit(user, "ACCOUNT_DELETED", ip, {"motif": motif})

    @staticmethod
    def create_staff(
        *,
        role_code: str,
        nom: str,
        prenom: str,
        telephone: str,
        email: str | None,
        adresse: str = "",
        infos_metier: dict[str, Any] | None = None,
        ip: str,
        correlation_id: str = "",
    ) -> tuple[CompteUtilisateur, str]:
        ensure_default_roles()
        role_code_upper = role_code.upper()
        if role_code_upper not in {"LIVREUR", "FOURNISSEUR"}:
            raise UnprocessableProblem("Rôle staff invalide (LIVREUR ou FOURNISSEUR attendu).")
        if CompteUtilisateur.objects.filter(telephone=telephone).exists():
            raise ConflictProblem("Numéro de téléphone déjà utilisé.")
        if email and CompteUtilisateur.objects.filter(email=email).exists():
            raise ConflictProblem("Adresse e-mail déjà utilisée.")

        role = RoleActeur.objects.get(code_role=role_code_upper)
        temp_password = secrets.token_urlsafe(10)
        try:
            with transaction.atomic():
                user = CompteUtilisateur.objects.create(
                    role=role,
                    nom=nom,
                    prenom=prenom,
                    telephone=telephone,
                    email=email or None,
                    adresse=adresse,
                    mot_de_passe_hache=make_password(temp_password),
                    statut_compte=CompteUtilisateur.Statut.NON_ACTIVE,
                    doit_changer_mdp=True,
                    expiration_provisoire=timezone.now() + timedelta(hours=72),
                )
        except IntegrityError as exc:
            raise ConflictProblem("Numéro ou e-mail déjà utilisé.") from exc

        infos = infos_metier or {}
        if role_code_upper == "FOURNISSEUR":
            call_internal_service(
                f"{settings.BOUTIQUE_INTERNAL_URL}/fournisseurs",
                method="POST",
                payload={
                    "idUtilisateur": str(user.id_utilisateur),
                    "nomEtablissement": infos.get("nomEtablissement") or f"{nom} {prenom}".strip(),
                    "telephone": telephone,
                    "adresse": infos.get("adresse") or adresse or "Yaoundé",
                    "nomResponsable": infos.get("nomResponsable") or f"{nom} {prenom}".strip(),
                },
                correlation_id=correlation_id,
            )
        elif role_code_upper == "LIVREUR":
            call_internal_service(
                f"{settings.LIVRAISON_INTERNAL_URL}/livreurs",
                method="POST",
                payload={
                    "idUtilisateur": str(user.id_utilisateur),
                    "idZone": infos.get("idZone"),
                    "nom": nom,
                    "prenom": prenom,
                    "telephone": telephone,
                    "vehicule": infos.get("vehicule", "Mototaxi"),
                    "plaque": infos.get("plaque", ""),
                },
                correlation_id=correlation_id,
            )

        _notifier_email_ou_sms(
            {
                "id_evenement_source": f"staff:{user.id_utilisateur}",
                "code_evenement": "IDENTIFIANTS_STAFF",
                "id_utilisateur_ref": str(user.id_utilisateur),
                "canal": "SMS",
                "contact_destinataire": telephone,
                "langue": "fr",
                "variables": {
                    "nom": nom,
                    "role": role_code_upper,
                    "telephone": telephone,
                    "password": temp_password,
                },
            },
            email=email or None,
        )
        _log_audit(user, "STAFF_CREATED", ip, {"role": role_code_upper})
        return user, temp_password

    @staticmethod
    @transaction.atomic
    def update_staff(*, id_utilisateur: str, data: dict[str, Any], ip: str) -> CompteUtilisateur:
        user = (
            CompteUtilisateur.objects.select_for_update()
            .select_related("role")
            .filter(id_utilisateur=id_utilisateur, role__code_role__in=["LIVREUR", "FOURNISSEUR"])
            .first()
        )
        if not user:
            raise NotFoundProblem("Compte staff introuvable.")
        new_phone = data.get("telephone")
        if new_phone and new_phone != user.telephone and CompteUtilisateur.objects.filter(telephone=new_phone).exists():
            raise ConflictProblem("Numéro de téléphone déjà utilisé.")
        new_email = data.get("email")
        if new_email and new_email != user.email and CompteUtilisateur.objects.filter(email=new_email).exists():
            raise ConflictProblem("Adresse e-mail déjà utilisée.")
        for field in ("nom", "prenom", "telephone", "email", "adresse"):
            if field in data:
                setattr(user, field, data[field] if field != "email" else (data[field] or None))
        user.save()
        _log_audit(user, "STAFF_UPDATED", ip)
        return user

    @staticmethod
    @transaction.atomic
    def change_account_status(*, id_utilisateur: str, action: str, ip: str) -> CompteUtilisateur:
        user = (
            CompteUtilisateur.objects.select_for_update()
            .select_related("role")
            .filter(id_utilisateur=id_utilisateur)
            .first()
        )
        if not user:
            raise NotFoundProblem("Compte utilisateur introuvable.")
        if user.statut_compte == CompteUtilisateur.Statut.SUPPRIME:
            raise ConflictProblem("Impossible de modifier un compte supprimé et anonymisé (RGPD).")

        act = action.upper()
        if act == "SUSPENDRE":
            user.statut_compte = CompteUtilisateur.Statut.SUSPENDU
            JetonRafraichissement.objects.filter(utilisateur=user).update(est_revoque=True)
            _revoke_all_user_tokens_in_redis(user.id_utilisateur)
        elif act == "REACTIVER":
            user.statut_compte = CompteUtilisateur.Statut.ACTIF
        else:
            raise UnprocessableProblem("Action invalide (SUSPENDRE ou REACTIVER).")
        user.save(update_fields=["statut_compte"])
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"statut:{user.id_utilisateur}:{int(timezone.now().timestamp())}",
                "code_evenement": "STATUT_COMPTE",
                "id_utilisateur_ref": str(user.id_utilisateur),
                "canal": "IN_APP",
                "contact_destinataire": user.telephone,
                "langue": user.langue_preferee,
                "variables": {"statut": user.statut_compte},
            },
        )
        _log_audit(user, f"ACCOUNT_{act}", ip)
        return user
