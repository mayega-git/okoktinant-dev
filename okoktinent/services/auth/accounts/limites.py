"""Limitation des essais (R02) : connexion, code OTP, mot de passe.

Chaque cle (ex. ``login:tel:+237...``, ``login:ip:1.2.3.4``) compte ses echecs. Au seuil, elle est
bloquee ; chaque nouveau blocage double la duree (15 min, 30 min, 1 h... plafonnee a 24 h).
Les compteurs sont en base pour etre partages entre les processus.
Un numero inconnu est traite comme un numero existant : la reponse ne revele pas si un compte existe (R31).
"""
from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from okok_common.exceptions import TooManyRequestsProblem

from .models import LimiteEssais

DUREE_MAX = timedelta(hours=24)
# Sans echec pendant ce delai, le compteur repart de zero ; sans blocage pendant 24 h, le niveau aussi.
OUBLI_ECHECS = timedelta(hours=1)
OUBLI_NIVEAU = timedelta(hours=24)


def _minutes(secondes: int) -> int:
    return max(1, (secondes + 59) // 60)


def _refuser(bloque_jusqua, message: str) -> None:
    reste = int((bloque_jusqua - timezone.now()).total_seconds())
    raise TooManyRequestsProblem(f"{message} Réessayez dans {_minutes(reste)} minute(s).", retry_after=max(reste, 1))


def verifier(*cles: str, message: str) -> None:
    """Refuse (429) si l'une des cles est bloquee."""
    now = timezone.now()
    for lim in LimiteEssais.objects.filter(cle__in=cles, bloque_jusqua__gt=now):
        _refuser(lim.bloque_jusqua, message)


def enregistrer_echec(cle: str, *, seuil: int, base: timedelta = timedelta(minutes=15)) -> LimiteEssais | None:
    """Compte un echec. Renvoie la limite si la cle vient d'etre bloquee, sinon None."""
    now = timezone.now()
    with transaction.atomic():
        lim, _ = LimiteEssais.objects.select_for_update().get_or_create(cle=cle)
        if lim.date_dernier_echec and now - lim.date_dernier_echec > OUBLI_ECHECS:
            lim.nb_echecs = 0
        if lim.bloque_jusqua and now - lim.bloque_jusqua > OUBLI_NIVEAU:
            lim.niveau = 0
        lim.nb_echecs += 1
        lim.date_dernier_echec = now
        bloque = False
        if lim.nb_echecs >= seuil:
            lim.niveau += 1
            lim.bloque_jusqua = now + min(base * (2 ** (lim.niveau - 1)), DUREE_MAX)
            lim.nb_echecs = 0
            bloque = True
        lim.save()
    return lim if bloque else None


def echec(cle: str, *, seuil: int, message: str, base: timedelta = timedelta(minutes=15)) -> None:
    """Compte un echec et refuse (429) si la cle vient d'etre bloquee."""
    lim = enregistrer_echec(cle, seuil=seuil, base=base)
    if lim:
        _refuser(lim.bloque_jusqua, message)


def reussite(*cles: str) -> None:
    """Remet les compteurs a zero apres un succes."""
    LimiteEssais.objects.filter(cle__in=cles).delete()
