"""Lecture du journal d'audit (R21), reservee aux administrateurs. Aucune route d'ecriture."""
from __future__ import annotations

from typing import Any

from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers
from rest_framework.views import APIView

from .audit import _uuid_ou_none
from .openapi import safe_extend_schema
from .pagination import paginate_queryset_response
from .permissions import require_roles


def vue_journal_audit(modele: Any, *, tag: str, service: str) -> type[APIView]:
    class JournalAuditSerializer(serializers.ModelSerializer):
        class Meta:
            model = modele
            ref_name = f"JournalAudit{service.capitalize()}"
            fields = [
                "id_audit", "horodatage", "auteur_ref", "role_auteur", "action", "chemin",
                "statut_http", "adresse_ip", "correlation_id", "avant", "donnees",
            ]

    class JournalAuditView(APIView):
        permission_classes = [require_roles("ADMIN")]

        @safe_extend_schema(
            tags=[tag],
            summary="Consulter le journal d'audit",
            description=f"Liste paginée, du plus récent au plus ancien, des écritures faites par le personnel dans le service {service} "
            "(auteur, rôle, adresse IP, action, état précédent et données envoyées, secrets masqués). "
            "Le journal est en ajout seul : aucune ligne ne peut être modifiée ni supprimée. Réservé aux administrateurs.",
            parameters=[
                OpenApiParameter("auteur", str, OpenApiParameter.QUERY, required=False, description="Identifiant de l'auteur."),
                OpenApiParameter("action", str, OpenApiParameter.QUERY, required=False, description="Texte contenu dans l'action."),
                OpenApiParameter("depuis", str, OpenApiParameter.QUERY, required=False, description="Date ISO 8601 de début."),
            ],
            responses={200: JournalAuditSerializer(many=True)},
        )
        def get(self, request):
            qs = modele.objects.order_by("-horodatage")
            auteur = _uuid_ou_none(request.query_params.get("auteur"))
            if auteur:
                qs = qs.filter(auteur_ref=auteur)
            action = (request.query_params.get("action") or "").strip()
            if action:
                qs = qs.filter(action__icontains=action)
            depuis = parse_datetime(request.query_params.get("depuis") or "")
            if depuis:
                qs = qs.filter(horodatage__gte=depuis)
            return paginate_queryset_response(qs, request, JournalAuditSerializer)

    JournalAuditView.__name__ = "JournalAuditView"
    return JournalAuditView
