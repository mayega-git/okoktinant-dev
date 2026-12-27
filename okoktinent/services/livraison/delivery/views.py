"""Vues REST publiques et vues internes du microservice Livraison."""
from __future__ import annotations

import uuid
from datetime import date, time
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.utils import timezone
from okok_common.events import call_internal_service, publish_domain_event
from okok_common.exceptions import (
    ConflictProblem,
    ForbiddenProblem,
    NotFoundProblem,
    UnprocessableProblem,
    parse_bool_strict,
    require_decimal,
    require_int,
    require_uuid,
)
from okok_common.audit import noter_avant
from okok_common.suivi import jeton_de_la_requete, jeton_suivi_valide
from okok_common.openapi import safe_extend_schema
from okok_common.pagination import paginate_queryset_response
from okok_common.permissions import IsInternalService, require_roles
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CreneauHoraire, IncidentLivraison, Livraison, Livreur, ZoneLivraison
from .serializers import (
    CreneauCreateSerializer,
    CreneauSerializer,
    CreneauUpdateSerializer,
    IncidentCreateSerializer,
    IncidentDecisionSerializer,
    IncidentSerializer,
    LivraisonAnnulerSerializer,
    LivraisonAdminSerializer,
    LivraisonDisponibleSerializer,
    LivraisonPublicSuiviSerializer,
    LivraisonSerializer,
    LivraisonTerminerSerializer,
    LivreurDisponibiliteSerializer,
    LivreurMeSerializer,
    PositionGpsInputSerializer,
    ZoneCreateSerializer,
    ZoneSerializer,
    ZoneUpdateSerializer,
    resolve_live_gps,
)
from .services import LivraisonService, creneau_ferme_a_la_commande

VALID_INCIDENT_TYPES = {"RETARD", "CLIENT_ABSENT", "COLIS_ENDOMMAGE", "NON_CONFORMITE_CHAINE_CHAUD", "AUTRE"}
VALID_DECISION_ADMIN = {"EN_ANALYSE", "REMPLACEMENT", "REMBOURSEMENT", "AVOIR", "CLOTURE", "SANS_SUITE"}


def _parse_time_strict(raw: object, field: str) -> time:
    try:
        return time.fromisoformat(str(raw).strip())
    except (ValueError, TypeError) as exc:
        raise UnprocessableProblem(f"Format d'heure invalide pour '{field}' (HH:MM attendu).") from exc


def _is_admin(request) -> bool:
    return bool(getattr(request.user, "is_authenticated", False) and getattr(request.user, "role", "").upper() == "ADMIN")


def _build_public_suivi_payload(liv: Livraison) -> dict:
    pos_data = resolve_live_gps(liv)
    payload = LivraisonPublicSuiviSerializer(liv).data
    payload["position"] = pos_data
    payload["carteDisponible"] = pos_data is not None
    return payload


class CreneauxView(APIView):
    def get_permissions(self):
        return [require_roles("ADMIN")()] if self.request.method == "POST" else [AllowAny()]

    @safe_extend_schema(
        tags=["Livraison - Créneaux et zones (administration)"],
        summary="Lister les créneaux de livraison",
        description="Retourne les créneaux horaires de livraison. Par défaut seuls les créneaux actifs sont renvoyés ; un filtre par date permet de voir les créneaux disponibles un jour donné. Les créneaux inactifs ne sont visibles que si inclureInactifs vaut true (réservé à l'administration).",
        responses=CreneauSerializer(many=True),
        parameters=[
            OpenApiParameter("inclureInactifs", type=bool, location=OpenApiParameter.QUERY, required=False, description="true pour inclure les créneaux désactivés (administrateur uniquement)."),
            OpenApiParameter("dateCible", type=str, location=OpenApiParameter.QUERY, required=False, description="Date au format AAAA-MM-JJ pour ne voir que les créneaux ouverts ce jour-là."),
        ],
    )
    def get(self, request):
        include_inactive = request.query_params.get("inclureInactifs", "").lower() == "true"
        if include_inactive and not _is_admin(request):
            raise ForbiddenProblem("Paramètre inclureInactifs réservé à l'administrateur.")
        qs = CreneauHoraire.objects.all() if include_inactive else CreneauHoraire.objects.filter(statut_creneau="ACTIF")
        if raw_date := request.query_params.get("dateCible"):
            try:
                target = date.fromisoformat(raw_date.strip())
            except ValueError as exc:
                raise UnprocessableProblem("dateCible invalide (YYYY-MM-DD attendu).") from exc
            qs = qs.filter(
                models.Q(date_specifique=target) | models.Q(date_specifique__isnull=True, jour_semaine=target.weekday())
            )
        return paginate_queryset_response(qs, request, CreneauSerializer)

    @safe_extend_schema(
        tags=["Livraison - Créneaux et zones (administration)"],
        summary="Créer un créneau de livraison",
        description="Crée un créneau horaire récurrent (jour de la semaine) ou exceptionnel (date précise) avec sa capacité maximale. Refusé si le créneau chevauche un créneau existant. Réservé à l'administrateur.",
        request=CreneauCreateSerializer,
        responses={201: CreneauSerializer},
    )
    def post(self, request):
        if "heureDebut" not in request.data or "heureFin" not in request.data:
            raise UnprocessableProblem("heureDebut et heureFin sont requis.")
        hd = _parse_time_strict(request.data["heureDebut"], "heureDebut")
        hf = _parse_time_strict(request.data["heureFin"], "heureFin")
        cap = require_int(request.data.get("capaciteMax", 20), "capaciteMax", min_val=1)
        jour = request.data.get("jourSemaine")
        if jour is not None:
            jour = require_int(jour, "jourSemaine", min_val=0, max_val=6)
        dspec = request.data.get("dateSpecifique")
        if dspec is not None:
            try:
                dspec = date.fromisoformat(str(dspec))
            except ValueError as exc:
                raise UnprocessableProblem("dateSpecifique invalide (YYYY-MM-DD).") from exc
        if jour is None and dspec is None:
            raise UnprocessableProblem("Indiquer jourSemaine ou dateSpecifique.")

        LivraisonService.ensure_no_slot_overlap(jour_semaine=jour, date_specifique=dspec, heure_debut=hd, heure_fin=hf)
        cr = CreneauHoraire.objects.create(
            jour_semaine=jour, date_specifique=dspec, heure_debut=hd, heure_fin=hf, capacite_max=cap
        )
        return Response(CreneauSerializer(cr).data, status=status.HTTP_201_CREATED)


class CreneauDetailView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=["Livraison - Créneaux et zones (administration)"],
        summary="Modifier un créneau de livraison",
        description="Modifie les horaires, la capacité ou le statut (ACTIF/INACTIF) d'un créneau. La capacité ne peut pas descendre sous les réservations en cours et un créneau réservé ne peut pas être désactivé. Réservé à l'administrateur.",
        request=CreneauUpdateSerializer,
        responses={200: CreneauSerializer},
        parameters=[
            OpenApiParameter("id_creneau", type=str, location=OpenApiParameter.PATH, description="Identifiant du créneau."),
        ],
    )
    def patch(self, request, id_creneau: str):
        cr = CreneauHoraire.objects.filter(id_creneau=id_creneau).first()
        if not cr:
            raise NotFoundProblem("Créneau introuvable.")
        hd = _parse_time_strict(request.data["heureDebut"], "heureDebut") if "heureDebut" in request.data else cr.heure_debut
        hf = _parse_time_strict(request.data["heureFin"], "heureFin") if "heureFin" in request.data else cr.heure_fin
        LivraisonService.ensure_no_slot_overlap(
            jour_semaine=cr.jour_semaine, date_specifique=cr.date_specifique, heure_debut=hd, heure_fin=hf, exclude_id=cr.id_creneau
        )
        cr.heure_debut, cr.heure_fin = hd, hf
        if "capaciteMax" in request.data:
            new_cap = require_int(request.data["capaciteMax"], "capaciteMax", min_val=1)
            if new_cap < cr.reservations_actuelles:
                raise ConflictProblem(
                    f"Impossible de réduire la capacité sous les réservations actives ({cr.reservations_actuelles})."
                )
            cr.capacite_max = new_cap
        if "statutCreneau" in request.data:
            new_st = str(request.data["statutCreneau"]).upper()
            if new_st not in ("ACTIF", "INACTIF"):
                raise UnprocessableProblem("statutCreneau invalide (ACTIF ou INACTIF).")
            if new_st == "INACTIF" and cr.reservations_actuelles > 0:
                raise ConflictProblem("Impossible de désactiver un créneau ayant des réservations en cours.")
            cr.statut_creneau = new_st
        cr.save()
        return Response(CreneauSerializer(cr).data, status=status.HTTP_200_OK)


class ZonesView(APIView):
    def get_permissions(self):
        return [require_roles("ADMIN")()] if self.request.method == "POST" else [AllowAny()]

    @safe_extend_schema(
        tags=["Livraison - Créneaux et zones (administration)"],
        summary="Lister les zones de livraison",
        description="Retourne les zones de livraison avec leur tarif, leur durée maximale et le nombre d'arrêts autorisés. Les zones désactivées ne sont affichées que si inclureInactives vaut true.",
        responses=ZoneSerializer(many=True),
        parameters=[
            OpenApiParameter("inclureInactives", type=bool, location=OpenApiParameter.QUERY, required=False, description="true pour inclure les zones désactivées."),
        ],
    )
    def get(self, request):
        include_inactive = request.query_params.get("inclureInactives", "").lower() == "true"
        if include_inactive and not _is_admin(request):
            raise ForbiddenProblem("Paramètre inclureInactives réservé à l'administrateur.")
        qs = ZoneLivraison.objects.all() if include_inactive else ZoneLivraison.objects.filter(active=True)
        return paginate_queryset_response(qs, request, ZoneSerializer)

    @safe_extend_schema(
        tags=["Livraison - Créneaux et zones (administration)"],
        summary="Créer une zone de livraison",
        description="Ajoute une zone de livraison avec son tarif en francs CFA. Le nom de la zone doit être unique. Réservé à l'administrateur.",
        request=ZoneCreateSerializer,
        responses={201: ZoneSerializer},
    )
    def post(self, request):
        nom = str(request.data.get("nomZone", "")).strip()
        if not nom:
            raise UnprocessableProblem("nomZone est requis.")
        tarif = require_int(request.data.get("tarifFcfa"), "tarifFcfa", min_val=1)
        duree = require_int(request.data.get("dureeMaxMin", 45), "dureeMaxMin", min_val=1)
        arrets = require_int(request.data.get("maxArrets", 2), "maxArrets", min_val=1)
        try:
            with transaction.atomic():
                zone = ZoneLivraison.objects.create(
                    nom_zone=nom,
                    tarif_fcfa=tarif,
                    duree_max_min=duree,
                    max_arrets_autorises=arrets,
                )
        except IntegrityError as exc:
            raise ConflictProblem("Une zone portant ce nom existe déjà.") from exc
        return Response(ZoneSerializer(zone).data, status=status.HTTP_201_CREATED)


class ZoneDetailView(APIView):
    """Édition d'une zone de livraison (ADMIN)."""

    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=["Livraison - Créneaux et zones (administration)"],
        summary="Modifier une zone de livraison",
        description="Met à jour le nom, le tarif, la durée maximale, le nombre d'arrêts ou l'état actif d'une zone. Le nom doit rester unique. Réservé à l'administrateur.",
        request=ZoneUpdateSerializer,
        responses={200: ZoneSerializer},
        parameters=[
            OpenApiParameter("id_zone", type=str, location=OpenApiParameter.PATH, description="Identifiant de la zone."),
        ],
    )
    def patch(self, request, id_zone: str):
        zone = ZoneLivraison.objects.filter(id_zone=id_zone).first()
        if not zone:
            raise NotFoundProblem("Zone de livraison introuvable.")
        noter_avant(request, {"nom_zone": zone.nom_zone, "tarif_fcfa": zone.tarif_fcfa, "active": zone.active})
        if "nomZone" in request.data:
            new_nom = str(request.data["nomZone"]).strip()
            if not new_nom:
                raise UnprocessableProblem("nomZone ne peut pas être vide.")
            if ZoneLivraison.objects.filter(nom_zone__iexact=new_nom).exclude(id_zone=zone.id_zone).exists():
                raise ConflictProblem("Une autre zone porte déjà ce nom.")
            zone.nom_zone = new_nom
        if "tarifFcfa" in request.data:
            zone.tarif_fcfa = require_int(request.data["tarifFcfa"], "tarifFcfa", min_val=1)
        if "dureeMaxMin" in request.data:
            zone.duree_max_min = require_int(request.data["dureeMaxMin"], "dureeMaxMin", min_val=1)
        if "maxArrets" in request.data:
            zone.max_arrets_autorises = require_int(request.data["maxArrets"], "maxArrets", min_val=1)
        if "active" in request.data:
            zone.active = parse_bool_strict(request.data["active"], "active")
        zone.save()
        return Response(ZoneSerializer(zone).data, status=status.HTTP_200_OK)


class LivreursAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=["Livraison - Administration"],
        summary="Lister les livreurs",
        description="Liste paginée des livreurs avec zone, véhicule, disponibilité et statut. Filtres : idZone, disponible (true/false), statut (ACTIF, INACTIF). Réservé aux administrateurs.",
        parameters=[
            OpenApiParameter("idZone", type=str, location=OpenApiParameter.QUERY, required=False, description="Zone principale."),
            OpenApiParameter("disponible", type=bool, location=OpenApiParameter.QUERY, required=False, description="Disponibilité actuelle."),
            OpenApiParameter("statut", type=str, location=OpenApiParameter.QUERY, required=False, description="ACTIF ou INACTIF."),
        ],
        responses=LivreurMeSerializer(many=True),
    )
    def get(self, request):
        qs = Livreur.objects.select_related("zone_principale").order_by("nom", "prenom")
        if z := request.query_params.get("idZone"):
            qs = qs.filter(zone_principale_id=require_uuid(z, "idZone"))
        if (d := request.query_params.get("disponible")) is not None:
            qs = qs.filter(disponibilite=parse_bool_strict(d, "disponible"))
        if st := request.query_params.get("statut"):
            qs = qs.filter(statut=st.strip().upper())
        return paginate_queryset_response(qs, request, LivreurMeSerializer)


class LivreurAdminDetailView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=["Livraison - Administration"],
        summary="Modifier un livreur",
        description="Change la zone principale, le véhicule, la plaque ou le statut (ACTIF, INACTIF) d'un livreur. Un livreur INACTIF devient indisponible et ne voit plus de courses. Erreurs : 404, 422.",
        parameters=[OpenApiParameter("id_livreur", type=str, location=OpenApiParameter.PATH, description="Identifiant du livreur.")],
        request=inline_serializer("LivreurAdminPatchIn", {
            "idZone": serializers.UUIDField(required=False),
            "vehicule": serializers.CharField(required=False, max_length=50),
            "plaque": serializers.CharField(required=False, max_length=30),
            "statut": serializers.ChoiceField(choices=["ACTIF", "INACTIF"], required=False),
        }),
        responses=LivreurMeSerializer,
    )
    @transaction.atomic
    def patch(self, request, id_livreur: str):
        livreur = Livreur.objects.select_for_update().filter(id_livreur=id_livreur).first()
        if not livreur:
            raise NotFoundProblem("Livreur introuvable.")
        champs = []
        if "idZone" in request.data:
            zone = ZoneLivraison.objects.filter(id_zone=require_uuid(request.data.get("idZone"), "idZone"), active=True).first()
            if not zone:
                raise UnprocessableProblem("Zone inexistante ou inactive.")
            livreur.zone_principale = zone
            champs.append("zone_principale")
        if "vehicule" in request.data:
            livreur.vehicule = str(request.data["vehicule"])[:50]
            champs.append("vehicule")
        if "plaque" in request.data:
            livreur.plaque_immatriculation = str(request.data["plaque"])[:30]
            champs.append("plaque_immatriculation")
        if "statut" in request.data:
            st = str(request.data["statut"]).upper()
            if st not in ("ACTIF", "INACTIF"):
                raise UnprocessableProblem("statut attendu : ACTIF ou INACTIF.")
            livreur.statut = st
            champs.append("statut")
            if st == "INACTIF":
                livreur.disponibilite = False
                champs.append("disponibilite")
        if champs:
            livreur.save(update_fields=champs)
        return Response(LivreurMeSerializer(Livreur.objects.select_related("zone_principale").get(pk=livreur.pk)).data, status=status.HTTP_200_OK)


class LivreurMeView(APIView):
    """Lecture et bascule de disponibilité du livreur connecté."""

    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Consulter mon profil livreur",
        description="Retourne le profil du livreur connecté : zone principale, véhicule, statut et disponibilité.",
        responses=LivreurMeSerializer,
    )
    def get(self, request):
        livreur = Livreur.objects.select_related("zone_principale").filter(id_utilisateur_ref=request.user.id).first()
        if not livreur:
            raise NotFoundProblem("Profil livreur introuvable.")
        return Response(LivreurMeSerializer(livreur).data, status=status.HTTP_200_OK)

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Changer ma disponibilité",
        description="Permet au livreur connecté de se déclarer disponible ou indisponible. Il ne peut pas se mettre indisponible tant qu'une course est assignée, en cours ou en incident.",
        request=LivreurDisponibiliteSerializer,
        responses={200: LivreurMeSerializer},
    )
    @transaction.atomic
    def patch(self, request):
        livreur = Livreur.objects.select_for_update().select_related("zone_principale").filter(id_utilisateur_ref=request.user.id).first()
        if not livreur:
            raise NotFoundProblem("Profil livreur introuvable.")
        if "disponibilite" not in request.data:
            raise UnprocessableProblem("Champ 'disponibilite' requis.")
        dispo = parse_bool_strict(request.data["disponibilite"], "disponibilite")
        if not dispo:
            has_active = Livraison.objects.filter(
                livreur=livreur,
                statut_livraison__in=("ASSIGNEE", "EN_COURS", "INCIDENT"),
            ).exists()
            if has_active:
                raise ConflictProblem("Impossible de passer indisponible tant qu'une course active est en cours.")
        livreur.disponibilite = dispo
        livreur.save(update_fields=["disponibilite"])
        return Response(LivreurMeSerializer(livreur).data, status=status.HTTP_200_OK)


class LivraisonsDisponiblesView(APIView):
    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Lister les courses disponibles",
        description="Retourne, de façon paginée, les livraisons non encore attribuées que le livreur peut accepter. Les coordonnées du client ne sont pas affichées avant l'acceptation. Refusé si le livreur est suspendu ou indisponible.",
        responses=LivraisonDisponibleSerializer(many=True),
    )
    def get(self, request):
        livreur = Livreur.objects.filter(id_utilisateur_ref=request.user.id).first()
        if not livreur or livreur.statut != "ACTIF" or not livreur.disponibilite:
            raise ForbiddenProblem("Livreur suspendu ou indisponible.")
        qs = Livraison.objects.select_related("zone").filter(statut_livraison="DISPONIBLE", livreur__isnull=True).order_by("date_livraison", "id_livraison")
        return paginate_queryset_response(qs, request, LivraisonDisponibleSerializer)


class LivraisonActiveView(APIView):
    """Course active courante du livreur (ou {data: null} si aucune)."""

    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Consulter ma course en cours",
        description="Retourne la course actuellement assignée au livreur connecté, ou un objet avec data nul s'il n'en a aucune.",
        responses=LivraisonSerializer,
    )
    def get(self, request):
        liv = (
            Livraison.objects.select_related("livreur", "zone", "creneau")
            .filter(livreur__id_utilisateur_ref=request.user.id, statut_livraison__in=("ASSIGNEE", "EN_COURS", "INCIDENT"))
            .first()
        )
        if not liv:
            return Response({"data": None}, status=status.HTTP_200_OK)
        return Response(LivraisonSerializer(liv).data, status=status.HTTP_200_OK)


class LivraisonHistoriqueView(APIView):
    """Historique paginé des courses terminées/annulées du livreur."""

    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Consulter mon historique de courses",
        description="Retourne, de façon paginée, les courses terminées ou annulées du livreur connecté.",
        responses=LivraisonSerializer(many=True),
    )
    def get(self, request):
        qs = (
            Livraison.objects.select_related("livreur", "zone", "creneau")
            .filter(livreur__id_utilisateur_ref=request.user.id, statut_livraison__in=("LIVREE", "ANNULEE", "INCIDENT"))
            .order_by("-date_livraison", "-heure_remise", "-id_livraison")
        )
        return paginate_queryset_response(qs, request, LivraisonSerializer)


class LivraisonTourneeView(APIView):
    """Tournée du livreur pour une date (et créneau optionnel)."""

    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Consulter ma tournée du jour",
        description="Retourne la tournée du livreur connecté pour une date donnée (aujourd'hui par défaut), éventuellement limitée à un créneau.",
        responses=LivraisonSerializer(many=True),
        parameters=[
            OpenApiParameter("date", type=str, location=OpenApiParameter.QUERY, required=False, description="Date de la tournée (AAAA-MM-JJ)."),
            OpenApiParameter("creneau", type=str, location=OpenApiParameter.QUERY, required=False, description="Identifiant d'un créneau pour filtrer la tournée."),
        ],
    )
    def get(self, request):
        target_date = timezone.localdate()
        if raw_d := request.query_params.get("date"):
            try:
                target_date = date.fromisoformat(raw_d.strip())
            except ValueError as exc:
                raise UnprocessableProblem("date invalide (YYYY-MM-DD attendu).") from exc
        qs = Livraison.objects.select_related("livreur", "zone", "creneau").filter(
            livreur__id_utilisateur_ref=request.user.id,
            date_livraison=target_date,
        )
        if raw_cr := request.query_params.get("creneau"):
            qs = qs.filter(creneau_id=require_uuid(raw_cr, "creneau"))
        qs = qs.order_by("creneau__heure_debut", "ordre_tournee", "id_livraison")
        return paginate_queryset_response(qs, request, LivraisonSerializer)


class LivraisonsAdminListView(APIView):
    """Liste globale des livraisons pour ADMIN / SUPERVISEUR."""

    permission_classes = [require_roles("ADMIN", "SUPERVISEUR")]

    @safe_extend_schema(
        tags=["Livraison - Pilotage administration"],
        summary="Lister toutes les livraisons",
        description="Retourne, de façon paginée, l'ensemble des livraisons avec filtres par statut, zone et date. Réservé aux administrateurs et superviseurs.",
        responses=LivraisonSerializer(many=True),
        parameters=[
            OpenApiParameter("statut", type=str, location=OpenApiParameter.QUERY, required=False, description="Statut de livraison (DISPONIBLE, ASSIGNEE, EN_COURS, INCIDENT, LIVREE, ANNULEE)."),
            OpenApiParameter("zone", type=str, location=OpenApiParameter.QUERY, required=False, description="Identifiant de la zone."),
            OpenApiParameter("date", type=str, location=OpenApiParameter.QUERY, required=False, description="Date de livraison (AAAA-MM-JJ)."),
        ],
    )
    def get(self, request):
        qs = Livraison.objects.select_related("livreur", "zone", "creneau").all()
        if st := request.query_params.get("statut"):
            qs = qs.filter(statut_livraison=st.strip().upper())
        if z := request.query_params.get("zone"):
            qs = qs.filter(zone_id=require_uuid(z, "zone"))
        if raw_d := request.query_params.get("date"):
            try:
                qs = qs.filter(date_livraison=date.fromisoformat(raw_d.strip()))
            except ValueError as exc:
                raise UnprocessableProblem("date invalide (YYYY-MM-DD attendu).") from exc
        return paginate_queryset_response(qs, request, LivraisonAdminSerializer)


class LivraisonAdminDetailView(APIView):
    """Détail complet d'une livraison pour ADMIN / SUPERVISEUR."""

    permission_classes = [require_roles("ADMIN", "SUPERVISEUR")]

    @safe_extend_schema(
        tags=["Livraison - Pilotage administration"],
        summary="Consulter le détail d'une livraison",
        description="Retourne toutes les informations d'une livraison, avec sa dernière position GPS connue. Réservé aux administrateurs et superviseurs.",
        responses=LivraisonAdminSerializer,
        parameters=[
            OpenApiParameter("id_livraison", type=str, location=OpenApiParameter.PATH, description="Identifiant de la livraison."),
        ],
    )
    def get(self, _request, id_livraison: str):
        liv = Livraison.objects.select_related("livreur", "zone", "creneau").filter(id_livraison=id_livraison).first()
        if not liv:
            raise NotFoundProblem("Livraison introuvable.")
        data = LivraisonAdminSerializer(liv).data
        data["incidents"] = IncidentSerializer(liv.incidents.all(), many=True).data
        return Response(data, status=status.HTTP_200_OK)


class IncidentsListView(APIView):
    """Liste paginée des incidents pour ADMIN / SUPERVISEUR."""

    permission_classes = [require_roles("ADMIN", "SUPERVISEUR")]

    @safe_extend_schema(
        tags=["Livraison - Pilotage administration"],
        summary="Lister les incidents de livraison",
        description="Retourne, de façon paginée, les incidents signalés pendant les livraisons, filtrables par décision de l'administration.",
        responses=IncidentSerializer(many=True),
        parameters=[
            OpenApiParameter("statut", type=str, location=OpenApiParameter.QUERY, required=False, description="Décision administrative (EN_ANALYSE, REMPLACEMENT, REMBOURSEMENT, AVOIR, CLOTURE, SANS_SUITE)."),
        ],
    )
    def get(self, request):
        qs = IncidentLivraison.objects.select_related("livraison").all()
        if st := request.query_params.get("statut"):
            qs = qs.filter(decision_admin=st.strip().upper())
        return paginate_queryset_response(qs, request, IncidentSerializer)


class IncidentDetailView(APIView):
    """Enregistrement de la décision admin sur un incident."""

    permission_classes = [require_roles("ADMIN", "SUPERVISEUR")]

    @safe_extend_schema(
        tags=["Livraison - Pilotage administration"],
        summary="Enregistrer la décision sur un incident",
        description="Enregistre la décision prise par l'administration sur un incident (remplacement, remboursement, avoir, clôture...) avec un commentaire facultatif.",
        request=IncidentDecisionSerializer,
        responses={200: IncidentSerializer},
        parameters=[
            OpenApiParameter("id_incident", type=str, location=OpenApiParameter.PATH, description="Identifiant de l'incident."),
        ],
    )
    def patch(self, request, id_incident: str):
        inc = IncidentLivraison.objects.select_related("livraison").filter(id_incident=id_incident).first()
        if not inc:
            raise NotFoundProblem("Incident introuvable.")
        dec = str(request.data.get("decisionAdmin", "")).upper()
        if dec not in VALID_DECISION_ADMIN:
            raise UnprocessableProblem(f"decisionAdmin invalide ({', '.join(sorted(VALID_DECISION_ADMIN))}).")
        inc.decision_admin = dec
        if "commentaireAdmin" in request.data:
            inc.commentaire_admin = str(request.data["commentaireAdmin"])
        inc.save(update_fields=["decision_admin", "commentaire_admin"])
        return Response(IncidentSerializer(inc).data, status=status.HTTP_200_OK)


class LivraisonAccepterView(APIView):
    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Accepter une course",
        description="Le livreur connecté prend en charge une livraison disponible. La livraison lui est alors assignée et ses coordonnées de contact deviennent visibles.",
        responses=LivraisonSerializer,
        parameters=[
            OpenApiParameter("id_livraison", type=str, location=OpenApiParameter.PATH, description="Identifiant de la livraison."),
        ],
    )
    def post(self, request, id_livraison: str):
        liv = LivraisonService.accept_delivery(id_livraison=str(id_livraison), id_utilisateur_livreur=request.user.id)
        return Response(LivraisonSerializer(liv).data, status=status.HTTP_200_OK)


class LivraisonPositionView(APIView):
    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Envoyer ma position GPS",
        description="Enregistre la position actuelle du livreur pendant une course, pour le suivi en temps réel par le client et l'administration.",
        request=PositionGpsInputSerializer,
        responses={200: OpenApiTypes.OBJECT},
        parameters=[
            OpenApiParameter("id_livraison", type=str, location=OpenApiParameter.PATH, description="Identifiant de la livraison."),
        ],
    )
    def post(self, request, id_livraison: str):
        liv = Livraison.objects.select_related("livreur").filter(id_livraison=id_livraison).first()
        if not liv:
            raise NotFoundProblem("Livraison introuvable.")
        if "latitude" not in request.data or "longitude" not in request.data:
            raise UnprocessableProblem("latitude et longitude sont requis.")
        try:
            lat = Decimal(str(request.data["latitude"]))
            lon = Decimal(str(request.data["longitude"]))
        except Exception as exc:
            raise UnprocessableProblem("latitude/longitude invalides.") from exc
        if not lat.is_finite() or not lon.is_finite():
            raise UnprocessableProblem("latitude/longitude doivent être finis.")
        LivraisonService.record_gps(
            liv=liv,
            id_utilisateur_livreur=request.user.id,
            lat=lat,
            lon=lon,
            correlation_id=getattr(request, "correlation_id", ""),
        )
        return Response({"ok": True}, status=status.HTTP_200_OK)


_PARAM_SUIVI = OpenApiParameter(
    "X-Suivi-Token", type=str, location=OpenApiParameter.HEADER, required=False,
    description="Jeton du lien de suivi de la commande (remis à sa création), requis pour un visiteur non connecté.",
)


class LivraisonSuiviView(APIView):
    permission_classes = [AllowAny]

    @safe_extend_schema(
        tags=["Livraison - Suivi client"],
        summary="Suivre une livraison (par identifiant)",
        description="Suivi d'une livraison. Sans connexion, le visiteur envoie le jeton du lien de suivi de sa commande dans l'en-tête X-Suivi-Token (la référence et le téléphone ne suffisent pas).",
        responses=LivraisonPublicSuiviSerializer,
        parameters=[
            OpenApiParameter("id_livraison", type=str, location=OpenApiParameter.PATH, description="Identifiant de la livraison."),
            _PARAM_SUIVI,
        ],
    )
    def get(self, request, id_livraison: str):
        liv = Livraison.objects.filter(id_livraison=id_livraison).first()
        if not liv:
            raise NotFoundProblem("Référence de suivi introuvable.")

        uid = str(request.user.id) if getattr(request.user, "is_authenticated", False) else None
        role = getattr(request.user, "role", "").upper() if getattr(request.user, "is_authenticated", False) else ""
        is_owner = uid and (str(liv.id_client_ref) == uid or role in ("ADMIN", "SUPERVISEUR"))
        if not is_owner and not jeton_suivi_valide(
            str(liv.id_commande_ref), jeton_de_la_requete(request), correlation_id=getattr(request, "correlation_id", "")
        ):
            raise ForbiddenProblem("Accès au suivi refusé.")

        return Response(_build_public_suivi_payload(liv), status=status.HTTP_200_OK)


class LivraisonSuiviRefView(APIView):
    """Suivi visiteur par commande + jeton du lien de suivi (R32)."""

    permission_classes = [AllowAny]

    @safe_extend_schema(
        tags=["Livraison - Suivi client"],
        summary="Suivre une livraison (par commande)",
        description="Suivi d'une livraison à partir de l'identifiant de la commande, sans connaître celui de la livraison. Le visiteur envoie le jeton du lien de suivi dans l'en-tête X-Suivi-Token.",
        responses=LivraisonPublicSuiviSerializer,
        parameters=[
            OpenApiParameter("idCommande", type=str, location=OpenApiParameter.QUERY, required=True, description="Identifiant de la commande."),
            _PARAM_SUIVI,
        ],
    )
    def get(self, request):
        id_commande = request.query_params.get("idCommande", "").strip()
        try:
            id_commande = str(uuid.UUID(id_commande))
        except ValueError as exc:
            raise NotFoundProblem("Livraison introuvable.") from exc
        if not jeton_suivi_valide(id_commande, jeton_de_la_requete(request), correlation_id=getattr(request, "correlation_id", "")):
            raise NotFoundProblem("Livraison introuvable.")
        liv = Livraison.objects.filter(id_commande_ref=id_commande).first()
        if not liv:
            raise NotFoundProblem("Livraison introuvable.")
        return Response(_build_public_suivi_payload(liv), status=status.HTTP_200_OK)


class LivraisonTerminerView(APIView):
    permission_classes = [require_roles("LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Terminer une livraison",
        description="Clôture la course après remise au client : le livreur saisit le code PIN du client, la température à l'arrivée (60 °C minimum pour la chaîne du chaud) et l'état du scellé.",
        request=LivraisonTerminerSerializer,
        responses={200: LivraisonSerializer},
        parameters=[
            OpenApiParameter("id_livraison", type=str, location=OpenApiParameter.PATH, description="Identifiant de la livraison."),
        ],
    )
    def post(self, request, id_livraison: str):
        liv = Livraison.objects.select_related("livreur").filter(id_livraison=id_livraison).first()
        if not liv:
            raise NotFoundProblem("Livraison introuvable.")
        if "tempArriveeC" not in request.data:
            raise UnprocessableProblem("La température à l'arrivée (tempArriveeC) est obligatoire (contrôle >= 60 C).")
        temp_c = require_decimal(request.data["tempArriveeC"], "tempArriveeC", allow_zero=True)
        scelle_intact = (
            parse_bool_strict(request.data["integriteScelle"], "integriteScelle")
            if "integriteScelle" in request.data
            else True
        )
        updated = LivraisonService.finish_delivery(
            liv=liv,
            id_utilisateur_livreur=request.user.id,
            code_pin=str(request.data.get("codeRemise", "")),
            scelle_intact=scelle_intact,
            temp_c=temp_c,
            correlation_id=getattr(request, "correlation_id", ""),
        )
        return Response(LivraisonSerializer(updated).data, status=status.HTTP_200_OK)


class LivraisonIncidentsView(APIView):
    permission_classes = [require_roles("LIVREUR", "ADMIN", "SUPERVISEUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Signaler un incident de livraison",
        description="Déclare un incident (retard, client absent, colis endommagé, chaîne du chaud rompue...). La livraison passe en statut INCIDENT ; si le repas est perdu, un remboursement est demandé au service de paiement.",
        request=IncidentCreateSerializer,
        responses={201: IncidentSerializer},
        parameters=[
            OpenApiParameter("id_livraison", type=str, location=OpenApiParameter.PATH, description="Identifiant de la livraison."),
        ],
    )
    @transaction.atomic
    def post(self, request, id_livraison: str):
        liv = Livraison.objects.select_for_update(of=("self",)).select_related("livreur").filter(id_livraison=id_livraison).first()
        if not liv:
            raise NotFoundProblem("Livraison introuvable.")
        if request.user.role.upper() == "LIVREUR":
            if not liv.livreur or str(liv.livreur.id_utilisateur_ref) != str(request.user.id):
                raise ForbiddenProblem("Un livreur ne peut signaler un incident que sur sa propre course.")
        desc = str(request.data.get("description", "")).strip()
        if not desc:
            raise UnprocessableProblem("Description d'incident requise.")
        type_inc = str(request.data.get("typeIncident", "RETARD")).upper()
        if type_inc not in VALID_INCIDENT_TYPES:
            raise UnprocessableProblem("typeIncident invalide.")
        isole = parse_bool_strict(request.data["repasIsole"], "repasIsole") if "repasIsole" in request.data else False

        inc = IncidentLivraison.objects.create(
            livraison=liv,
            type_incident=type_inc,
            description=desc,
            repas_isole=isole,
        )
        liv.statut_livraison = "INCIDENT"
        liv.save(update_fields=["statut_livraison"])
        if isole:
            call_internal_service(
                f"{settings.PAIEMENT_INTERNAL_URL}/paiements/refund",
                method="POST",
                payload={"idCommande": str(liv.id_commande_ref), "motif": desc},
                correlation_id=getattr(request, "correlation_id", ""),
            )
            call_internal_service(
                f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{liv.id_commande_ref}/status",
                method="POST",
                payload={"statut": "ECHEC_LIVRAISON"},
                correlation_id=getattr(request, "correlation_id", ""),
            )
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"inc:{inc.id_incident}",
                "code_evenement": "INCIDENT_LIVRAISON",
                "id_utilisateur_ref": str(liv.id_client_ref or ""),
                "canal": "IN_APP",
                "contact_destinataire": "admin",
                "langue": "fr",
                "variables": {"reference": liv.reference_commande, "motif": desc},
            },
        )
        return Response(IncidentSerializer(inc).data, status=status.HTTP_201_CREATED)


class LivraisonAnnulerView(APIView):
    permission_classes = [require_roles("ADMIN", "LIVREUR")]

    @safe_extend_schema(
        tags=["Livraison - Espace livreur"],
        summary="Annuler une livraison",
        description="Annule une livraison. Un livreur ne peut annuler que sa propre course ; l'administrateur peut annuler n'importe laquelle. Un motif peut être indiqué.",
        request=LivraisonAnnulerSerializer,
        responses={200: LivraisonSerializer},
        parameters=[
            OpenApiParameter("id_livraison", type=str, location=OpenApiParameter.PATH, description="Identifiant de la livraison."),
        ],
    )
    def post(self, request, id_livraison: str):
        updated = LivraisonService.cancel_delivery(
            id_livraison=str(id_livraison),
            actor_id=request.user.id,
            actor_role=request.user.role,
            motif=str(request.data.get("motifAnnulation", "")),
            correlation_id=getattr(request, "correlation_id", ""),
        )
        return Response(LivraisonSerializer(updated).data, status=status.HTTP_200_OK)


class InternalCreneauDispoView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Vérifier la disponibilité d'un créneau (interne)",
        description="Appelé par le service Boutique pour savoir s'il reste des places sur un créneau.",
        responses=OpenApiTypes.OBJECT,
        parameters=[
            OpenApiParameter("id_creneau", type=str, location=OpenApiParameter.PATH, description="Identifiant du créneau."),
        ],
    )
    def get(self, _request, id_creneau: str):
        cr = CreneauHoraire.objects.filter(id_creneau=id_creneau, statut_creneau="ACTIF").first()
        if not cr:
            raise NotFoundProblem("Créneau introuvable.")
        restant = max(0, cr.capacite_max - cr.reservations_actuelles)
        ouvert = not creneau_ferme_a_la_commande(cr)
        return Response(
            {"disponible": ouvert and restant > 0, "placesRestantes": restant, "ouvertALaCommande": ouvert},
            status=status.HTTP_200_OK,
        )


_JOURS_IA = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def creneau_libelle_ia(cr: CreneauHoraire) -> str | None:
    """Libelle convenu avec la cellule IA : jour en minuscules, tiret, heure de debut sur 2 chiffres, 'h' (ex. jeudi-12h)."""
    jour = cr.date_specifique.weekday() if cr.date_specifique else cr.jour_semaine
    if jour is None or not (0 <= int(jour) <= 6):
        return None
    return f"{_JOURS_IA[int(jour)]}-{cr.heure_debut.hour:02d}h"


class InternalCreneauDetailView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Décrire un créneau (interne)",
        description="Appelé par le service Boutique : jour, heures et libellé court du créneau (ex. jeudi-12h) pour les événements envoyés à l'IA. Répond quel que soit le statut du créneau.",
        responses=OpenApiTypes.OBJECT,
        parameters=[OpenApiParameter("id_creneau", type=str, location=OpenApiParameter.PATH, description="Identifiant du créneau.")],
    )
    def get(self, _request, id_creneau: str):
        cr = CreneauHoraire.objects.filter(id_creneau=id_creneau).first()
        if not cr:
            raise NotFoundProblem("Créneau introuvable.")
        return Response(
            {
                "idCreneau": str(cr.id_creneau),
                "jourSemaine": cr.jour_semaine,
                "dateSpecifique": cr.date_specifique.isoformat() if cr.date_specifique else None,
                "heureDebut": cr.heure_debut.strftime("%H:%M"),
                "heureFin": cr.heure_fin.strftime("%H:%M"),
                "libelleIa": creneau_libelle_ia(cr),
            },
            status=status.HTTP_200_OK,
        )


class InternalCreneauReserveView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Réserver un créneau (interne)",
        description="Appelé par le service Boutique : réserve temporairement une place sur un créneau pour une commande.",
        request=inline_serializer("ReservationCreneauIn", {"idCommande": serializers.UUIDField(help_text="Identifiant de la commande."), "ttlMin": serializers.IntegerField(required=False, default=15, min_value=1, max_value=120, help_text="Durée de la réservation en minutes.")}),
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT},
        parameters=[
            OpenApiParameter("id_creneau", type=str, location=OpenApiParameter.PATH, description="Identifiant du créneau."),
        ],
    )
    def post(self, request, id_creneau: str):
        id_cmd = require_uuid(request.data.get("idCommande"), "idCommande")
        ttl_min = require_int(request.data.get("ttlMin", 15), "ttlMin", min_val=1, max_val=120)
        res, created = LivraisonService.reserve_creneau(
            id_creneau=str(id_creneau),
            id_commande=id_cmd,
            ttl_min=ttl_min,
        )
        return Response(
            {"idReservation": str(res.id_reservation), "expireA": res.expire_a.isoformat()},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class InternalCreneauReleaseView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Libérer un créneau (interne)",
        description="Appelé par le service Boutique : libère la place réservée pour une commande.",
        responses={204: None},
        parameters=[
            OpenApiParameter("id_creneau", type=str, location=OpenApiParameter.PATH, description="Identifiant du créneau."),
        ],
    )
    def delete(self, _request, id_commande: str):
        LivraisonService.release_reservation(id_commande=str(id_commande))
        return Response({"ok": True}, status=status.HTTP_200_OK)


class InternalCreneauConfirmView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Confirmer la réservation d'un créneau (interne)",
        description="Appelé par le service Boutique quand la commande est payée : la réservation devient définitive et n'expire plus. Idempotent.",
        request=None,
        responses={200: OpenApiTypes.OBJECT, 404: OpenApiTypes.OBJECT},
        parameters=[
            OpenApiParameter("id_commande", type=str, location=OpenApiParameter.PATH, description="Identifiant de la commande."),
        ],
    )
    def post(self, _request, id_commande: str):
        res = LivraisonService.confirm_reservation(id_commande=str(id_commande))
        if res is None:
            raise NotFoundProblem("Aucune réservation de créneau pour cette commande.")
        return Response(
            {"idReservation": str(res.id_reservation), "statut": res.statut_reservation},
            status=status.HTTP_200_OK,
        )


class InternalZoneDetailView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Consulter une zone (interne)",
        description="Appelé par le service Boutique pour obtenir le tarif et les règles d'une zone.",
        responses=ZoneSerializer,
        parameters=[
            OpenApiParameter("id_zone", type=str, location=OpenApiParameter.PATH, description="Identifiant de la zone."),
        ],
    )
    def get(self, _request, id_zone: str):
        zone = ZoneLivraison.objects.filter(id_zone=id_zone, active=True).first()
        if not zone:
            raise NotFoundProblem("Zone de livraison introuvable ou inactive.")
        return Response(ZoneSerializer(zone).data, status=status.HTTP_200_OK)


class InternalLivraisonCreateView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Créer une livraison (interne)",
        description="Appelé par le service Boutique à la confirmation d'une commande : crée la livraison avec le créneau, la zone et les coordonnées du destinataire. Idempotent par commande.",
        request=inline_serializer("LivraisonCreateIn", {"idCommande": serializers.UUIDField(), "idCreneauRef": serializers.UUIDField(), "idZoneRef": serializers.UUIDField(), "referenceCommande": serializers.CharField(required=False), "idClientRef": serializers.UUIDField(required=False), "fraisLivraison": serializers.DecimalField(max_digits=10, decimal_places=2, required=False), "nomDestinataire": serializers.CharField(required=False), "telDestinataire": serializers.CharField(required=False), "adresseLivraison": serializers.CharField(required=False), "repereLivraison": serializers.CharField(required=False), "nbArticles": serializers.IntegerField(required=False)}),
        responses={200: LivraisonSerializer, 201: LivraisonSerializer},
    )
    def post(self, request):
        id_cmd = require_uuid(request.data.get("idCommande"), "idCommande")
        id_creneau = require_uuid(request.data.get("idCreneauRef"), "idCreneauRef")
        id_zone = require_uuid(request.data.get("idZoneRef"), "idZoneRef")
        existing = Livraison.objects.filter(id_commande_ref=id_cmd).first()
        if existing:
            return Response(LivraisonSerializer(existing).data, status=status.HTTP_200_OK)
        cr = CreneauHoraire.objects.filter(id_creneau=id_creneau).first()
        zone = ZoneLivraison.objects.filter(id_zone=id_zone).first()
        if not cr or not zone:
            raise NotFoundProblem("Créneau ou zone introuvable pour créer la livraison.")
        liv = Livraison.objects.create(
            id_commande_ref=id_cmd,
            reference_commande=str(request.data.get("referenceCommande", "")),
            id_client_ref=request.data.get("idClientRef") or None,
            creneau=cr,
            zone=zone,
            frais_livraison=Decimal(str(request.data.get("fraisLivraison", zone.tarif_fcfa))),
            nom_destinataire=str(request.data.get("nomDestinataire", "Client")),
            tel_destinataire=str(request.data.get("telDestinataire", "")),
            adresse_livraison=str(request.data.get("adresseLivraison", "")),
            repere_livraison=str(request.data.get("repereLivraison", "")),
            nb_articles=int(request.data.get("nbArticles", 0) or 0),
            statut_livraison="DISPONIBLE",
        )
        return Response(LivraisonSerializer(liv).data, status=status.HTTP_201_CREATED)


class InternalLivraisonByCommandeView(APIView):
    """Retourne le suivi public + id_utilisateur_livreur pour Boutique."""

    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Consulter une livraison par commande (interne)",
        description="Retourne le suivi public et l'identifiant utilisateur du livreur pour une commande, à destination du service Boutique.",
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, _request, id_commande: str):
        liv = Livraison.objects.select_related("livreur").filter(id_commande_ref=id_commande).first()
        if not liv:
            raise NotFoundProblem("Aucune livraison créée pour cette commande.")
        payload = _build_public_suivi_payload(liv)
        payload["id_utilisateur_livreur"] = str(liv.livreur.id_utilisateur_ref) if liv.livreur else None
        return Response(payload, status=status.HTTP_200_OK)


class InternalLivraisonStatsView(APIView):
    """Agrégats livraisons en cours & incidents ouverts pour le tableau de bord Admin."""

    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Statistiques de livraison (interne)",
        description="Retourne le nombre de livraisons en cours et d'incidents ouverts pour le tableau de bord administrateur.",
        responses=OpenApiTypes.OBJECT,
    )
    def get(self, _request):
        return Response(
            {
                "livraisons_en_cours": Livraison.objects.filter(statut_livraison__in=("DISPONIBLE", "ASSIGNEE", "EN_COURS")).count(),
                "incidents_ouverts": IncidentLivraison.objects.filter(decision_admin="EN_ANALYSE").count(),
            },
            status=status.HTTP_200_OK,
        )


class InternalLivreurProvisionView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    @safe_extend_schema(
        tags=["Livraison - Services internes"],
        summary="Créer ou mettre à jour un livreur (interne)",
        description="Appelé par le service Auth lors de la création d'un compte livreur : crée ou met à jour son profil dans la zone indiquée (zone par défaut sinon).",
        request=inline_serializer("LivreurProvisionIn", {"idUtilisateur": serializers.UUIDField(), "idZone": serializers.UUIDField(required=False), "nom": serializers.CharField(required=False), "prenom": serializers.CharField(required=False), "telephone": serializers.CharField(required=False), "vehicule": serializers.CharField(required=False, default="Mototaxi"), "plaque": serializers.CharField(required=False)}),
        responses={200: OpenApiTypes.OBJECT, 201: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        uid = require_uuid(request.data.get("idUtilisateur"), "idUtilisateur")
        zone = None
        if raw_z := request.data.get("idZone"):
            zone = ZoneLivraison.objects.filter(id_zone=require_uuid(raw_z, "idZone")).first()
        if not zone:
            zone = ZoneLivraison.objects.filter(active=True).first()
        if not zone:
            zone = ZoneLivraison.objects.create(nom_zone="Zone Défaut Yaoundé", tarif_fcfa=1000)

        livreur, created = Livreur.objects.update_or_create(
            id_utilisateur_ref=uid,
            defaults={
                "zone_principale": zone,
                "nom": str(request.data.get("nom", "")),
                "prenom": str(request.data.get("prenom", "")),
                "telephone": str(request.data.get("telephone", "")),
                "vehicule": str(request.data.get("vehicule", "Mototaxi")),
                "plaque_immatriculation": str(request.data.get("plaque", "")),
                "statut": "ACTIF",
                "disponibilite": True,
            },
        )
        return Response({"id_livreur": str(livreur.id_livreur)}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
