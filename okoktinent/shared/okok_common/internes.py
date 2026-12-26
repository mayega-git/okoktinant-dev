"""Identite des appels internes entre services (R43) : un jeton par service.

Chaque service (et la passerelle nginx) a son propre jeton ``INTERNAL_TOKEN``, qu'il envoie dans
``X-Internal-Service-Token``. Le service appele ne connait que les empreintes SHA-256 des jetons
(``INTERNAL_TOKENS_ACCEPTES = "auth:<sha256>,boutique:<sha256>,..."``) : un service compromis ne
revele donc pas les jetons des autres et ne peut pas se faire passer pour eux.

Transition : tant que ``INTERNAL_TOKENS_ACCEPTES`` est vide, l'ancien jeton commun
``INTERNAL_SERVICE_TOKEN`` reste accepte (appelant ``commun``) ; ``INTERNAL_TOKEN`` vide, c'est lui
qui est envoye. Les restrictions par appelant ne s'appliquent qu'une fois les jetons separes.
"""
from __future__ import annotations

import hashlib
import hmac
import os

COMMUN = "commun"


def jeton_sortant() -> str:
    return os.environ.get("INTERNAL_TOKEN", "") or os.environ.get("INTERNAL_SERVICE_TOKEN", "")


def empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def _acceptes() -> dict[str, str]:
    brut = os.environ.get("INTERNAL_TOKENS_ACCEPTES", "")
    acceptes: dict[str, str] = {}
    for paire in brut.split(","):
        nom, _, h = paire.strip().partition(":")
        if nom and len(h) == 64:
            acceptes[nom.strip()] = h.strip().lower()
    return acceptes


def appelant(jeton_fourni: str) -> str | None:
    """Nom du service a qui appartient ce jeton, ``commun`` en transition, None si inconnu."""
    if not jeton_fourni:
        return None
    acceptes = _acceptes()
    if acceptes:
        h = empreinte(jeton_fourni)
        trouve = None
        for nom, attendu in acceptes.items():
            if hmac.compare_digest(h, attendu):
                trouve = nom
        return trouve
    commun = os.environ.get("INTERNAL_SERVICE_TOKEN", "")
    if commun and hmac.compare_digest(commun.encode("utf-8"), jeton_fourni.encode("utf-8")):
        return COMMUN
    return None


def jetons_separes_actifs() -> bool:
    return bool(_acceptes())
