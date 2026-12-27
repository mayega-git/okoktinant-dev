"""Vues REST et /internal/* du microservice Paiement."""
from __future__ import annotations

from django.conf import settings
from okok_common.events import call_internal_service
from okok_common.exceptions import (
    ConflictProblem,
    ForbiddenProblem,
    NotFoundProblem,
    require_decimal,
    require_uuid,
)
from okok_common.openapi import safe_extend_schema
from okok_common.pagination import paginate_queryset_response
from okok_common.suivi import jeton_de_la_requete, jeton_suivi_valide
from okok_common.permissions import IsInternalService, require_roles
from drf_spectacular.utils import OpenApiParameter, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Paiement, Remboursement
from .serializers import (
    PaiementInitierSerializer,
    PaiementSerializer,
    RemboursementAdminSerializer,
    RemboursementInterneSerializer,
    RemboursementSerializer,
    WebhookOperateurSerializer,
)
from .services import PaiementService


TAG = ["Paiements"]
_IDEMP = OpenApiParameter(
    "Idempotency-Key", str, OpenApiParameter.HEADER, required=False,
    description="UUID unique par tentative de paiement. Rejouer la même clé renvoie le paiement déjà créé au lieu d'en créer un second.",
)
_ID_PAIEMENT = OpenApiParameter("id_paiement", str, OpenApiParameter.PATH, description="Identifiant (UUID) du paiement.")


class PaiementsView(APIView):
    def get_permissions(self):
        return [require_roles("ADMIN")()] if self.request.method == "GET" else [AllowAny()]

    @safe_extend_schema(
        tags=TAG,
        summary="Lister tous les paiements",
        description="Retourne la liste paginée de tous les paiements de la plateforme. Réservé aux administrateurs. "
        "Les résultats peuvent être filtrés par statut du paiement et par opérateur.",
        parameters=[
            OpenApiParameter("statut", str, description="Filtre sur le statut du paiement (par exemple EN_ATTENTE, PAYE, ECHEC)."),
            OpenApiParameter("operateur", str, description="Filtre sur l'opérateur (MTN_MOMO, ORANGE_MONEY, ESPECES, SANDBOX)."),
        ],
        responses={200: PaiementSerializer(many=True), 401: None, 403: None},
    )
    def get(self, request):
        qs = Paiement.objects.all()
        if st := request.query_params.get("statut"):
            qs = qs.filter(statut_paiement=st.strip().upper())
        if op := request.query_params.get("operateur"):
            qs = qs.filter(operateur=op.strip().upper())
        return paginate_queryset_response(qs, request, PaiementSerializer)

    @safe_extend_schema(
        tags=TAG,
        summary="Initier le paiement d'une commande",
        description="Démarre le paiement d'une commande par Mobile Money (MTN MoMo, Orange Money), en espèces ou en mode test. "
        "Une clé d'idempotence est obligatoire (en-tête Idempotency-Key ou champ idempotencyKey) pour éviter les doubles débits. "
        "Retourne 202 lorsque la confirmation de l'opérateur est attendue, et 201 pour les espèces : la commande est alors confirmée tout de suite "
        "(code de remise envoyé, préparation possible) et le paiement reste EN_ATTENTE jusqu'à l'encaissement par le livreur.",
        parameters=[_IDEMP],
        request=PaiementInitierSerializer,
        responses={201: PaiementSerializer, 202: PaiementSerializer, 409: None, 422: None},
    )
    def post(self, request):
        idemp = request.headers.get("Idempotency-Key") or request.data.get("idempotencyKey")
        idemp_uuid = require_uuid(idemp, "Idempotency-Key")
        id_cmd = require_uuid(request.data.get("idCommande"), "idCommande")
        montant = require_decimal(request.data.get("montantFcfa"), "montantFcfa", allow_zero=False)
        uid = str(request.user.id) if getattr(request.user, "is_authenticated", False) else None
        paiement, is_cash = PaiementService.initiate_payment(
            idemp_key=idemp_uuid,
            id_commande=id_cmd,
            id_client_ref=uid,
            montant_fcfa=montant,
            operateur=str(request.data.get("operateur", "SANDBOX")),
            tel_payeur=str(request.data.get("telPayeur", "")),
            correlation_id=getattr(request, "correlation_id", ""),
        )
        return Response(
            PaiementSerializer(paiement).data,
            status=status.HTTP_201_CREATED if is_cash else status.HTTP_202_ACCEPTED,
        )


class PaiementModeView(APIView):
    """R41 : indique publiquement si les paiements sont reels ou simules, pour l'afficher sur le site."""

    permission_classes = [AllowAny]

    @safe_extend_schema(
        tags=TAG,
        summary="Connaître le mode de paiement",
        description="Indique si les paiements mobile money sont réels ou simulés (démonstration : aucun argent n'est débité). "
        "Le site l'affiche dans un bandeau. Accessible à tous, sans corps.",
        responses={200: inline_serializer("PaiementModeOut", {
            "mode": serializers.CharField(help_text="SANDBOX (démonstration) ou PRODUCTION."),
            "paiementsReels": serializers.BooleanField(),
        })},
    )
    def get(self, request):
        mode = str(settings.PAYMENT_MODE or "SANDBOX").upper()
        return Response({"mode": mode, "paiementsReels": mode != "SANDBOX"}, status=status.HTTP_200_OK)


class PaiementDetailView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        tags=TAG,
        summary="Consulter un paiement",
        description="Retourne le détail d'un paiement. Un client connecté ne peut voir que ses propres paiements, un administrateur les voit tous. "
        "Un visiteur non connecté envoie le jeton du lien de suivi de la commande dans l'en-tête X-Suivi-Token (le téléphone ne suffit pas).",
        parameters=[
            _ID_PAIEMENT,
            OpenApiParameter(
                "X-Suivi-Token", str, location=OpenApiParameter.HEADER, required=False,
                description="Jeton du lien de suivi de la commande, requis pour un visiteur non connecté.",
            ),
        ],
        responses={200: PaiementSerializer, 403: None, 404: None},
    )
    def get(self, request, id_paiement: str):
        p = Paiement.objects.filter(id_paiement=id_paiement).first()
        if not p:
            raise NotFoundProblem("Paiement introuvable.")
        if getattr(request.user, "is_authenticated", False):
            if request.user.role.upper() != "ADMIN" and str(p.id_client_ref) != str(request.user.id):
                raise ForbiddenProblem("Accès refusé.")
            return Response(PaiementSerializer(p).data, status=status.HTTP_200_OK)

        # R32 : un visiteur prouve son droit avec le jeton du lien de suivi, verifie par Boutique.
        if jeton_suivi_valide(
            str(p.id_commande_ref), jeton_de_la_requete(request), correlation_id=getattr(request, "correlation_id", "")
        ):
            return Response(PaiementSerializer(p).data, status=status.HTTP_200_OK)
        raise NotFoundProblem("Paiement introuvable.")


class _WebhookBaseView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    operateur_code = "MTN_MOMO"

    @safe_extend_schema(
        tags=["Webhooks opérateurs"],
        summary="Recevoir une notification de paiement d'un opérateur",
        description="Point d'entrée appelé par l'opérateur Mobile Money pour confirmer ou refuser un paiement. "
        "Le corps est authentifié par une signature HMAC (en-têtes X-Signature-HMAC et X-Webhook-Timestamp) et n'utilise pas de clé d'application. "
        "Ne pas appeler manuellement.",
        parameters=[
            OpenApiParameter("X-Signature-HMAC", str, OpenApiParameter.HEADER, description="Signature HMAC du corps brut fournie par l'opérateur."),
            OpenApiParameter("X-Webhook-Timestamp", str, OpenApiParameter.HEADER, description="Horodatage de l'envoi, utilisé contre le rejeu."),
        ],
        request=WebhookOperateurSerializer,
        responses={200: PaiementSerializer, 401: None, 404: None},
    )
    def post(self, request):
        PaiementService.verify_webhook_security(
            operateur=self.operateur_code,
            raw_body=request.body,
            signature=request.headers.get("X-Signature-HMAC", ""),
            timestamp_hdr=request.headers.get("X-Webhook-Timestamp", ""),
        )
        p = PaiementService.process_webhook(
            operateur=self.operateur_code,
            payload=request.data,
            correlation_id=getattr(request, "correlation_id", ""),
        )
        return Response(PaiementSerializer(p).data, status=status.HTTP_200_OK)


class WebhookMoMoView(_WebhookBaseView):
    operateur_code = "MTN_MOMO"


class WebhookOmView(_WebhookBaseView):
    operateur_code = "ORANGE_MONEY"


class PaiementEncaisserEspecesView(APIView):
    permission_classes = [require_roles("LIVREUR", "ADMIN")]

    @safe_extend_schema(
        tags=TAG,
        summary="Encaisser un paiement en espèces",
        description="Confirme l'encaissement en espèces d'un paiement à la livraison. Réservé à l'administrateur et au livreur assigné à la livraison de cette commande (403 pour un autre livreur). Aucun corps de requête n'est nécessaire.",
        parameters=[_ID_PAIEMENT],
        request=None,
        responses={200: PaiementSerializer, 403: None, 404: None, 409: None},
    )
    def post(self, request, id_paiement: str):
        p = PaiementService.encaisser_especes(
            id_paiement=str(id_paiement),
            correlation_id=getattr(request, "correlation_id", ""),
            id_acteur=str(request.user.id),
            role_acteur=request.user.role,
        )
        return Response(PaiementSerializer(p).data, status=status.HTTP_200_OK)


class PaiementRembourserAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=TAG,
        summary="Rembourser un paiement (administrateur)",
        description="Déclenche le remboursement total ou partiel d'un paiement déjà réglé. Réservé aux administrateurs. "
        "Retourne 200 si le remboursement est effectué immédiatement et 202 s'il est en attente de traitement par l'opérateur.",
        parameters=[_ID_PAIEMENT],
        request=RemboursementAdminSerializer,
        responses={200: RemboursementSerializer, 202: RemboursementSerializer, 403: None, 404: None, 409: None, 422: None},
    )
    def post(self, request, id_paiement: str):
        montant = (
            require_decimal(request.data["montantFcfa"], "montantFcfa", allow_zero=False)
            if "montantFcfa" in request.data and request.data["montantFcfa"] is not None
            else None
        )
        remb, immediate = PaiementService.refund(
            id_paiement=str(id_paiement),
            motif=str(request.data.get("motif", "Remboursement admin")),
            montant_fcfa=montant,
        )
        return Response(
            RemboursementSerializer(remb).data,
            status=status.HTTP_200_OK if immediate else status.HTTP_202_ACCEPTED,
        )


_ID_REMB = OpenApiParameter("id_remboursement", str, OpenApiParameter.PATH, description="Identifiant (UUID) du remboursement.")


class RemboursementsAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=TAG,
        summary="Lister les remboursements (administrateur)",
        description=(
            "Liste paginée des remboursements, du plus récent au plus ancien. Filtre statut : EFFECTUE, "
            "A_TRAITER_MANUELLEMENT (à traiter par l'admin) ou REFUSE. Réservé aux administrateurs."
        ),
        parameters=[OpenApiParameter("statut", str, OpenApiParameter.QUERY, required=False, description="Statut du remboursement.")],
        responses={200: RemboursementSerializer(many=True)},
    )
    def get(self, request):
        qs = Remboursement.objects.select_related("paiement").order_by("-date_demande")
        statut = request.query_params.get("statut")
        if statut:
            qs = qs.filter(statut_remboursement=statut.strip().upper())
        return paginate_queryset_response(qs, request, RemboursementSerializer)


class RemboursementTraiterAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=TAG,
        summary="Clore un remboursement manuel (administrateur)",
        description=(
            "Pour un remboursement en A_TRAITER_MANUELLEMENT (l'opérateur l'a refusé ou était injoignable). "
            "decision = EFFECTUE : l'argent a été rendu hors plateforme, le paiement passe REMBOURSE et le client est notifié. "
            "decision = REFUSE : le remboursement n'aura pas lieu. Erreurs : 404, 409 déjà clos, 422 décision invalide."
        ),
        parameters=[_ID_REMB],
        request=inline_serializer("RemboursementTraiterIn", {
            "decision": serializers.ChoiceField(choices=["EFFECTUE", "REFUSE"]),
            "commentaire": serializers.CharField(required=False, help_text="Ex. référence du dépôt MoMo manuel."),
        }),
        responses={200: RemboursementSerializer},
    )
    def post(self, request, id_remboursement: str):
        remb = PaiementService.close_manual_refund(
            id_remboursement=str(id_remboursement),
            decision=str(request.data.get("decision", "")),
            commentaire=str(request.data.get("commentaire", "")),
        )
        return Response(RemboursementSerializer(remb).data, status=status.HTTP_200_OK)


from okok_common.permissions import internal_from  # noqa: E402  (R43, place ici pour limiter les conflits)


class InternalPaiementRefundView(APIView):
    authentication_classes = []
    permission_classes = [internal_from("boutique", "livraison")]

    @safe_extend_schema(
        tags=["Interne"],
        summary="Rembourser le paiement d'une commande (service à service)",
        description="Appel interne entre microservices, par exemple lors de l'annulation d'une commande. Non exposé au public.",
        request=RemboursementInterneSerializer,
        responses={200: RemboursementSerializer, 202: RemboursementSerializer, 409: None},
    )
    def post(self, request):
        id_cmd = require_uuid(request.data.get("idCommande"), "idCommande")
        p = Paiement.objects.filter(id_commande_ref=id_cmd, statut_paiement="PAYE").first()
        if not p:
            # Commande en especes annulee avant l'encaissement : rien a rembourser, le paiement
            # est clos pour que le livreur ne puisse plus l'encaisser.
            nb = Paiement.objects.filter(
                id_commande_ref=id_cmd, mode_paiement="ESPECES_LIVRAISON", statut_paiement="EN_ATTENTE"
            ).update(statut_paiement="ECHOUE", motif_echec="Commande annulée avant l'encaissement des espèces.")
            if nb:
                return Response({"ok": True, "especesAnnulees": nb}, status=status.HTTP_200_OK)
            raise ConflictProblem("Aucun paiement payé remboursable pour cette commande.")
        remb, immediate = PaiementService.refund(
            id_paiement=str(p.id_paiement),
            motif=str(request.data.get("motif", "Annulation / incident")),
        )
        return Response(
            RemboursementSerializer(remb).data,
            status=status.HTTP_200_OK if immediate else status.HTTP_202_ACCEPTED,
        )


class InternalPaiementByCommandeView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Interne"],
        summary="Retrouver le paiement d'une commande (service à service)",
        description="Appel interne entre microservices : retourne le dernier paiement enregistré pour une commande. Non exposé au public.",
        parameters=[OpenApiParameter("id_commande", str, OpenApiParameter.PATH, description="Identifiant (UUID) de la commande.")],
        responses={200: PaiementSerializer, 404: None},
    )
    def get(self, _request, id_commande: str):
        p = Paiement.objects.filter(id_commande_ref=id_commande).first()
        if not p:
            raise NotFoundProblem("Paiement introuvable pour cette commande.")
        return Response(PaiementSerializer(p).data, status=status.HTTP_200_OK)
