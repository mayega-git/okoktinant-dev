"""RBAC and internal service-to-service permission classes."""
from __future__ import annotations

import hmac
import os
from rest_framework.permissions import BasePermission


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
    """Authenticate /internal/* requests via X-Internal-Service-Token."""

    def has_permission(self, request, view) -> bool:
        expected = os.environ.get("INTERNAL_SERVICE_TOKEN", "")
        provided = request.headers.get("X-Internal-Service-Token", "")
        if not expected or not provided:
            return False
        return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))
