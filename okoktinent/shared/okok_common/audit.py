"""Journal d'audit en ajout seul (R21).

Chaque service declare un modele concret ``JournalAudit(JournalAuditBase)`` et ajoute
``okok_common.audit.AuditEcrituresMiddleware`` (parametre ``AUDIT_MODEL = "app.JournalAudit"``).

Le middleware trace toute ecriture reussie (POST, PUT, PATCH, DELETE, reponse < 400) faite par
un membre du personnel (ADMIN, SUPERVISEUR, FOURNISSEUR, LIVREUR), et les appels internes listes
dans ``AUDIT_INTERNES`` : auteur, role, IP, methode, chemin, statut, corps de la requete (secrets
masques). Une vue peut ajouter l'etat precedent (ex. ancien prix) avec ``noter_avant``.

Immuabilite cote application : une ligne ne peut ni etre modifiee ni supprimee par l'ORM
(save sur une ligne existante, delete, QuerySet.update et QuerySet.delete levent une erreur).
La retention (12 mois) et la protection cote base relevent de l'exploitation.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from django.apps import apps
from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)

METHODES_ECRITURE = {"POST", "PUT", "PATCH", "DELETE"}
ROLES_AUDITES = {"ADMIN", "SUPERVISEUR", "FOURNISSEUR", "LIVREUR"}
TAILLE_MAX_CORPS = 16 * 1024
_SENSIBLE = re.compile(r"(?i)(pass|mdp|motdepasse|otp|pin|code|token|secret|jeton|key|cle)")


class JournalImmuableError(Exception):
    """Tentative de modifier ou supprimer une ligne d'un journal d'audit."""


class JournalImmuableQuerySet(models.QuerySet):
    def update(self, **kwargs: Any) -> int:
        raise JournalImmuableError("Journal d'audit : modification interdite.")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise JournalImmuableError("Journal d'audit : suppression interdite.")


class JournalImmuableMixin(models.Model):
    """A placer en premier parent d'un modele de journal : interdit modification et suppression par l'ORM."""

    objects = JournalImmuableQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise JournalImmuableError("Journal d'audit : modification interdite.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> Any:
        raise JournalImmuableError("Journal d'audit : suppression interdite.")


class JournalAuditBase(JournalImmuableMixin):
    id_audit = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    auteur_ref = models.UUIDField(null=True, blank=True, db_index=True)
    role_auteur = models.CharField(max_length=20)
    action = models.CharField(max_length=80, db_index=True)
    chemin = models.CharField(max_length=255)
    statut_http = models.PositiveSmallIntegerField()
    adresse_ip = models.CharField(max_length=45, blank=True, default="")
    correlation_id = models.CharField(max_length=64, blank=True, default="")
    avant = models.JSONField(default=dict, blank=True)
    donnees = models.JSONField(default=dict, blank=True)
    horodatage = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        abstract = True
        ordering = ["-horodatage"]


def masquer(valeur: Any) -> Any:
    """Remplace les valeurs des cles sensibles (mot de passe, code, jeton...) par ***."""
    if isinstance(valeur, dict):
        return {k: ("***" if _SENSIBLE.search(str(k)) else masquer(v)) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [masquer(v) for v in valeur[:50]]
    return valeur


def noter_avant(request: Any, etat: dict[str, Any]) -> None:
    """Depuis une vue DRF : etat de l'objet avant modification, ajoute a la ligne d'audit."""
    brut = getattr(request, "_request", request)
    brut.audit_avant = {k: (str(v) if not isinstance(v, (int, float, bool, type(None), str)) else v) for k, v in etat.items()}


def _uuid_ou_none(valeur: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(valeur))
    except (TypeError, ValueError):
        return None


class AuditEcrituresMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.internes = [re.compile(p) for p in getattr(settings, "AUDIT_INTERNES", [])]

    def __call__(self, request):
        if request.method not in METHODES_ECRITURE:
            return self.get_response(request)
        corps: Any = {}
        if (request.content_type or "").startswith("application/json"):
            try:
                if int(request.META.get("CONTENT_LENGTH") or 0) <= TAILLE_MAX_CORPS:
                    corps = json.loads(request.body or b"{}")
            except (ValueError, TypeError):
                corps = {}
        response = self.get_response(request)
        try:
            self._journaliser(request, response, corps)
        except Exception:  # l'audit ne doit jamais casser la reponse deja produite
            logger.exception("audit: ecriture du journal impossible pour %s %s", request.method, request.path)
        return response

    def _journaliser(self, request, response, corps: Any) -> None:
        if response.status_code >= 400:
            return
        user = getattr(request, "user", None)
        role = (getattr(user, "role", "") or "").upper() if getattr(user, "is_authenticated", False) else ""
        interne = any(p.search(request.path) for p in self.internes)
        if role not in ROLES_AUDITES and not interne:
            return
        match = getattr(request, "resolver_match", None)
        action = f"{request.method} {match.url_name if match and match.url_name else request.path}"
        cible = {k: str(v) for k, v in (match.kwargs.items() if match else [])}
        apps.get_model(settings.AUDIT_MODEL).objects.create(
            auteur_ref=_uuid_ou_none(getattr(user, "id", None)) if role else None,
            role_auteur=role or "SERVICE",
            action=action[:80],
            chemin=request.path[:255],
            statut_http=response.status_code,
            adresse_ip=(request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", ""))[:45],
            correlation_id=str(getattr(request, "correlation_id", ""))[:64],
            avant=getattr(request, "audit_avant", {}),
            donnees={"cible": cible, "corps": masquer(corps) if isinstance(corps, (dict, list)) else {}},
        )
