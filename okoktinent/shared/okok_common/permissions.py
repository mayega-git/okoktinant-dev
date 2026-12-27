"""RBAC and internal service-to-service permission classes."""
from __future__ import annotations

from rest_framework.permissions import BasePermission

from .internes import COMMUN, appelant


class RefusParDefaut(BasePermission):
    """R06 : permission par defaut de DRF. Une vue qui n'a pas declare ses permissions refuse tout appel."""

    message = "Accès refusé."

    def has_permission(self, request, view) -> bool:
        return False


class HasRole(BasePermission):
    """Require authenticated user whose JWT role matches view.allowed_roles."""

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not getattr(user, "is_authenticated", False):
            return False
        allowed = {r.upper() for r in getattr(view, "allowed_roles", ())}
        return getattr(user, "role", "").upper() in allowed


def require_roles(*roles: str) -> type[BasePermission]:
    """Build a DRF permission class enforcing allowed RBAC roles."""
    allowed = {r.upper() for r in roles}

    class _RolePerm(BasePermission):
        def has_permission(self, request, view) -> bool:
            user = getattr(request, "user", None)
            if not user or not getattr(user, "is_authenticated", False):
                return False
            return getattr(user, "role", "").upper() in allowed

    return _RolePerm


class IsInternalService(BasePermission):
    """Authentifie /internal/* par X-Internal-Service-Token : jeton propre a chaque service (R43).

    Le nom de l'appelant est garde dans ``request.internal_caller`` (journal d'audit, restrictions).
    """

    def has_permission(self, request, view) -> bool:
        nom = appelant(request.headers.get("X-Internal-Service-Token", ""))
        if not nom:
            return False
        request.internal_caller = nom
        brut = getattr(request, "_request", None)
        if brut is not None:
            brut.internal_caller = nom
        return True


def internal_from(*services: str) -> type[BasePermission]:
    """Route interne reservee a certains appelants (moindre privilege). En transition (jeton commun), tout appel interne valide passe."""
    autorises = set(services)

    class _InternalFrom(IsInternalService):
        def has_permission(self, request, view) -> bool:
            if not super().has_permission(request, view):
                return False
            return request.internal_caller == COMMUN or request.internal_caller in autorises

    _InternalFrom.__name__ = f"InternalFrom_{'_'.join(sorted(autorises))}"
    return _InternalFrom
