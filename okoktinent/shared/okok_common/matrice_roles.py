"""R06 : matrice des roles. Parcourt toutes les routes d'un service et verifie le refus par defaut.

- chaque vue DRF declare ses permissions (permission_classes propre a la vue ou get_permissions) ;
- toute route /internal/ exige le jeton d'un service (IsInternalService ou derive) ;
- aucune route d'administration (/admin/) n'est ouverte a tous (AllowAny).
"""
from __future__ import annotations

from typing import Any, Iterator

from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from .permissions import IsInternalService


def _routes(motifs: list[Any], prefixe: str = "") -> Iterator[tuple[str, Any]]:
    for motif in motifs:
        if isinstance(motif, URLResolver):
            yield from _routes(motif.url_patterns, prefixe + str(motif.pattern))
        elif isinstance(motif, URLPattern):
            yield prefixe + str(motif.pattern), motif.callback


def _classe_vue(callback: Any) -> type[APIView] | None:
    cls = getattr(callback, "view_class", None) or getattr(callback, "cls", None)
    return cls if isinstance(cls, type) and issubclass(cls, APIView) else None


def _declare_ses_permissions(cls: type[APIView]) -> bool:
    for base in cls.__mro__:
        if base is APIView:
            return False
        if "permission_classes" in base.__dict__ or "get_permissions" in base.__dict__:
            return True
    return False


def matrice() -> list[dict[str, Any]]:
    """Une ligne par route DRF : chemin, vue, permissions declarees."""
    lignes = []
    for chemin, callback in _routes(get_resolver().url_patterns):
        cls = _classe_vue(callback)
        if cls is None:
            continue
        lignes.append({
            "chemin": "/" + chemin,
            "vue": cls.__name__,
            "declare": _declare_ses_permissions(cls),
            "permissions": list(cls.__dict__.get("permission_classes", getattr(cls, "permission_classes", []))),
            "dynamique": any("get_permissions" in b.__dict__ for b in cls.__mro__ if b is not APIView),
        })
    return lignes


def ecarts() -> list[str]:
    problemes = []
    for ligne in matrice():
        if ligne["chemin"].startswith(("/api/schema", "/api/docs", "/schema", "/docs")):
            continue  # documentation OpenAPI (drf-spectacular), publique par choix
        perms = ligne["permissions"]
        if not ligne["declare"]:
            problemes.append(f"{ligne['chemin']} ({ligne['vue']}) : aucune permission declaree")
            continue
        if ligne["dynamique"]:
            continue
        if ligne["chemin"].startswith("/internal/") and not any(
            isinstance(p, type) and issubclass(p, IsInternalService) for p in perms
        ):
            problemes.append(f"{ligne['chemin']} ({ligne['vue']}) : route interne sans jeton de service")
        if "/admin/" in ligne["chemin"] and any(p is AllowAny for p in perms):
            problemes.append(f"{ligne['chemin']} ({ligne['vue']}) : route d'administration ouverte a tous")
    return problemes
