"""Vues REST du service d'authentification : inscription, connexion, profil, personnel et clés d'application."""
from __future__ import annotations

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from okok_common.media import delete_image, store_image
from okok_common.exceptions import ForbiddenProblem, NotFoundProblem
from okok_common.openapi import safe_extend_schema
from okok_common.pagination import paginate_queryset_response
from okok_common.permissions import IsInternalService, require_roles
from rest_framework import serializers as drf_serializers
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .app_key_service import AppKeyService
from .models import ApplicationClient, CompteUtilisateur
from .serializers import (
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    AppKeyCreatedOutSerializer,
    AppKeyCreateSerializer,
    AppKeyOutSerializer,
    ChangePasswordSerializer,
    DeleteAccountSerializer,
    LoginSerializer,
    LogoutSerializer,
    ExportDonneesSerializer,
    ProfileOutSerializer,
    ProfilePatchSerializer,
    RefreshSerializer,
    RegisterSerializer,
    ResendOtpSerializer,
    StaffCreateSerializer,
    StaffUpdateSerializer,
    StatutChangeSerializer,
    VerifyOtpSerializer,
)
from .services import AuthService, _log_audit

try:
    from drf_spectacular.types import OpenApiTypes
    from drf_spectacular.utils import OpenApiParameter
except ImportError:  # drf-spectacular absent : le schema n'est pas genere
    OpenApiTypes = OpenApiParameter = None


def _query(name: str, description: str, enum: list[str] | None = None):
    if OpenApiParameter is None:
        return None
    return OpenApiParameter(name, OpenApiTypes.STR, OpenApiParameter.QUERY, required=False, description=description, enum=enum)


def _params(*items):
    return [i for i in items if i is not None]


_PAGE = lambda: _params(  # noqa: E731
    OpenApiParameter("cursor", OpenApiTypes.STR, OpenApiParameter.QUERY, required=False, description="Curseur de pagination renvoyé par la réponse précédente.") if OpenApiParameter else None,
    OpenApiParameter("limit", OpenApiTypes.INT, OpenApiParameter.QUERY, required=False, description="Nombre d'éléments par page (20 par défaut).") if OpenApiParameter else None,
)

T_PUB = "1. Authentification et compte"
T_ME = "2. Mon profil"
T_ADM = "3. Administration des comptes"
T_KEY = "4. Clés d'application"


def _client_ip(request) -> str:
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")


MSG_INSCRIPTION = (
    "Si ce numéro et cette adresse peuvent être utilisés, un code d'activation vient d'être envoyé. "
    "Si vous avez déjà un compte, connectez-vous."
)
MSG_RENVOI_OTP = "Si un code est attendu pour ce numéro, un nouveau code vient d'être envoyé."


class RegisterOutSerializer(drf_serializers.Serializer):
    telephone = drf_serializers.CharField()
    statut_compte = drf_serializers.CharField()
    message = drf_serializers.CharField()


class RegisterView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary='Créer un compte client',
        description="Inscrit un nouveau client avec son téléphone et un mot de passe, puis envoie un code OTP (par e-mail si une adresse est donnée, sinon par SMS). Le compte reste inactif tant que le code n'est pas confirmé. La réponse est la même si le numéro ou l'e-mail est déjà utilisé : rien n'est alors créé et le titulaire est prévenu (on ne révèle pas qu'un compte existe). Mot de passe : 8 caractères au moins, ni courant, ni uniquement numérique, sans reprendre nom, numéro ou e-mail. Erreur : 422 si les données sont invalides.",
        request=RegisterSerializer,
        responses={201: RegisterOutSerializer},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = RegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        AuthService.register_client(
            nom=d["nom"],
            prenom=d.get("prenom", ""),
            telephone=d["telephone"],
            email=d.get("email"),
            adresse=d.get("adresse", ""),
            mot_de_passe=d["motDePasse"],
            langue=d.get("languePreferee", "fr"),
            ip=_client_ip(request),
        )
        return Response(
            {"telephone": d["telephone"], "statut_compte": "NON_ACTIVE", "message": MSG_INSCRIPTION},
            status=status.HTTP_201_CREATED,
        )


class ResendOtpView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary='Renvoyer le code OTP',
        description="Envoie un nouveau code de vérification (par e-mail si le compte en a une, sinon par SMS). Au plus un code par minute. La réponse est toujours la même, qu'un code soit attendu ou non pour ce numéro.",
        request=ResendOtpSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = ResendOtpSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        AuthService.resend_otp(telephone=ser.validated_data["telephone"], ip=_client_ip(request))
        return Response({"ok": True, "message": MSG_RENVOI_OTP}, status=status.HTTP_200_OK)


class VerifyOtpView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary='Valider le numéro de téléphone avec le code OTP',
        description="Vérifie le code reçu et active le compte client. Après trois codes erronés, il faut demander un nouveau code ; après dix, le numéro est bloqué un moment (durée qui double à chaque blocage). Erreurs : 422 code incorrect ou expiré (même message que le numéro existe ou non), 429 trop de codes incorrects.",
        request=VerifyOtpSerializer,
        responses={200: ProfileOutSerializer},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = VerifyOtpSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        user = AuthService.verify_otp(telephone=d["telephone"], code_otp=d["codeOtp"], ip=_client_ip(request))
        return Response(ProfileOutSerializer(user).data, status=status.HTTP_200_OK)


class LoginView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary='Se connecter',
        description="Authentifie un utilisateur avec son téléphone et son mot de passe et retourne un jeton d'accès (JWT) et un jeton de rafraîchissement. Pour un ADMIN (second facteur obligatoire, R29), la réponse ne contient pas encore les jetons mais {totpRequis: true, totpAConfigurer, jetonTotp} (plus secretTotp et otpauthUri à la première connexion) : envoyer ensuite le code de l'application d'authentification à POST /api/v1/auth/login/totp. Le jeton d'accès doit ensuite être saisi dans Authorize (BearerAuth). Une clé X-App-Key valide est exigée. Numéro inconnu et mot de passe faux donnent la même réponse. Après 5 échecs sur un numéro, ou 20 depuis une même adresse IP, blocage temporaire dont la durée double à chaque nouveau blocage (15 min, 30 min, 1 h, plafond 24 h). Erreurs : 401 identifiants invalides, 403 compte non actif ou clé d'application manquante, 429 trop d'échecs.",
        request=LoginSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        data = AuthService.login(telephone=d["telephone"], mot_de_passe=d["motDePasse"], ip=_client_ip(request))
        return Response(data, status=status.HTTP_200_OK)


class LoginTotpSerializer(drf_serializers.Serializer):
    jetonTotp = drf_serializers.CharField(max_length=512, help_text="Reçu de POST /auth/login, valable 5 minutes.")
    code = drf_serializers.CharField(max_length=8, help_text="Code à 6 chiffres de l'application d'authentification.")


class LoginTotpView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary="Se connecter : code du second facteur (administrateur)",
        description=(
            "Deuxième étape de connexion d'un ADMIN : vérifie le code TOTP (Google Authenticator, Aegis, FreeOTP...) et retourne les jetons. "
            "À la première connexion, ce code active le second facteur configuré avec secretTotp. Un code ne sert qu'une fois. "
            "Erreurs : 401 code incorrect ou étape expirée (5 min), 429 après 5 codes faux."
        ),
        request=LoginTotpSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = LoginTotpSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        data = AuthService.login_totp(jeton_totp=d["jetonTotp"], code=d["code"], ip=_client_ip(request))
        return Response(data, status=status.HTTP_200_OK)


class TotpResetView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary="Réinitialiser le second facteur d'un administrateur",
        description=(
            "Pour un administrateur qui a perdu son téléphone : retire son second facteur et ferme ses sessions ; "
            "il le reconfigurera à sa prochaine connexion. Réservé à un autre ADMIN (pas à soi-même). Erreurs : 403, 404."
        ),
        request=None,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_ADM],
    )
    def post(self, request, id_utilisateur: str):
        acteur = CompteUtilisateur.objects.filter(id_utilisateur=request.user.id).first()
        user = AuthService.reset_totp(id_utilisateur=str(id_utilisateur), acteur=acteur, ip=_client_ip(request))
        return Response({"ok": True, "id_utilisateur": str(user.id_utilisateur), "totp_actif": False}, status=status.HTTP_200_OK)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @safe_extend_schema(
        summary='Changer son mot de passe',
        description="Remplace le mot de passe de l'utilisateur connecté après vérification de l'ancien. Les sessions existantes sont invalidées et, pour un membre du personnel provisoire, le compte est activé. Erreurs : 400 ancien mot de passe incorrect, 422 nouveau mot de passe invalide ou identique à l'ancien, 401 non connecté.",
        request=ChangePasswordSerializer,
        responses={200: ProfileOutSerializer},
        tags=[T_PUB],
    )
    def post(self, request):
        user = CompteUtilisateur.objects.select_related("role").filter(id_utilisateur=request.user.id).first()
        if not user:
            raise NotFoundProblem("Compte introuvable.")
        ser = ChangePasswordSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        updated = AuthService.change_password(
            user=user,
            ancien_mdp=d["ancienMotDePasse"],
            nouveau_mdp=d["nouveauMotDePasse"],
            access_jti=request.user.jti,
            ip=_client_ip(request),
        )
        return Response(ProfileOutSerializer(updated).data, status=status.HTTP_200_OK)


MSG_REINIT_DEMANDE = (
    "Si un compte correspond, un code de réinitialisation vient d'être envoyé par e-mail "
    "(par SMS si le compte n'a pas d'adresse). Il est valable 15 minutes."
)


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary="Mot de passe oublié : demander un code",
        description=(
            "Envoie un code à 6 chiffres, à usage unique et valable 15 minutes, par e-mail (par SMS si le compte n'a pas d'adresse). "
            "Identifiant : téléphone ou e-mail du compte. Au plus un code par minute. "
            "La réponse est toujours la même, que le compte existe ou non."
        ),
        request=PasswordResetRequestSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = PasswordResetRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        AuthService.request_password_reset(identifiant=ser.validated_data["identifiant"], ip=_client_ip(request))
        return Response({"ok": True, "message": MSG_REINIT_DEMANDE}, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary="Mot de passe oublié : choisir un nouveau mot de passe",
        description=(
            "Vérifie le code reçu et remplace le mot de passe. Toutes les sessions ouvertes sont fermées et le titulaire est prévenu. "
            "Trois essais par code ; après dix codes faux, blocage temporaire. "
            "Erreurs : 422 code incorrect ou expiré, ou mot de passe trop simple ; 429 trop de codes incorrects."
        ),
        request=PasswordResetConfirmSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = PasswordResetConfirmSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        AuthService.confirm_password_reset(
            identifiant=d["identifiant"], code=d["code"], nouveau_mdp=d["nouveauMotDePasse"], ip=_client_ip(request)
        )
        return Response({"ok": True, "message": "Mot de passe modifié. Vous pouvez vous connecter."}, status=status.HTTP_200_OK)


class RefreshView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        summary="Renouveler le jeton d'accès",
        description="Échange un jeton de rafraîchissement valide contre un nouveau jeton d'accès. Erreurs : 401 jeton expiré, révoqué ou session inactive depuis plus de 30 minutes.",
        request=RefreshSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = RefreshSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = AuthService.refresh_session(
            refresh_token=ser.validated_data["refreshToken"],
            ip=_client_ip(request),
        )
        return Response(data, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @safe_extend_schema(
        summary='Se déconnecter',
        description="Révoque le jeton d'accès courant et, si fourni, le jeton de rafraîchissement. Erreur : 401 si non connecté.",
        request=LogoutSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_PUB],
    )
    def post(self, request):
        ser = LogoutSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        AuthService.logout(
            access_jti=request.user.jti,
            refresh_token=ser.validated_data.get("refreshToken"),
            user_id=request.user.id,
            ip=_client_ip(request),
        )
        return Response({"ok": True}, status=status.HTTP_200_OK)


class UsersMeView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_user(self, user_id: str) -> CompteUtilisateur:
        user = CompteUtilisateur.objects.select_related("role").filter(id_utilisateur=user_id).first()
        if not user:
            raise NotFoundProblem("Compte introuvable.")
        if user.statut_compte != CompteUtilisateur.Statut.ACTIF:
            raise ForbiddenProblem(f"Compte {user.statut_compte}. Accès refusé.")
        return user

    @safe_extend_schema(
        summary='Consulter mon profil',
        description="Retourne les informations du compte de l'utilisateur connecté. Erreurs : 401 non connecté, 403 compte suspendu ou supprimé, 404 compte introuvable.",
        responses={200: ProfileOutSerializer},
        tags=[T_ME],
    )
    def get(self, request):
        user = self._get_user(request.user.id)
        return Response(ProfileOutSerializer(user).data, status=status.HTTP_200_OK)

    @safe_extend_schema(
        summary='Modifier mon profil',
        description="Met à jour nom, prénom, adresse, langue ou téléphone. Le changement de téléphone déclenche l'envoi d'un code OTP au nouveau numéro et la réponse est alors 202. Erreurs : 401, 403, 409 téléphone déjà utilisé.",
        request=ProfilePatchSerializer,
        responses={200: ProfileOutSerializer, 202: OpenApiTypes.OBJECT},
        tags=[T_ME],
    )
    def patch(self, request):
        user = self._get_user(request.user.id)
        ser = ProfilePatchSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        updated, otp_req = AuthService.update_profile(user=user, validated_data=dict(ser.validated_data), ip=_client_ip(request))
        if otp_req:
            return Response(
                {"statut": "EN_ATTENTE_OTP", "message": "Code OTP envoyé au nouveau numéro."},
                status=status.HTTP_202_ACCEPTED,
            )
        return Response(ProfileOutSerializer(updated).data, status=status.HTTP_200_OK)

    @safe_extend_schema(
        summary='Supprimer mon compte',
        description="Supprime le compte du client connecté après confirmation par mot de passe, à condition qu'il n'ait aucune commande en cours. Réservé au rôle CLIENT. "
        "Corps JSON obligatoire : {\"motDePasse\": \"...\", \"motif\": \"...\" (facultatif)}. "
        "Erreurs : 400 mot de passe incorrect, 403 rôle non autorisé, 409 commande en cours, 422 motDePasse absent, 429 après 3 mots de passe incorrects (blocage 15 min).",
        request=DeleteAccountSerializer,
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_ME],
    )
    def delete(self, request):
        if request.user.role.upper() != "CLIENT":
            raise ForbiddenProblem("Seul un compte CLIENT peut demander sa suppression.")
        user = self._get_user(request.user.id)
        ser = DeleteAccountSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        AuthService.delete_own_account(
            user=user,
            mot_de_passe=ser.validated_data["motDePasse"],
            motif=ser.validated_data.get("motif", ""),
            access_jti=request.user.jti,
            ip=_client_ip(request),
            correlation_id=getattr(request, "correlation_id", ""),
        )
        return Response({"ok": True}, status=status.HTTP_200_OK)


class UsersMeExportView(APIView):
    """Droit d'acces (R47) : copie des donnees personnelles gardees par ce service, en JSON."""

    permission_classes = [IsAuthenticated]

    @safe_extend_schema(
        summary="Exporter mes données",
        description="Retourne, au format JSON, les données personnelles du compte connecté gardées par le service d'authentification : "
        "profil, date et version du consentement, et les 500 dernières actions du journal d'activité (type, adresse IP, date). "
        "Les commandes, paiements et avis se consultent dans leurs pages respectives. Erreurs : 401 non connecté, 403 compte suspendu ou supprimé.",
        responses={200: ExportDonneesSerializer},
        tags=[T_ME],
    )
    def get(self, request):
        user = UsersMeView()._get_user(request.user.id)
        journal = JournalActivite.objects.filter(utilisateur=user).order_by("-horodatage")[:500]
        data = ExportDonneesSerializer(
            {
                "profil": user,
                "journal": list(journal),
                "date_export": timezone.now(),
                "autres_donnees": "Commandes, paiements et avis : voir « Mes commandes » et « Mes avis ».",
            }
        ).data
        _log_audit(user, "EXPORT_DONNEES", _client_ip(request))
        return Response(data, status=status.HTTP_200_OK)


class UsersMePhotoView(APIView):
    """Photo de profil de l'utilisateur connecte (tous roles)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]

    @safe_extend_schema(
        summary="Changer ma photo de profil",
        description=(
            "Enregistre une image (JPEG, PNG ou WebP, 4 Mo au plus ; le type est vérifié sur le contenu du fichier) "
            "et la définit comme photo de profil. L'ancienne photo est supprimée. La réponse est le profil à jour, "
            "dont photo_url (ex. /media/profils/<nom>.jpg), servie sans clé d'application. Erreurs : 401, 403, 422 fichier refusé."
        ),
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {"file": {"type": "string", "format": "binary", "description": "Image JPEG, PNG ou WebP."}},
                "required": ["file"],
            }
        },
        responses={200: ProfileOutSerializer},
        tags=[T_ME],
    )
    def post(self, request):
        user = UsersMeView()._get_user(request.user.id)
        url = store_image(request.FILES.get("file") or request.FILES.get("photo"), url_prefix=settings.MEDIA_URL_PREFIX)
        ancienne = user.photo_url
        user.photo_url = url
        user.save(update_fields=["photo_url"])
        delete_image(ancienne, url_prefix=settings.MEDIA_URL_PREFIX)
        return Response(ProfileOutSerializer(user).data, status=status.HTTP_200_OK)

    @safe_extend_schema(
        summary="Supprimer ma photo de profil",
        description="Retire la photo de profil et supprime le fichier. Erreurs : 401, 403.",
        responses={200: ProfileOutSerializer},
        tags=[T_ME],
    )
    def delete(self, request):
        user = UsersMeView()._get_user(request.user.id)
        delete_image(user.photo_url, url_prefix=settings.MEDIA_URL_PREFIX)
        user.photo_url = ""
        user.save(update_fields=["photo_url"])
        return Response(ProfileOutSerializer(user).data, status=status.HTTP_200_OK)


class UsersStaffView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary='Lister le personnel',
        description='Retourne les comptes du personnel (gérant, livreur, etc.), filtrables par rôle. Réservé aux administrateurs. Erreurs : 401, 403.',
        responses={200: ProfileOutSerializer(many=True)},
        tags=[T_ADM],
        parameters=_params(_query('role','Filtrer par code de rôle (ex. GERANT, LIVREUR).')),
    )
    def get(self, request):
        qs = CompteUtilisateur.objects.select_related("role").filter(role__code_role__in=["LIVREUR", "FOURNISSEUR"])
        role = request.query_params.get("role")
        if role:
            qs = qs.filter(role__code_role=role.upper())
        return paginate_queryset_response(qs, request, ProfileOutSerializer)

    @safe_extend_schema(
        summary='Créer un compte de personnel',
        description='Crée un compte pour un membre du personnel avec un mot de passe provisoire envoyé par SMS (valable 72 heures). Réservé aux administrateurs. Erreurs : 403, 409 téléphone déjà utilisé, 422 rôle ou données invalides.',
        request=StaffCreateSerializer,
        responses={201: ProfileOutSerializer},
        tags=[T_ADM],
    )
    def post(self, request):
        ser = StaffCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        user, _ = AuthService.create_staff(
            role_code=d["role"],
            nom=d["nom"],
            prenom=d.get("prenom", ""),
            telephone=d["telephone"],
            email=d.get("email"),
            adresse=d.get("adresse", ""),
            infos_metier=d.get("infosMetier", {}),
            ip=_client_ip(request),
            correlation_id=getattr(request, "correlation_id", ""),
        )
        payload = ProfileOutSerializer(user).data
        payload["smsEnvoye"] = True
        payload["expirationProvisoireHeures"] = 72
        return Response(payload, status=status.HTTP_201_CREATED)


class StaffDetailView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary='Modifier un compte de personnel',
        description="Met à jour les informations d'un membre du personnel (nom, prénom, téléphone, email, adresse). Réservé aux administrateurs. Erreurs : 403, 404 compte introuvable, 409 téléphone déjà utilisé.",
        request=StaffUpdateSerializer,
        responses={200: ProfileOutSerializer},
        tags=[T_ADM],
    )
    def patch(self, request, id_utilisateur: str):
        ser = StaffUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        updated = AuthService.update_staff(
            id_utilisateur=str(id_utilisateur),
            data=dict(ser.validated_data),
            ip=_client_ip(request),
        )
        return Response(ProfileOutSerializer(updated).data, status=status.HTTP_200_OK)


class UserStatutView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary='Suspendre ou réactiver un compte',
        description="Change le statut d'un compte : SUSPENDRE bloque la connexion, REACTIVER la rétablit. Réservé aux administrateurs. Erreurs : 403, 404, 409 transition non autorisée.",
        request=StatutChangeSerializer,
        responses={200: ProfileOutSerializer},
        tags=[T_ADM],
    )
    def post(self, request, id_utilisateur: str):
        ser = StatutChangeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        updated = AuthService.change_account_status(
            id_utilisateur=str(id_utilisateur),
            action=ser.validated_data["action"],
            ip=_client_ip(request),
        )
        return Response(ProfileOutSerializer(updated).data, status=status.HTTP_200_OK)


class UsersListView(APIView):
    """Liste paginée et recherche des comptes (clients, personnel) pour un administrateur."""

    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary='Rechercher et lister les comptes',
        description='Liste paginée de tous les comptes (clients et personnel), filtrable par rôle, statut ou texte libre (nom, téléphone). Réservé aux administrateurs. Erreurs : 401, 403.',
        responses={200: ProfileOutSerializer(many=True)},
        tags=[T_ADM],
        parameters=_params(_query('role','Filtrer par code de rôle (ex. CLIENT, ADMIN).'), _query('statut','Filtrer par statut de compte (ex. ACTIF, SUSPENDU).'), _query('q','Recherche libre sur le nom, le prénom ou le téléphone.'), *_PAGE()),
    )
    def get(self, request):
        qs = CompteUtilisateur.objects.select_related("role").all()
        if role := request.query_params.get("role"):
            qs = qs.filter(role__code_role=role.strip().upper())
        if statut := request.query_params.get("statut"):
            qs = qs.filter(statut_compte=statut.strip().upper())
        if q := request.query_params.get("q", "").strip():
            qs = qs.filter(Q(nom__icontains=q) | Q(prenom__icontains=q) | Q(telephone__icontains=q))
        return paginate_queryset_response(qs, request, ProfileOutSerializer)


class UserDetailView(APIView):
    """Fiche détaillée d'un compte (sans mot de passe) pour un administrateur."""

    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary="Consulter la fiche d'un compte",
        description="Retourne le détail d'un compte, sans mot de passe. Réservé aux administrateurs. Erreurs : 403, 404 compte introuvable.",
        responses={200: ProfileOutSerializer},
        tags=[T_ADM],
    )
    def get(self, _request, id_utilisateur: str):
        user = CompteUtilisateur.objects.select_related("role").filter(id_utilisateur=id_utilisateur).first()
        if not user:
            raise NotFoundProblem("Compte utilisateur introuvable.")
        return Response(ProfileOutSerializer(user).data, status=status.HTTP_200_OK)


class InternalUserDetailView(APIView):
    """Route interne : Boutique y lit nom/téléphone/adresse d'un client, Notification son e-mail."""

    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        summary='Récupérer un client (appel interne)',
        description="Usage interne entre services : retourne nom, téléphone, e-mail et adresse d'un compte (préremplissage d'une commande, choix du canal e-mail ou SMS par Notification).",
        responses={200: OpenApiTypes.OBJECT},
        tags=[T_ADM],
    )
    def get(self, _request, id_utilisateur: str):
        user = CompteUtilisateur.objects.select_related("role").filter(id_utilisateur=id_utilisateur).first()
        if not user:
            raise NotFoundProblem("Compte utilisateur introuvable.")
        return Response(
            {
                "id_utilisateur": str(user.id_utilisateur),
                "role": user.role.code_role,
                "nom": user.nom,
                "prenom": user.prenom,
                "telephone": user.telephone,
                "email": user.email or "",
                "adresse": user.adresse,
                "statut_compte": user.statut_compte,
            },
            status=status.HTTP_200_OK,
        )


class InternalVerifyAppKeyView(APIView):
    """Vérification interne par Nginx auth_request de l'en-tête X-App-Key."""

    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        summary="Vérifier une clé d'application (appel interne)",
        description="Usage interne par la passerelle Nginx : valide l'en-tête X-App-Key. Répond 204 si la clé est valide, 401 sinon.",
        responses={204: None},
        tags=[T_KEY],
    )
    def get(self, request):
        raw_key = request.headers.get("X-App-Key", "")
        AppKeyService.verify(raw_key)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AppKeysListCreateView(APIView):
    """Administration des clés d'application X-App-Key (ADMIN uniquement)."""

    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary="Lister les clés d'application",
        responses={200: AppKeyOutSerializer(many=True)},
        tags=["Admin - Clés d'application"],
    )
    def get(self, request):
        qs = ApplicationClient.objects.all()
        if nom := request.query_params.get("nom", "").strip():
            qs = qs.filter(nom__icontains=nom)
        return paginate_queryset_response(qs, request, AppKeyOutSerializer)

    @safe_extend_schema(
        summary="Générer une nouvelle clé d'application X-App-Key",
        description="Retourne la clé en clair une seule et unique fois lors de sa création.",
        request=AppKeyCreateSerializer,
        responses={201: AppKeyCreatedOutSerializer},
        tags=["Admin - Clés d'application"],
    )
    def post(self, request):
        ser = AppKeyCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        admin_user = CompteUtilisateur.objects.filter(id_utilisateur=request.user.id).first()
        app, plaintext = AppKeyService.create(
            nom=d["nom"],
            description=d.get("description", ""),
            admin_user=admin_user,
            ip=_client_ip(request),
        )
        payload = AppKeyOutSerializer(app).data
        payload["cle"] = plaintext
        return Response(payload, status=status.HTTP_201_CREATED)


class AppKeyRotateView(APIView):
    """Rotation d'une clé d'application X-App-Key (ADMIN uniquement)."""

    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary="Régénérer (rotation) une clé d'application X-App-Key",
        description="Invalide immédiatement l'ancienne clé en cache Redis et retourne la nouvelle clé une fois.",
        request=None,
        responses={200: AppKeyCreatedOutSerializer},
        tags=["Admin - Clés d'application"],
    )
    def post(self, request, id_application: str):
        admin_user = CompteUtilisateur.objects.filter(id_utilisateur=request.user.id).first()
        app, plaintext = AppKeyService.rotate(
            id_application=str(id_application),
            admin_user=admin_user,
            ip=_client_ip(request),
        )
        payload = AppKeyOutSerializer(app).data
        payload["cle"] = plaintext
        return Response(payload, status=status.HTTP_200_OK)


class AppKeyDestroyView(APIView):
    """Révocation immédiate d'une clé d'application X-App-Key (ADMIN uniquement)."""

    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        summary="Révoquer une clé d'application X-App-Key",
        responses={204: None},
        tags=["Admin - Clés d'application"],
    )
    def delete(self, request, id_application: str):
        admin_user = CompteUtilisateur.objects.filter(id_utilisateur=request.user.id).first()
        AppKeyService.revoke(
            id_application=str(id_application),
            admin_user=admin_user,
            ip=_client_ip(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Administration : journal d'activite (connexions, echecs, changements de compte).

from .models import JournalActivite  # noqa: E402


class JournalActiviteSerializer(drf_serializers.ModelSerializer):
    id_utilisateur = drf_serializers.UUIDField(source="utilisateur_id", read_only=True, allow_null=True)
    telephone = drf_serializers.SerializerMethodField()

    class Meta:
        model = JournalActivite
        fields = ["id_journal", "id_utilisateur", "telephone", "type_action", "adresse_ip", "details_json", "horodatage"]

    def get_telephone(self, obj) -> str:
        return obj.utilisateur.telephone if obj.utilisateur_id else ""


class JournalActiviteAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=[T_ADM],
        summary="Consulter le journal d'activité",
        description=(
            "Journal paginé des actions sur les comptes, du plus récent au plus ancien : LOGIN_SUCCESS, LOGIN_FAILED, "
            "LOGIN_FAILED_UNKNOWN, OTP_VERIFIED, PASSWORD_CHANGED, STAFF_CREATED, ACCOUNT_SUSPENDU, ACCOUNT_DELETED, etc. "
            "Filtres : idUtilisateur, typeAction, depuis (date ISO 8601). Ne contient jamais de mot de passe ni de code OTP. "
            "Réservé aux administrateurs."
        ),
        parameters=_params(
            _query("idUtilisateur", "Identifiant (UUID) du compte."),
            _query("typeAction", "Type d'action, ex. LOGIN_FAILED."),
            _query("depuis", "Date ISO 8601 de début, ex. 2026-12-01."),
            *_PAGE(),
        ),
        responses={200: JournalActiviteSerializer(many=True)},
    )
    def get(self, request):
        from django.utils.dateparse import parse_date, parse_datetime
        from okok_common.exceptions import UnprocessableProblem, require_uuid

        qs = JournalActivite.objects.select_related("utilisateur").order_by("-horodatage")
        if uid := request.query_params.get("idUtilisateur"):
            qs = qs.filter(utilisateur_id=require_uuid(uid, "idUtilisateur"))
        if action := request.query_params.get("typeAction"):
            qs = qs.filter(type_action=action.strip().upper())
        if depuis := request.query_params.get("depuis"):
            dt = parse_datetime(depuis) or parse_date(depuis)
            if dt is None:
                raise UnprocessableProblem("depuis invalide (date ISO 8601 attendue).")
            qs = qs.filter(horodatage__date__gte=dt) if not hasattr(dt, "hour") else qs.filter(horodatage__gte=dt)
        return paginate_queryset_response(qs, request, JournalActiviteSerializer)

