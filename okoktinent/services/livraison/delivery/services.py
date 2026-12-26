"""Business services for Livraison (ENF-03 exclusive race, R-01 reservation_creneau, PIN + 60C hot chain)."""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.db.models import F
from django.utils import timezone
from okok_common.events import call_internal_service, publish_domain_event
from okok_common.exceptions import (
    ConflictProblem,
    ForbiddenProblem,
    NotFoundProblem,
    TooManyRequestsProblem,
    UnprocessableProblem,
)

from .models import (
    CreneauHoraire,
    EvenementOutbox,
    IncidentLivraison,
    Livraison,
    Livreur,
    PositionGps,
    ReservationCreneau,
)

logger = logging.getLogger("okok.livraison")


def _persist_failed_pin(id_livraison: Any) -> int:
    """Commit PIN attempt increment in its own transaction so UnprocessableProblem does not roll it back."""
    with transaction.atomic():
        locked = Livraison.objects.select_for_update().get(id_livraison=id_livraison)
        locked.tentatives_pin += 1
        locked.save(update_fields=["tentatives_pin"])
        return locked.tentatives_pin


def _persist_hot_chain_incident(id_livraison: Any, scelle_intact: bool, temp_c: Decimal) -> IncidentLivraison:
    """Commit cold-chain / seal breach incident before rejecting completion (UC-26/UC-27)."""
    with transaction.atomic():
        locked = Livraison.objects.select_for_update().get(id_livraison=id_livraison)
        inc = IncidentLivraison.objects.create(
            livraison=locked,
            type_incident="NON_CONFORMITE_CHAINE_CHAUD",
            description=f"Scellé={scelle_intact}, Temp={temp_c}C (<60C).",
            repas_isole=True,
        )
        locked.statut_livraison = "INCIDENT"
        locked.integrite_scelle = scelle_intact
        locked.temp_arrivee_c = temp_c
        locked.save(update_fields=["statut_livraison", "integrite_scelle", "temp_arrivee_c"])
        EvenementOutbox.objects.create(
            type_evenement="INCIDENT_LIVRAISON",
            charge_json={"id_livraison": str(locked.id_livraison), "id_incident": str(inc.id_incident)},
        )
        return inc


def _maintenant_local() -> datetime:
    return timezone.localtime(timezone.now())


def creneau_ferme_a_la_commande(creneau: CreneauHoraire, maintenant: datetime | None = None) -> bool:
    """R39 : heure limite verifiee avec l'heure du serveur (fuseau TIME_ZONE).

    - creneau a date precise : ferme si cette date est passee, ou si c'est aujourd'hui et l'heure limite est passee ;
    - creneau recurrent : ferme pour aujourd'hui une fois l'heure limite passee (les autres jours restent ouverts).
    Heure limite = debut du creneau moins CRENEAU_DELAI_COMMANDE_MIN minutes.
    """
    local = timezone.localtime(maintenant) if maintenant else _maintenant_local()
    aujourdhui = local.date()
    if creneau.date_specifique:
        if creneau.date_specifique < aujourdhui:
            return True
        if creneau.date_specifique > aujourdhui:
            return False
    elif creneau.jour_semaine is None or creneau.jour_semaine != aujourdhui.weekday():
        return False
    delai = timedelta(minutes=int(getattr(settings, "CRENEAU_DELAI_COMMANDE_MIN", 0)))
    limite = timezone.make_aware(datetime.combine(aujourdhui, creneau.heure_debut), local.tzinfo) - delai
    return local >= limite


class LivraisonService:
    @staticmethod
    def ensure_no_slot_overlap(*, jour_semaine: int | None, date_specifique: Any, heure_debut, heure_fin, exclude_id=None) -> None:
        if heure_fin <= heure_debut:
            raise UnprocessableProblem("L'heure de fin doit être strictement supérieure à l'heure de début.")
        if jour_semaine is not None and not (0 <= int(jour_semaine) <= 6):
            raise UnprocessableProblem("jourSemaine doit être compris entre 0 (lundi) et 6 (dimanche).")

        qs = CreneauHoraire.objects.filter(statut_creneau="ACTIF", heure_debut__lt=heure_fin, heure_fin__gt=heure_debut)
        if exclude_id:
            qs = qs.exclude(id_creneau=exclude_id)

        if date_specifique is not None:
            parsed_d = date.fromisoformat(str(date_specifique)) if not isinstance(date_specifique, date) else date_specifique
            qs = qs.filter(models.Q(date_specifique=parsed_d) | models.Q(jour_semaine=parsed_d.weekday(), date_specifique__isnull=True))
        elif jour_semaine is not None:
            matching_recurring = qs.filter(jour_semaine=int(jour_semaine), date_specifique__isnull=True).exists()
            if matching_recurring:
                raise ConflictProblem("Chevauchement détecté avec un créneau récurrent actif (EF-11).")
            # Also check specific-date slots falling on that weekday
            for slot in qs.filter(date_specifique__isnull=False):
                if slot.date_specifique.weekday() == int(jour_semaine):
                    raise ConflictProblem("Chevauchement détecté avec un créneau daté actif (EF-11).")
            return
        if qs.exists():
            raise ConflictProblem("Chevauchement détecté avec un créneau actif existant (EF-11).")

    @staticmethod
    def _reclaim_expired_reservations(id_creneau: Any) -> None:
        now = timezone.now()
        expired = list(
            ReservationCreneau.objects.select_for_update()
            .filter(creneau_id=id_creneau, statut_reservation="RESERVEE", expire_a__lt=now)
        )
        if not expired:
            return
        ReservationCreneau.objects.filter(id_reservation__in=[r.id_reservation for r in expired]).update(statut_reservation="EXPIREE")
        CreneauHoraire.objects.filter(id_creneau=id_creneau, reservations_actuelles__gte=len(expired)).update(
            reservations_actuelles=F("reservations_actuelles") - len(expired)
        )

    @staticmethod
    @transaction.atomic
    def reserve_creneau(*, id_creneau: str, id_commande: str, ttl_min: int = 15) -> tuple[ReservationCreneau, bool]:
        if ttl_min <= 0 or ttl_min > 120:
            raise UnprocessableProblem("ttlMin doit être compris entre 1 et 120 minutes.")

        existing = ReservationCreneau.objects.select_for_update().filter(id_commande_ref=id_commande).first()
        if existing:
            if str(existing.creneau_id) == str(id_creneau) and existing.statut_reservation in ("RESERVEE", "CONFIRMEE"):
                return existing, False
            raise ConflictProblem("Cette commande possède déjà une réservation sur un autre créneau.")

        creneau = CreneauHoraire.objects.select_for_update().filter(id_creneau=id_creneau, statut_creneau="ACTIF").first()
        if not creneau:
            raise ConflictProblem("Créneau inexistant ou désactivé.")
        if creneau_ferme_a_la_commande(creneau):
            raise ConflictProblem("Heure limite de commande dépassée pour ce créneau.")

        LivraisonService._reclaim_expired_reservations(creneau.id_creneau)

        updated = CreneauHoraire.objects.filter(
            id_creneau=id_creneau,
            statut_creneau="ACTIF",
            reservations_actuelles__lt=F("capacite_max"),
        ).update(reservations_actuelles=F("reservations_actuelles") + 1)
        if not updated:
            raise ConflictProblem("Capacité maximale du créneau atteinte.")

        try:
            res = ReservationCreneau.objects.create(
                creneau=creneau,
                id_commande_ref=id_commande,
                statut_reservation="RESERVEE",
                expire_a=timezone.now() + timedelta(minutes=ttl_min),
            )
        except IntegrityError as exc:
            raise ConflictProblem("Réservation déjà enregistrée pour cette commande.") from exc
        return res, True

    @staticmethod
    @transaction.atomic
    def confirm_reservation(*, id_commande: str) -> ReservationCreneau | None:
        """Rend definitive la reservation d'une commande payee : elle n'expire plus apres le TTL.

        Si la place a deja ete rendue (TTL depasse avant la confirmation du paiement), elle est
        reprise meme au-dela de la capacite : le client a paye, on ne peut pas lui refuser son creneau.
        """
        res = ReservationCreneau.objects.select_for_update().filter(id_commande_ref=id_commande).first()
        if not res:
            return None
        if res.statut_reservation == "CONFIRMEE":
            return res
        if res.statut_reservation in ("EXPIREE", "LIBEREE"):
            CreneauHoraire.objects.filter(id_creneau=res.creneau_id).update(
                reservations_actuelles=F("reservations_actuelles") + 1
            )
            creneau = CreneauHoraire.objects.get(id_creneau=res.creneau_id)
            if creneau.reservations_actuelles > creneau.capacite_max:
                logger.warning(
                    "Creneau %s en surcapacite (%s/%s) apres confirmation tardive de la commande %s",
                    creneau.id_creneau, creneau.reservations_actuelles, creneau.capacite_max, id_commande,
                )
        res.statut_reservation = "CONFIRMEE"
        res.save(update_fields=["statut_reservation"])
        return res

    @staticmethod
    @transaction.atomic
    def release_reservation(*, id_commande: str) -> None:
        res = (
            ReservationCreneau.objects.select_for_update()
            .select_related("creneau")
            .filter(id_commande_ref=id_commande, statut_reservation__in=("RESERVEE", "CONFIRMEE"))
            .first()
        )
        if not res:
            return
        res.statut_reservation = "LIBEREE"
        res.save(update_fields=["statut_reservation"])
        CreneauHoraire.objects.filter(id_creneau=res.creneau_id, reservations_actuelles__gt=0).update(
            reservations_actuelles=F("reservations_actuelles") - 1
        )

    @staticmethod
    @transaction.atomic
    def accept_delivery(*, id_livraison: str, id_utilisateur_livreur: str) -> Livraison:
        # Lock Livreur row first so concurrent accepts by the SAME driver serialize cleanly (ENF-03)
        livreur = Livreur.objects.select_for_update().filter(id_utilisateur_ref=id_utilisateur_livreur).first()
        if not livreur or livreur.statut != "ACTIF" or not livreur.disponibilite:
            raise ForbiddenProblem("Livreur suspendu ou indisponible.")

        has_active = Livraison.objects.filter(
            livreur=livreur,
            statut_livraison__in=["ASSIGNEE", "EN_COURS", "INCIDENT"],
        ).exists()
        if has_active:
            raise ConflictProblem("Une seule course active autorisée par livreur (ENF-03).")

        target = Livraison.objects.filter(id_livraison=id_livraison).first()
        if not target:
            raise NotFoundProblem("Livraison introuvable.")

        updated = Livraison.objects.filter(
            id_livraison=id_livraison,
            statut_livraison="DISPONIBLE",
            livreur__isnull=True,
        ).update(
            livreur=livreur,
            statut_livraison="ASSIGNEE",
            version=F("version") + 1,
        )
        if not updated:
            raise ConflictProblem("Cette course a déjà été acceptée ou annulée.")

        liv = Livraison.objects.get(id_livraison=id_livraison)
        EvenementOutbox.objects.create(
            type_evenement="COURSE_ASSIGNEE",
            charge_json={"id_livraison": str(liv.id_livraison), "id_livreur": str(livreur.id_livreur)},
        )
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"liv-assign:{liv.id_livraison}",
                "code_evenement": "COURSE_ASSIGNEE",
                "id_utilisateur_ref": str(liv.id_client_ref or ""),
                "canal": "SMS",
                "contact_destinataire": liv.tel_destinataire or "client",
                "langue": "fr",
                "variables": {"reference": liv.reference_commande, "livreur": livreur.nom},
            },
        )
        return liv

    @staticmethod
    @transaction.atomic
    def record_gps(*, liv: Livraison, id_utilisateur_livreur: str, lat: Decimal, lon: Decimal, correlation_id: str = "") -> PositionGps:
        if not (Decimal("-90") <= lat <= Decimal("90")) or not (Decimal("-180") <= lon <= Decimal("180")):
            raise UnprocessableProblem("Coordonnées GPS hors bornes (latitude [-90,90], longitude [-180,180]).")
        locked = Livraison.objects.select_for_update(of=("self",)).select_related("livreur").get(id_livraison=liv.id_livraison)
        if not locked.livreur or str(locked.livreur.id_utilisateur_ref) != str(id_utilisateur_livreur):
            raise ForbiddenProblem("Course non assignée à ce livreur.")
        if locked.statut_livraison not in ("ASSIGNEE", "EN_COURS"):
            raise ConflictProblem("Course inactive.")

        became_in_progress = False
        if locked.statut_livraison == "ASSIGNEE":
            locked.statut_livraison = "EN_COURS"
            locked.heure_prise_en_charge = timezone.localtime().time()
            locked.save(update_fields=["statut_livraison", "heure_prise_en_charge"])
            became_in_progress = True

        pos = PositionGps.objects.create(livraison=locked, latitude=lat, longitude=lon)
        rc = getattr(settings, "OKOK_REDIS_CACHE", None)
        if rc is not None:
            try:
                rc.setex(f"gps:livraison:{locked.id_livraison}", 30, json.dumps({"lat": str(lat), "lon": str(lon)}))
            except Exception:
                pass
        if became_in_progress:
            call_internal_service(
                f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{locked.id_commande_ref}/status",
                method="POST",
                payload={"statut": "EN_LIVRAISON"},
                correlation_id=correlation_id,
            )
        return pos

    @staticmethod
    def finish_delivery(*, liv: Livraison, id_utilisateur_livreur: str, code_pin: str, scelle_intact: bool, temp_c: Decimal, correlation_id: str = "") -> Livraison:
        if not liv.livreur or str(liv.livreur.id_utilisateur_ref) != str(id_utilisateur_livreur):
            raise ForbiddenProblem("Course non assignée à ce livreur.")
        if liv.statut_livraison not in ("ASSIGNEE", "EN_COURS"):
            raise ConflictProblem(f"Clôture impossible au statut {liv.statut_livraison}.")
        if liv.tentatives_pin >= 5:
            raise TooManyRequestsProblem("Nombre maximal d'essais PIN (5) atteint.", retry_after=900)

        code_http, _ = call_internal_service(
            f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{liv.id_commande_ref}/verify-pin",
            method="POST",
            payload={"codePin": code_pin},
            correlation_id=correlation_id,
        )
        if code_http != 200:
            attempts = _persist_failed_pin(liv.id_livraison)
            if attempts >= 5:
                raise TooManyRequestsProblem("Nombre maximal d'essais PIN (5) atteint.", retry_after=900)
            raise UnprocessableProblem(f"Code PIN de remise invalide ({5 - attempts} essai(s) restant(s)).")

        if not scelle_intact or temp_c < Decimal("60.0"):
            _persist_hot_chain_incident(liv.id_livraison, scelle_intact, temp_c)
            call_internal_service(
                f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{liv.id_commande_ref}/status",
                method="POST",
                payload={"statut": "ECHEC_LIVRAISON"},
                correlation_id=correlation_id,
            )
            call_internal_service(
                f"{settings.PAIEMENT_INTERNAL_URL}/paiements/refund",
                method="POST",
                payload={"idCommande": str(liv.id_commande_ref), "motif": f"Chaîne du chaud non conforme ({temp_c}C, scellé={scelle_intact})"},
                correlation_id=correlation_id,
            )
            publish_domain_event(
                "events:notification",
                {
                    "id_evenement_source": f"liv-hotfail:{liv.id_livraison}",
                    "code_evenement": "INCIDENT_LIVRAISON",
                    "id_utilisateur_ref": str(liv.id_client_ref or ""),
                    "canal": "IN_APP",
                    "contact_destinataire": "admin",
                    "langue": "fr",
                    "variables": {"reference": liv.reference_commande, "motif": f"Temp={temp_c}C / Scellé={scelle_intact}"},
                },
            )
            raise UnprocessableProblem("Non-conformité chaîne du chaud ou scellé rompu : repas isolé (UC-26/UC-27).")

        with transaction.atomic():
            locked = Livraison.objects.select_for_update().get(id_livraison=liv.id_livraison)
            if locked.statut_livraison not in ("ASSIGNEE", "EN_COURS"):
                raise ConflictProblem(f"Clôture impossible au statut {locked.statut_livraison}.")
            locked.statut_livraison = "LIVREE"
            locked.integrite_scelle = True
            locked.temp_arrivee_c = temp_c
            locked.code_remise_valide = True
            locked.heure_remise = timezone.localtime().time()
            locked.save()
            EvenementOutbox.objects.create(
                type_evenement="LIVRAISON_TERMINEE",
                charge_json={"id_livraison": str(locked.id_livraison), "id_commande_ref": str(locked.id_commande_ref)},
            )

        call_internal_service(
            f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{liv.id_commande_ref}/status",
            method="POST",
            payload={"statut": "LIVREE"},
            correlation_id=correlation_id,
        )
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"liv-done:{liv.id_livraison}",
                "code_evenement": "LIVRAISON_TERMINEE",
                "id_utilisateur_ref": str(liv.id_client_ref or ""),
                "canal": "SMS",
                "contact_destinataire": liv.tel_destinataire or "client",
                "langue": "fr",
                "variables": {"reference": liv.reference_commande},
            },
        )
        return locked

    @staticmethod
    @transaction.atomic
    def cancel_delivery(*, id_livraison: str, actor_id: str, actor_role: str, motif: str, correlation_id: str = "") -> Livraison:
        if not motif.strip():
            raise UnprocessableProblem("Motif d'annulation requis (UC-18).")
        liv = Livraison.objects.select_for_update(of=("self",)).select_related("livreur").filter(id_livraison=id_livraison).first()
        if not liv:
            raise NotFoundProblem("Livraison introuvable.")
        if actor_role.upper() != "ADMIN":
            if not liv.livreur or str(liv.livreur.id_utilisateur_ref) != str(actor_id):
                raise ForbiddenProblem("Seul le livreur assigné ou un administrateur peut annuler cette course.")
        if liv.statut_livraison in ("LIVREE", "ANNULEE"):
            raise ConflictProblem(f"Course non annulable au statut {liv.statut_livraison}.")

        liv.statut_livraison = "ANNULEE"
        liv.livreur = None
        liv.save(update_fields=["statut_livraison", "livreur"])
        LivraisonService.release_reservation(id_commande=str(liv.id_commande_ref))

        call_internal_service(
            f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{liv.id_commande_ref}/status",
            method="POST",
            payload={"statut": "ECHEC_LIVRAISON"},
            correlation_id=correlation_id,
        )
        call_internal_service(
            f"{settings.PAIEMENT_INTERNAL_URL}/paiements/refund",
            method="POST",
            payload={"idCommande": str(liv.id_commande_ref), "motif": motif},
            correlation_id=correlation_id,
        )
        EvenementOutbox.objects.create(
            type_evenement="LIVRAISON_ANNULEE",
            charge_json={"id_livraison": str(liv.id_livraison), "motif": motif},
        )
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"liv-cancel:{liv.id_livraison}",
                "code_evenement": "LIVRAISON_ANNULEE",
                "id_utilisateur_ref": str(liv.id_client_ref or ""),
                "canal": "SMS",
                "contact_destinataire": liv.tel_destinataire or "client",
                "langue": "fr",
                "variables": {"reference": liv.reference_commande, "motif": motif},
            },
        )
        return liv
