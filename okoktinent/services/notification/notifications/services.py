"""Notification delivery, bilingual rendering, deduplication (C-03), Redis Stream consumer, and SMS retry."""
from __future__ import annotations

import json
import logging
import os
import smtplib
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from okok_common.events import call_internal_service

from .models import ModeleNotification, Notification, TentativeEnvoi

logger = logging.getLogger("okok.notification")

DEFAULT_TEMPLATES = {
    ("OTP_INSCRIPTION", "fr", "SMS"): ("Code OTP", "OkokTinent : votre code OTP est {code}. Valable 10 min."),
    ("OTP_INSCRIPTION", "en", "SMS"): ("OTP Code", "OkokTinent: your OTP code is {code}. Valid 10 min."),
    ("OTP_CHANGEMENT_NUMERO", "fr", "SMS"): ("Changement numéro", "OkokTinent : code OTP {code} pour valider votre nouveau numéro."),
    ("OTP_CHANGEMENT_NUMERO", "en", "SMS"): ("Phone Change OTP", "OkokTinent: OTP code {code} to confirm your new phone number."),
    ("COMPTE_ACTIVE", "fr", "IN_APP"): ("Compte activé", "Bienvenue {nom} ! Votre compte OkokTinent est maintenant actif."),
    ("COMPTE_ACTIVE", "en", "IN_APP"): ("Account Activated", "Welcome {nom}! Your OkokTinent account is now active."),
    ("INSCRIPTION_COMPTE_EXISTANT", "fr", "SMS"): ("Tentative d'inscription", "OkokTinent : une inscription a été demandée avec votre numéro ou votre adresse, déjà liés à votre compte. Si c'est vous, connectez-vous. Sinon, ignorez ce message."),
    ("INSCRIPTION_COMPTE_EXISTANT", "en", "SMS"): ("Sign-up attempt", "OkokTinent: someone tried to sign up with your phone number or e-mail, already linked to your account. If it was you, just log in. Otherwise, ignore this message."),
    ("REINITIALISATION_MDP", "fr", "SMS"): ("Réinitialisation du mot de passe", "OkokTinent : votre code pour choisir un nouveau mot de passe est {code}. Valable {minutes} min, à usage unique. Si vous n'avez rien demandé, ignorez ce message."),
    ("REINITIALISATION_MDP", "en", "SMS"): ("Password reset", "OkokTinent: your code to choose a new password is {code}. Valid {minutes} min, single use. If you did not ask for it, ignore this message."),
    ("MOT_DE_PASSE_MODIFIE", "fr", "SMS"): ("Mot de passe modifié", "OkokTinent : le mot de passe de votre compte vient d'être modifié et vos sessions ont été fermées. Si ce n'est pas vous, contactez l'administrateur."),
    ("MOT_DE_PASSE_MODIFIE", "en", "SMS"): ("Password changed", "OkokTinent: your account password has just been changed and your sessions were closed. If it was not you, contact the administrator."),
    ("IDENTIFIANTS_STAFF", "fr", "SMS"): ("Identifiants OkokTinent", "Bonjour {nom} ({role}), mot de passe provisoire : {password} (valable 72h)."),
    ("IDENTIFIANTS_STAFF", "en", "SMS"): ("Staff Credentials", "Hello {nom} ({role}), temporary password: {password} (valid 72h)."),
    ("STATUT_COMPTE", "fr", "IN_APP"): ("Statut du compte", "Le statut de votre compte est désormais : {statut}."),
    ("STATUT_COMPTE", "en", "IN_APP"): ("Account Status", "Your account status is now: {statut}."),
    ("COMMANDE_CREEE", "fr", "SMS"): ("Commande enregistrée", "OkokTinent : commande {reference} enregistrée ({montant} FCFA). Finalisez le paiement sous 15 min.{suivi}"),
    ("COMMANDE_CREEE", "en", "SMS"): ("Order Created", "OkokTinent: order {reference} created ({montant} FCFA). Complete payment within 15 min.{suivi}"),
    ("COMMANDE_CONFIRMEE", "fr", "SMS"): ("Commande confirmée", "OkokTinent : commande {reference} confirmée. PIN remise : {pin}."),
    ("COMMANDE_CONFIRMEE", "en", "SMS"): ("Order Confirmed", "OkokTinent: order {reference} confirmed. Handoff PIN: {pin}."),
    ("ALERTE_STOCK_BAS", "fr", "IN_APP"): ("Stock bas", "Stock critique pour le produit {produit} ({stock} restants)."),
    ("ALERTE_STOCK_BAS", "en", "IN_APP"): ("Low Stock", "Critical low stock for {produit} ({stock} left)."),
    ("PAIEMENT_RECU", "fr", "IN_APP"): ("Paiement reçu", "Paiement {ref_tx} de {montant} FCFA confirmé."),
    ("PAIEMENT_RECU", "en", "IN_APP"): ("Payment Received", "Payment {ref_tx} of {montant} FCFA confirmed."),
    ("PAIEMENT_ECHOUE", "fr", "IN_APP"): ("Échec paiement", "Le paiement {ref_tx} a échoué : {motif}."),
    ("PAIEMENT_ECHOUE", "en", "IN_APP"): ("Payment Failed", "Payment {ref_tx} failed: {motif}."),
    ("REMBOURSEMENT_EFFECTUE", "fr", "IN_APP"): ("Remboursement effectué", "Remboursement de {montant} FCFA traité pour {ref_tx}."),
    ("REMBOURSEMENT_EFFECTUE", "en", "IN_APP"): ("Refund Completed", "Refund of {montant} FCFA processed for {ref_tx}."),
    ("REMBOURSEMENT_MANUEL", "fr", "IN_APP"): ("Remboursement manuel requis", "Traitement manuel requis pour {ref_tx} ({montant} FCFA)."),
    ("REMBOURSEMENT_MANUEL", "en", "IN_APP"): ("Manual Refund Required", "Manual refund required for {ref_tx} ({montant} FCFA)."),
    ("COURSE_ASSIGNEE", "fr", "SMS"): ("Livreur assigné", "OkokTinent : {livreur} a pris en charge votre commande {reference}."),
    ("COURSE_ASSIGNEE", "en", "SMS"): ("Driver Assigned", "OkokTinent: {livreur} accepted delivery for order {reference}."),
    ("LIVRAISON_TERMINEE", "fr", "SMS"): ("Commande livrée", "OkokTinent : votre commande {reference} a été livrée. Bon appétit !"),
    ("LIVRAISON_TERMINEE", "en", "SMS"): ("Order Delivered", "OkokTinent: your order {reference} has been delivered. Enjoy!"),
    ("INCIDENT_LIVRAISON", "fr", "IN_APP"): ("Incident livraison", "Incident signalé sur {reference} : {motif}."),
    ("INCIDENT_LIVRAISON", "en", "IN_APP"): ("Delivery Incident", "Incident reported on {reference}: {motif}."),
    ("LIVRAISON_ANNULEE", "fr", "SMS"): ("Livraison annulée", "OkokTinent : livraison de {reference} annulée ({motif})."),
    ("LIVRAISON_ANNULEE", "en", "SMS"): ("Delivery Cancelled", "OkokTinent: delivery for {reference} cancelled ({motif})."),
}


class SmsGatewayAdapter:
    """Adapter pattern for SMS provider (CONSOLE dev or HTTP provider)."""

    @staticmethod
    def send(contact: str, body: str) -> tuple[bool, str, str]:
        provider = os.environ.get("SMS_PROVIDER", "CONSOLE").upper()
        if provider == "CONSOLE":
            logger.info("SMS_CONSOLE len=%d", len(body))
            return True, "200", ""
        return False, "503", f"Provider {provider} non configuré hors sandbox."


class EmailGatewayAdapter:
    """Envoi d'e-mails : CONSOLE (dev, rien n'est envoye) ou SMTP (ex. Gmail avec mot de passe d'application)."""

    @staticmethod
    def send(contact: str, sujet: str, body: str) -> tuple[bool, str, str]:
        provider = os.environ.get("EMAIL_PROVIDER", "CONSOLE").upper()
        if provider == "CONSOLE":
            logger.info("EMAIL_CONSOLE to=***@%s len=%d", contact.rpartition("@")[2], len(body))
            return True, "200", ""
        if provider != "SMTP":
            return False, "503", f"Fournisseur e-mail {provider} inconnu."
        if not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD:
            return False, "503", "SMTP non configure (EMAIL_HOST_USER / EMAIL_HOST_PASSWORD)."
        try:
            sent = send_mail(sujet, body, settings.DEFAULT_FROM_EMAIL, [contact], fail_silently=False)
        except (smtplib.SMTPException, OSError) as exc:
            # Pas de detail brut : il peut contenir l'adresse du destinataire.
            return False, "503", f"Echec SMTP ({type(exc).__name__})."
        return (True, "250", "") if sent else (False, "503", "Message refuse par le serveur SMTP.")


def is_valid_email(contact: str) -> bool:
    try:
        validate_email(contact)
    except ValidationError:
        return False
    return True


def send_on_channel(canal: str, contact: str, sujet: str, body: str) -> tuple[bool, str, str]:
    """Envoie sur un canal externe (SMS ou EMAIL). IN_APP n'a pas d'envoi."""
    if canal == "EMAIL":
        return EmailGatewayAdapter.send(contact, sujet, body)
    return SmsGatewayAdapter.send(contact, body)


def get_or_seed_template(code_evenement: str, langue: str, canal: str) -> tuple[ModeleNotification | None, str]:
    """Return active template if present/created, or None + rendered fallback if disabled in DB."""
    tpl = ModeleNotification.objects.filter(code_evenement=code_evenement, langue=langue, canal=canal).first()
    if tpl:
        if not tpl.actif:
            return None, ""
        return tpl, tpl.corps_template
    # Canal EMAIL : sans modele dedie, on reprend le texte du SMS puis celui de l'IN_APP.
    candidats = [(code_evenement, langue, canal), (code_evenement, "fr", canal)]
    if canal == "EMAIL":
        for repli in ("SMS", "IN_APP"):
            candidats += [(code_evenement, langue, repli), (code_evenement, "fr", repli)]
    sujet, corps = next(
        (DEFAULT_TEMPLATES[c] for c in candidats if c in DEFAULT_TEMPLATES),
        ("OkokTinent", "Notification OkokTinent : {code_evenement}"),
    )
    tpl, _ = ModeleNotification.objects.get_or_create(
        code_evenement=code_evenement,
        langue=langue,
        canal=canal,
        defaults={"sujet": sujet, "corps_template": corps, "actif": True},
    )
    return tpl, tpl.corps_template


class _Variables(dict):
    """Une variable absente de l'evenement est rendue vide (et non laissee entre accolades)."""

    def __missing__(self, key: str) -> str:
        return ""


def _render_safe(template_body: str, variables: dict[str, Any], code_evenement: str) -> str:
    ctx = {"code_evenement": code_evenement, **variables}
    try:
        return template_body.format_map(_Variables({k: str(v) for k, v in ctx.items()}))
    except Exception:
        return template_body


def _decode_variables(raw_vars: Any) -> dict[str, Any]:
    if isinstance(raw_vars, dict):
        return raw_vars
    if isinstance(raw_vars, str) and raw_vars.strip():
        try:
            parsed = json.loads(raw_vars)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def email_du_compte(id_utilisateur: str) -> str | None:
    """Adresse e-mail du compte, lue chez Auth. None si le compte n'en a pas ou si Auth ne repond pas."""
    code, data = call_internal_service(
        f"{settings.AUTH_INTERNAL_URL}/users/{id_utilisateur}", method="GET", timeout_sec=1.5
    )
    if code != 200:
        if code != 404:
            logger.warning("Lecture de l'e-mail du compte impossible (HTTP %s), envoi par SMS.", code)
        return None
    email = str(data.get("email") or "").strip()
    return email if email and is_valid_email(email) else None


def _canal_effectif(canal: str, contact: str, id_user: str | None) -> tuple[str, str]:
    """Un message prevu en SMS part par e-mail si le compte du destinataire a une adresse (EMAIL_AVANT_SMS)."""
    if canal != "SMS" or not id_user or not getattr(settings, "EMAIL_AVANT_SMS", False):
        return canal, contact
    email = email_du_compte(str(id_user))
    return ("EMAIL", email) if email else (canal, contact)


def process_domain_event(event: dict[str, Any]) -> Notification | None:
    """Consume a business event idempotently using C-03 composite deduplication."""
    id_evt = str(event["id_evenement_source"])
    code_evt = str(event["code_evenement"])
    canal = str(event.get("canal", "SMS")).upper()
    contact = str(event["contact_destinataire"])
    langue = str(event.get("langue", "fr")).lower()[:2]
    id_user = event.get("id_utilisateur_ref") or None
    variables = _decode_variables(event.get("variables"))
    canal, contact = _canal_effectif(canal, contact, id_user)

    tpl, corps = get_or_seed_template(code_evt, langue, canal)
    if tpl is None:
        logger.info("Notification skipped because template %s (%s/%s) is disabled.", code_evt, langue, canal)
        return None
    rendered = _render_safe(corps, variables, code_evt)

    try:
        with transaction.atomic():
            notif = Notification.objects.create(
                modele=tpl,
                id_utilisateur_ref=id_user,
                id_evenement_source=id_evt,
                canal=canal,
                contact_destinataire=contact,
                langue_utilisee=langue,
                contenu_rendu=rendered,
                statut_envoi=Notification.StatutEnvoi.EN_ATTENTE,
            )
    except IntegrityError:
        return None

    if canal == "IN_APP":
        notif.statut_envoi = Notification.StatutEnvoi.ENVOYEE
        notif.save(update_fields=["statut_envoi"])
        return notif

    if canal == "EMAIL" and not is_valid_email(contact):
        # Inutile de reessayer : l'adresse ne deviendra pas valide.
        notif.statut_envoi = Notification.StatutEnvoi.ECHEC_DEFINITIF
        notif.save(update_fields=["statut_envoi"])
        TentativeEnvoi.objects.create(
            notification=notif, numero_tentative=1, code_reponse_passerelle="400", message_erreur="Adresse e-mail invalide."
        )
        return notif

    attempt_num = 1
    ok, code_resp, err = send_on_channel(canal, contact, tpl.sujet, rendered)
    if ok:
        notif.statut_envoi = Notification.StatutEnvoi.ENVOYEE
        notif.save(update_fields=["statut_envoi"])
        TentativeEnvoi.objects.create(notification=notif, numero_tentative=attempt_num, code_reponse_passerelle=code_resp)
    else:
        backoff_sec = 60 * (2 ** (attempt_num - 1))
        notif.statut_envoi = Notification.StatutEnvoi.ECHEC_REPRISE
        notif.save(update_fields=["statut_envoi"])
        TentativeEnvoi.objects.create(
            notification=notif,
            numero_tentative=attempt_num,
            code_reponse_passerelle=code_resp,
            message_erreur=err,
            prochaine_tentative=timezone.now() + timedelta(seconds=backoff_sec),
        )
    return notif


def consume_events_stream(
    *,
    stream_name: str = "events:notification",
    group_name: str = "notif_group",
    consumer_name: str = "notif_consumer_1",
    batch_size: int = 50,
    block_ms: int = 0,
    dispatch_celery: bool = False,
) -> int:
    """Read domain events from Redis Stream via consumer group and process or dispatch to Celery."""
    client = getattr(settings, "OKOK_REDIS_BROKER", None)
    if client is None:
        return 0
    try:
        client.xgroup_create(stream_name, group_name, id="0", mkstream=True)
    except Exception as exc:
        if "BUSYGROUP" not in str(exc):
            logger.warning("Stream group init failed: %s", exc)
            return 0

    records = client.xreadgroup(group_name, consumer_name, {stream_name: ">"}, count=batch_size, block=block_ms or None)
    if not records:
        return 0

    processed = 0
    from .tasks import handle_domain_event_task

    for _stream, entries in records:
        for msg_id, fields in entries:
            try:
                if dispatch_celery:
                    handle_domain_event_task.delay(fields)
                else:
                    notif = process_domain_event(fields)
                    if notif and notif.statut_envoi == Notification.StatutEnvoi.ECHEC_REPRISE:
                        handle_domain_event_task.delay(fields)
                client.xack(stream_name, group_name, msg_id)
                processed += 1
            except Exception as exc:
                logger.error("Failed handling stream msg=%s err=%s", msg_id, exc)
    return processed
