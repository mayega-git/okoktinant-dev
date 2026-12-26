"""MLD schema_paiement models (strict alignment with paiement_02_mld.puml + M-01/C-02/R-02)."""
from __future__ import annotations

import uuid
from django.db import models
from okok_common.audit import JournalAuditBase


class Paiement(models.Model):
    id_paiement = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    id_commande_ref = models.UUIDField(db_index=True)
    id_client_ref = models.UUIDField(null=True, blank=True)
    reference_transaction = models.CharField(max_length=40, unique=True)
    cle_idempotence = models.UUIDField(unique=True)
    montant_fcfa = models.DecimalField(max_digits=12, decimal_places=0)
    devise = models.CharField(max_length=3, default="XAF")
    mode_paiement = models.CharField(max_length=24)  # MOBILE_MONEY | ESPECES_LIVRAISON
    operateur = models.CharField(max_length=24)  # MTN_MOMO | ORANGE_MONEY | SANDBOX | ESPECES
    tel_payeur = models.CharField(max_length=20, blank=True, default="")
    statut_paiement = models.CharField(max_length=24, default="EN_ATTENTE", db_index=True)
    reference_operateur = models.CharField(max_length=100, blank=True, default="")
    id_evenement_operateur = models.CharField(max_length=100, unique=True, null=True, blank=True)
    motif_echec = models.TextField(blank=True, default="")
    date_paiement = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "paiement"
        ordering = ["-date_paiement"]


class EcritureComptable(models.Model):
    id_ecriture = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    paiement = models.ForeignKey(Paiement, db_column="id_paiement", on_delete=models.PROTECT, related_name="ecritures")
    reference_comptable = models.CharField(max_length=40, unique=True)
    type_ecriture = models.CharField(max_length=20)  # INITIATION | ENCAISSEMENT | REMBOURSEMENT
    montant_fcfa = models.DecimalField(max_digits=12, decimal_places=0)
    horodatage = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "ecriture_comptable"
        ordering = ["horodatage"]


class Remboursement(models.Model):
    id_remboursement = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    paiement = models.ForeignKey(Paiement, db_column="id_paiement", on_delete=models.PROTECT, related_name="remboursements")
    motif = models.TextField()
    montant_rembourse_fcfa = models.DecimalField(max_digits=12, decimal_places=0)
    statut_remboursement = models.CharField(max_length=30, default="DEMANDE")  # EFFECTUE | A_TRAITER_MANUELLEMENT
    date_demande = models.DateTimeField(auto_now_add=True)
    date_traitement = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "remboursement"


class EvenementOutbox(models.Model):
    id_evenement = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type_evenement = models.CharField(max_length=64)
    charge_json = models.JSONField(default=dict)
    statut_publication = models.CharField(max_length=20, default="EN_ATTENTE", db_index=True)
    nb_tentatives = models.IntegerField(default=0)
    prochaine_tentative = models.DateTimeField(null=True, blank=True)
    publie_a = models.DateTimeField(null=True, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "evenement_outbox"
        ordering = ["date_creation"]


class JournalAudit(JournalAuditBase):
    """Journal d'audit en ajout seul (R21) : ecritures du personnel, avec auteur (voir okok_common.audit)."""

    class Meta(JournalAuditBase.Meta):
        db_table = "journal_audit"
