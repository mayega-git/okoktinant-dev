"""Suivi visiteur par lien secret (R32) : Paiement et Livraison font verifier le jeton par Boutique."""
from __future__ import annotations

from django.conf import settings

from .events import call_internal_service

ENTETE = "X-Suivi-Token"


def jeton_de_la_requete(request) -> str:
    return (request.headers.get(ENTETE) or "").strip()


def jeton_suivi_valide(id_commande: str, jeton: str, *, correlation_id: str = "") -> bool:
    """Vrai si ``jeton`` est le jeton de suivi de la commande. Faux si Boutique ne repond pas (refus par defaut)."""
    if not jeton or not id_commande:
        return False
    code, data = call_internal_service(
        f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{id_commande}/verifier-suivi",
        method="POST",
        payload={"jeton": jeton},
        correlation_id=correlation_id,
    )
    return code == 200 and data.get("valide") is True
