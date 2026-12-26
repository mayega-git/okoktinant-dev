"""Business logic for Paiement (Idempotency, HMAC MoMo/OM webhooks, Ledger, Refunds)."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from okok_common.events import call_internal_service, publish_domain_event
from okok_common.exceptions import (
    ConflictProblem,
    ForbiddenProblem,
    NotFoundProblem,
    ServiceUnavailableProblem,
    UnauthorizedProblem,
    UnprocessableProblem,
)

from .adapters import get_adapter
from .models import EcritureComptable, EvenementOutbox, Paiement, Remboursement

ALLOWED_OPERATORS = {"MTN_MOMO", "ORANGE_MONEY", "SANDBOX", "ESPECES"}


def _next_ledger_ref() -> str:
    return f"EC-{secrets.token_hex(5).upper()}"


def _webhook_secret(operateur: str) -> str:
    op = operateur.upper()
    env_key = {
        "MTN_MOMO": "MOMO_WEBHOOK_SECRET",
        "ORANGE_MONEY": "OM_WEBHOOK_SECRET",
    }.get(op, "SANDBOX_WEBHOOK_SECRET")
    val = os.environ.get(env_key, "")
    if val:
        return val
    if os.environ.get("DJANGO_ENV", "development").lower() == "production":
        raise ImproperlyConfigured(f"{env_key} requis en production.")
    return {
        "MTN_MOMO": "dev_momo_hmac",
        "ORANGE_MONEY": "dev_om_hmac",
    }.get(op, "dev_sandbox_hmac")


def _verifier_livreur_assigne(p: Paiement, id_livreur: str, correlation_id: str) -> None:
    """Seul le livreur assigne a la livraison de la commande encaisse ses especes (refus par defaut)."""
    code_http, liv = call_internal_service(
        f"{settings.LIVRAISON_INTERNAL_URL}/livraisons/by-commande/{p.id_commande_ref}",
        method="GET",
        correlation_id=correlation_id,
    )
    if code_http == 404:
        raise ForbiddenProblem("Aucune livraison ne vous est assignée pour cette commande.")
    if code_http != 200:
        raise ServiceUnavailableProblem("Vérification de la livraison impossible pour le moment, réessayez.")
    if not id_livreur or str(liv.get("id_utilisateur_livreur") or "") != str(id_livreur):
        raise ForbiddenProblem("Cette livraison est assignée à un autre livreur.")
    if str(liv.get("statut_livraison") or "").upper() == "ANNULEE":
        raise ConflictProblem("Livraison annulée : aucun encaissement possible.")


class PaiementService:
    @staticmethod
    @transaction.atomic
    def initiate_payment(
        *,
        idemp_key: str,
        id_commande: str,
        id_client_ref: str | None,
        montant_fcfa: Decimal,
        operateur: str,
        tel_payeur: str,
        correlation_id: str = "",
    ) -> tuple[Paiement, bool]:
        if Paiement.objects.filter(cle_idempotence=idemp_key).exists():
            raise ConflictProblem("Paiement déjà initié pour cette Idempotency-Key.")
        if not montant_fcfa.is_finite() or montant_fcfa <= 0:
            raise UnprocessableProblem("Le montant doit être un nombre fini strictement positif.")

        op = operateur.strip().upper()
        # CASH a ete publie dans une ancienne version du Swagger : meme sens qu'ESPECES.
        if op == "CASH":
            op = "ESPECES"
        if op not in ALLOWED_OPERATORS:
            raise UnprocessableProblem("Opérateur invalide (MTN_MOMO, ORANGE_MONEY, SANDBOX, ESPECES).")

        # Server-authoritative check against Boutique order when reachable
        code_http, info = call_internal_service(
            f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{id_commande}/payment-info",
            method="GET",
            correlation_id=correlation_id,
        )
        if code_http == 404:
            raise NotFoundProblem("Commande introuvable pour ce paiement.")
        if code_http == 200:
            statut_cmd = info.get("statutCommande")
            # Nouvel essai en especes apres une reponse perdue : Boutique a deja confirme la commande
            # mais aucun paiement n'a ete enregistre ici (transaction annulee).
            reprise_especes = (
                op == "ESPECES"
                and statut_cmd == "CONFIRMEE"
                and not Paiement.objects.filter(id_commande_ref=id_commande).exists()
            )
            if statut_cmd != "EN_ATTENTE_PAIEMENT" and not reprise_especes:
                raise ConflictProblem(f"Commande non payable au statut {statut_cmd}.")
            exp_dt = parse_datetime(str(info.get("expireReservationA", "")))
            if exp_dt and exp_dt < timezone.now():
                raise ConflictProblem("Réservation de commande expirée (TTL 15 min dépassé).")
            order_owner = info.get("idClientRef")
            if id_client_ref and order_owner and str(order_owner) != str(id_client_ref):
                raise ForbiddenProblem("Cette commande appartient à un autre client.")
            expected_total = Decimal(str(info["montantTotal"]))
            if expected_total != montant_fcfa:
                raise UnprocessableProblem(
                    f"Montant incohérent : attendu {expected_total} FCFA pour cette commande."
                )

        is_cash = op == "ESPECES"
        if is_cash and code_http != 200:
            raise ServiceUnavailableProblem("Boutique injoignable : paiement en espèces impossible pour le moment.")
        mode = "ESPECES_LIVRAISON" if is_cash else "MOBILE_MONEY"
        ref_tx = f"TX-{secrets.token_hex(5).upper()}"

        try:
            paiement = Paiement.objects.create(
                id_commande_ref=id_commande,
                id_client_ref=id_client_ref,
                reference_transaction=ref_tx,
                cle_idempotence=idemp_key,
                montant_fcfa=montant_fcfa,
                mode_paiement=mode,
                operateur=op,
                tel_payeur=tel_payeur.strip(),
                statut_paiement="EN_ATTENTE",
            )
        except IntegrityError as exc:
            raise ConflictProblem("Paiement déjà initié pour cette Idempotency-Key.") from exc

        EcritureComptable.objects.create(
            paiement=paiement,
            reference_comptable=_next_ledger_ref(),
            type_ecriture="INITIATION",
            montant_fcfa=montant_fcfa,
        )
        if is_cash:
            # Especes a la livraison : la commande est confirmee des maintenant (PIN de remise envoye,
            # preparation possible, plus d'expiration a 15 min). Le paiement reste EN_ATTENTE jusqu'a
            # l'encaissement par le livreur (encaisser_especes).
            code_conf, _ = call_internal_service(
                f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{id_commande}/payment-confirmed",
                method="POST",
                payload={"refTx": ref_tx, "modePaiement": "ESPECES"},
                correlation_id=correlation_id,
            )
            if code_conf == 409:
                raise ConflictProblem("Commande expirée ou annulée : paiement en espèces impossible.")
            if code_conf != 200:
                # Exception dans la transaction : le paiement n'est pas enregistre, le client peut reessayer.
                raise ServiceUnavailableProblem("Confirmation de la commande impossible pour le moment, réessayez.")
        else:
            adapter = get_adapter(op, mode=settings.PAYMENT_MODE)
            res = adapter.request_payment(reference_tx=ref_tx, montant_fcfa=montant_fcfa, phone=tel_payeur)
            if not res.success:
                paiement.statut_paiement = "ECHOUE"
                paiement.motif_echec = res.error_message or "Refus opérateur"
                paiement.save(update_fields=["statut_paiement", "motif_echec"])
                raise ServiceUnavailableProblem("Passerelle de paiement temporairement indisponible.")
            paiement.reference_operateur = res.external_ref
            paiement.save(update_fields=["reference_operateur"])
        return paiement, is_cash

    @staticmethod
    def verify_webhook_security(*, operateur: str, raw_body: bytes, signature: str, timestamp_hdr: str) -> None:
        secret = _webhook_secret(operateur)
        try:
            ts = int(timestamp_hdr)
        except (TypeError, ValueError) as exc:
            raise UnauthorizedProblem("Horodatage webhook invalide.") from exc

        now_ts = int(timezone.now().timestamp())
        if abs(now_ts - ts) > 300:  # M-01 : fenêtre 5 minutes
            raise UnauthorizedProblem("Webhook expiré hors fenêtre de tolérance (5 min).")

        signed_payload = f"{ts}.".encode("utf-8") + raw_body
        expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
        if not signature or not hmac.compare_digest(expected, signature):
            raise UnauthorizedProblem("Signature HMAC webhook invalide.")

    @staticmethod
    @transaction.atomic
    def process_webhook(*, operateur: str, payload: dict[str, Any], correlation_id: str = "") -> Paiement:
        if not isinstance(payload, dict):
            raise UnprocessableProblem("Corps JSON objet attendu.")
        id_evt = str(payload.get("idEvenementOperateur", "")).strip()
        if not id_evt:
            raise UnprocessableProblem("idEvenementOperateur manquant.")
        if Paiement.objects.filter(id_evenement_operateur=id_evt).exists():
            raise ConflictProblem("Rejeu webhook détecté (événement déjà traité).")

        ref_tx = payload.get("referenceTransaction")
        paiement = Paiement.objects.select_for_update().filter(reference_transaction=ref_tx).first()
        if not paiement:
            raise NotFoundProblem("Transaction de paiement introuvable.")
        if paiement.operateur not in (operateur.upper(), "SANDBOX"):
            raise ConflictProblem("Opérateur du webhook incohérent avec la transaction.")
        if paiement.statut_paiement != "EN_ATTENTE":
            raise ConflictProblem(f"Transaction déjà finalisée ({paiement.statut_paiement}).")
        if "montantFcfa" in payload:
            try:
                hook_amount = Decimal(str(payload["montantFcfa"]))
            except Exception as exc:
                raise UnprocessableProblem("montantFcfa webhook invalide.") from exc
            if hook_amount != paiement.montant_fcfa:
                raise ConflictProblem("Montant webhook différent du montant initié.")

        statut_op = str(payload.get("statut", "")).upper()
        paiement.id_evenement_operateur = id_evt
        try:
            if statut_op == "SUCCES":
                paiement.statut_paiement = "PAYE"
                paiement.save(update_fields=["id_evenement_operateur", "statut_paiement"])
                EcritureComptable.objects.create(
                    paiement=paiement,
                    reference_comptable=_next_ledger_ref(),
                    type_ecriture="ENCAISSEMENT",
                    montant_fcfa=paiement.montant_fcfa,
                )
                outbox = EvenementOutbox.objects.create(
                    type_evenement="PAIEMENT_CONFIRME",
                    charge_json={"id_commande_ref": str(paiement.id_commande_ref), "ref_tx": paiement.reference_transaction},
                )
                code_http, _ = call_internal_service(
                    f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{paiement.id_commande_ref}/payment-confirmed",
                    method="POST",
                    payload={"refTx": paiement.reference_transaction},
                    correlation_id=correlation_id,
                )
                if code_http == 200:
                    outbox.statut_publication = "PUBLIE"
                    outbox.publie_a = timezone.now()
                else:
                    outbox.nb_tentatives = 1
                    outbox.prochaine_tentative = timezone.now() + timedelta(seconds=60)
                outbox.save()
                publish_domain_event(
                    "events:notification",
                    {
                        "id_evenement_source": f"pay-ok:{paiement.id_paiement}",
                        "code_evenement": "PAIEMENT_RECU",
                        "id_utilisateur_ref": str(paiement.id_client_ref or ""),
                        "canal": "IN_APP",
                        "contact_destinataire": "client",
                        "langue": "fr",
                        "variables": {"ref_tx": paiement.reference_transaction, "montant": str(paiement.montant_fcfa)},
                    },
                )
            else:
                paiement.statut_paiement = "ECHOUE"
                paiement.motif_echec = str(payload.get("motif", "Échec opérateur"))
                paiement.save(update_fields=["id_evenement_operateur", "statut_paiement", "motif_echec"])
                EvenementOutbox.objects.create(
                    type_evenement="PAIEMENT_ECHOUE",
                    charge_json={"id_commande_ref": str(paiement.id_commande_ref), "motif": paiement.motif_echec},
                )
                publish_domain_event(
                    "events:notification",
                    {
                        "id_evenement_source": f"pay-ko:{paiement.id_paiement}",
                        "code_evenement": "PAIEMENT_ECHOUE",
                        "id_utilisateur_ref": str(paiement.id_client_ref or ""),
                        "canal": "IN_APP",
                        "contact_destinataire": "client",
                        "langue": "fr",
                        "variables": {"ref_tx": paiement.reference_transaction, "motif": paiement.motif_echec},
                    },
                )
        except IntegrityError as exc:
            raise ConflictProblem("Rejeu webhook détecté (conflit id_evenement_operateur).") from exc
        return paiement

    @staticmethod
    @transaction.atomic
    def encaisser_especes(
        *, id_paiement: str, correlation_id: str = "", id_acteur: str = "", role_acteur: str = "ADMIN"
    ) -> Paiement:
        p = Paiement.objects.select_for_update().filter(id_paiement=id_paiement).first()
        if not p:
            raise NotFoundProblem("Paiement introuvable.")
        if p.mode_paiement != "ESPECES_LIVRAISON" or p.statut_paiement != "EN_ATTENTE":
            raise ConflictProblem("Paiement non éligible à l'encaissement espèces.")
        if role_acteur.upper() == "LIVREUR":
            _verifier_livreur_assigne(p, id_acteur, correlation_id)
        p.statut_paiement = "PAYE"
        p.save(update_fields=["statut_paiement"])
        EcritureComptable.objects.create(
            paiement=p, reference_comptable=_next_ledger_ref(), type_ecriture="ENCAISSEMENT", montant_fcfa=p.montant_fcfa
        )
        outbox = EvenementOutbox.objects.create(
            type_evenement="PAIEMENT_CONFIRME",
            charge_json={"id_commande_ref": str(p.id_commande_ref), "ref_tx": p.reference_transaction},
        )
        code_http, _ = call_internal_service(
            f"{settings.BOUTIQUE_INTERNAL_URL}/commandes/{p.id_commande_ref}/payment-confirmed",
            method="POST",
            payload={"refTx": p.reference_transaction},
            correlation_id=correlation_id,
        )
        if code_http == 200:
            outbox.statut_publication = "PUBLIE"
            outbox.publie_a = timezone.now()
        else:
            outbox.nb_tentatives = 1
            outbox.prochaine_tentative = timezone.now() + timedelta(seconds=60)
        outbox.save()
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"pay-cash:{p.id_paiement}",
                "code_evenement": "PAIEMENT_RECU",
                "id_utilisateur_ref": str(p.id_client_ref or ""),
                "canal": "IN_APP",
                "contact_destinataire": "client",
                "langue": "fr",
                "variables": {"ref_tx": p.reference_transaction, "montant": str(p.montant_fcfa)},
            },
        )
        return p

    @staticmethod
    @transaction.atomic
    def close_manual_refund(*, id_remboursement: str, decision: str, commentaire: str = "") -> Remboursement:
        """L'admin clot un remboursement qui n'a pas pu passer automatiquement.

        EFFECTUE : l'argent a ete rendu hors plateforme (ex. depot MoMo manuel) ; le paiement passe REMBOURSE.
        REFUSE : le remboursement n'aura pas lieu ; le paiement reste PAYE.
        """
        decision = decision.upper()
        if decision not in ("EFFECTUE", "REFUSE"):
            raise UnprocessableProblem("decision attendue : EFFECTUE ou REFUSE.")
        remb = Remboursement.objects.select_for_update().select_related("paiement").filter(id_remboursement=id_remboursement).first()
        if not remb:
            raise NotFoundProblem("Remboursement introuvable.")
        if remb.statut_remboursement != "A_TRAITER_MANUELLEMENT":
            raise ConflictProblem(f"Remboursement deja clos ({remb.statut_remboursement}).")
        remb.statut_remboursement = decision
        remb.date_traitement = timezone.now()
        if commentaire.strip():
            remb.motif = f"{remb.motif}\n[Traitement admin] {commentaire.strip()}"
        remb.save(update_fields=["statut_remboursement", "date_traitement", "motif"])
        if decision == "EFFECTUE":
            paiement = Paiement.objects.select_for_update().get(pk=remb.paiement_id)
            paiement.statut_paiement = "REMBOURSE"
            paiement.save(update_fields=["statut_paiement"])
            EcritureComptable.objects.create(
                paiement=paiement,
                reference_comptable=_next_ledger_ref(),
                type_ecriture="REMBOURSEMENT",
                montant_fcfa=remb.montant_rembourse_fcfa,
            )
            publish_domain_event(
                "events:notification",
                {
                    "id_evenement_source": f"refund-manual-ok:{remb.id_remboursement}",
                    "code_evenement": "REMBOURSEMENT_EFFECTUE",
                    "id_utilisateur_ref": str(paiement.id_client_ref or ""),
                    "canal": "IN_APP",
                    "contact_destinataire": "client",
                    "langue": "fr",
                    "variables": {"ref_tx": paiement.reference_transaction, "montant": str(remb.montant_rembourse_fcfa)},
                },
            )
        EvenementOutbox.objects.create(
            type_evenement=f"REMBOURSEMENT_MANUEL_{decision}",
            charge_json={"id_remboursement": str(remb.id_remboursement), "id_paiement": str(remb.paiement_id)},
        )
        return remb

    @staticmethod
    @transaction.atomic
    def refund(*, id_paiement: str, motif: str, montant_fcfa: Decimal | None = None) -> tuple[Remboursement, bool]:
        paiement = Paiement.objects.select_for_update().filter(id_paiement=id_paiement).first()
        if not paiement:
            raise NotFoundProblem("Paiement introuvable.")
        if paiement.statut_paiement != "PAYE":
            raise ConflictProblem(f"Remboursement impossible au statut {paiement.statut_paiement}.")
        if not motif.strip():
            raise UnprocessableProblem("Le motif de remboursement est obligatoire.")
        if Remboursement.objects.filter(paiement=paiement, statut_remboursement="A_TRAITER_MANUELLEMENT").exists():
            raise ConflictProblem("Un remboursement manuel est déjà en attente pour ce paiement.")

        montant = paiement.montant_fcfa if montant_fcfa is None else montant_fcfa
        if not montant.is_finite() or montant <= 0 or montant > paiement.montant_fcfa:
            raise UnprocessableProblem("Montant de remboursement incohérent.")

        adapter = get_adapter(paiement.operateur, mode=settings.PAYMENT_MODE)
        res = adapter.refund_payment(reference_operateur=paiement.reference_operateur, montant_fcfa=montant)
        if res.success:
            remb = Remboursement.objects.create(
                paiement=paiement,
                motif=motif,
                montant_rembourse_fcfa=montant,
                statut_remboursement="EFFECTUE",
                date_traitement=timezone.now(),
            )
            paiement.statut_paiement = "REMBOURSE"
            paiement.save(update_fields=["statut_paiement"])
            EcritureComptable.objects.create(
                paiement=paiement,
                reference_comptable=_next_ledger_ref(),
                type_ecriture="REMBOURSEMENT",
                montant_fcfa=montant,
            )
            EvenementOutbox.objects.create(
                type_evenement="REMBOURSEMENT_EFFECTUE",
                charge_json={"id_paiement": str(paiement.id_paiement), "montant": str(montant)},
            )
            publish_domain_event(
                "events:notification",
                {
                    "id_evenement_source": f"refund-ok:{remb.id_remboursement}",
                    "code_evenement": "REMBOURSEMENT_EFFECTUE",
                    "id_utilisateur_ref": str(paiement.id_client_ref or ""),
                    "canal": "IN_APP",
                    "contact_destinataire": "client",
                    "langue": "fr",
                    "variables": {"ref_tx": paiement.reference_transaction, "montant": str(montant)},
                },
            )
            return remb, True

        # UC-18 8a : bascule en A_TRAITER_MANUELLEMENT
        remb = Remboursement.objects.create(
            paiement=paiement,
            motif=motif,
            montant_rembourse_fcfa=montant,
            statut_remboursement="A_TRAITER_MANUELLEMENT",
        )
        EvenementOutbox.objects.create(
            type_evenement="REMBOURSEMENT_MANUEL_REQUIS",
            charge_json={"id_paiement": str(paiement.id_paiement), "montant": str(montant), "motif": motif},
        )
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"refund-manual:{remb.id_remboursement}",
                "code_evenement": "REMBOURSEMENT_MANUEL",
                "id_utilisateur_ref": str(paiement.id_client_ref or ""),
                "canal": "IN_APP",
                "contact_destinataire": "admin",
                "langue": "fr",
                "variables": {"ref_tx": paiement.reference_transaction, "montant": str(montant)},
            },
        )
        return remb, False
