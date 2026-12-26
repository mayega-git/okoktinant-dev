"""MLD schema_livraison models (strict alignment with livraison_02_mld.puml + R-01/R-02/ENF-03)."""
from __future__ import annotations

import uuid
from django.db import models
from okok_common.audit import JournalAuditBase


class ZoneLivraison(models.Model):
    id_zone = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom_zone = models.CharField(max_length=100, unique=True)
    tarif_fcfa = models.DecimalField(max_digits=12, decimal_places=0)
    duree_max_min = models.IntegerField(default=45)
    max_arrets_autorises = models.IntegerField(default=2)
    active = models.BooleanField(default=True)

    class Meta:
        db_table = "zone_livraison"
        ordering = ["nom_zone"]


class CreneauHoraire(models.Model):
    id_creneau = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    jour_semaine = models.SmallIntegerField(null=True, blank=True)
    date_specifique = models.DateField(null=True, blank=True)
    heure_debut = models.TimeField()
    heure_fin = models.TimeField()
    capacite_max = models.IntegerField(default=20)
    reservations_actuelles = models.IntegerField(default=0)
    statut_creneau = models.CharField(max_length=20, default="ACTIF", db_index=True)

    class Meta:
        db_table = "creneau_horaire"
        ordering = ["jour_semaine", "heure_debut"]


class ReservationCreneau(models.Model):
    """R-01 : Suivi individuel des réservations TTL 15 min et idempotence par commande."""

    id_reservation = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creneau = models.ForeignKey(CreneauHoraire, db_column="id_creneau", on_delete=models.CASCADE, related_name="reservations")
    id_commande_ref = models.UUIDField(unique=True)
    statut_reservation = models.CharField(max_length=20, default="RESERVEE")  # RESERVEE | CONFIRMEE | LIBEREE | EXPIREE
    expire_a = models.DateTimeField()
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reservation_creneau"


class Livreur(models.Model):
    id_livreur = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    id_utilisateur_ref = models.UUIDField(unique=True)
    zone_principale = models.ForeignKey(ZoneLivraison, db_column="id_zone_principale", on_delete=models.PROTECT)
    nom = models.CharField(max_length=100)
    prenom = models.CharField(max_length=100, blank=True, default="")
    telephone = models.CharField(max_length=20)
    vehicule = models.CharField(max_length=50, default="Mototaxi")
    plaque_immatriculation = models.CharField(max_length=30, blank=True, default="")
    disponibilite = models.BooleanField(default=True)
    statut = models.CharField(max_length=20, default="ACTIF")

    class Meta:
        db_table = "livreur"


class TourneeLivraison(models.Model):
    id_tournee = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    livreur = models.ForeignKey(Livreur, db_column="id_livreur", on_delete=models.PROTECT, related_name="tournees")
    zone = models.ForeignKey(ZoneLivraison, db_column="id_zone", on_delete=models.PROTECT)
    date_tournee = models.DateField()
    statut_tournee = models.CharField(max_length=20, default="OUVERTE")

    class Meta:
        db_table = "tournee_livraison"


class Livraison(models.Model):
    id_livraison = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    id_commande_ref = models.UUIDField(unique=True)
    livreur = models.ForeignKey(Livreur, db_column="id_livreur", on_delete=models.SET_NULL, null=True, blank=True, related_name="livraisons")
    creneau = models.ForeignKey(CreneauHoraire, db_column="id_creneau", on_delete=models.PROTECT)
    zone = models.ForeignKey(ZoneLivraison, db_column="id_zone", on_delete=models.PROTECT)
    tournee = models.ForeignKey(TourneeLivraison, db_column="id_tournee", on_delete=models.SET_NULL, null=True, blank=True)
    date_livraison = models.DateField(auto_now_add=True)
    heure_prise_en_charge = models.TimeField(null=True, blank=True)
    heure_remise = models.TimeField(null=True, blank=True)
    frais_livraison = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    statut_livraison = models.CharField(max_length=24, default="DISPONIBLE", db_index=True)
    nom_destinataire = models.CharField(max_length=120, blank=True, default="")
    tel_destinataire = models.CharField(max_length=20, blank=True, default="")
    adresse_livraison = models.CharField(max_length=255, blank=True, default="")
    repere_livraison = models.CharField(max_length=255, blank=True, default="")
    nb_articles = models.IntegerField(default=0)
    ordre_tournee = models.SmallIntegerField(default=0)
    reference_commande = models.CharField(max_length=32, blank=True, default="")
    id_client_ref = models.UUIDField(null=True, blank=True)
    preuve_remise = models.CharField(max_length=255, blank=True, default="")
    integrite_scelle = models.BooleanField(default=True)
    temp_depart_c = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    temp_arrivee_c = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    code_remise_valide = models.BooleanField(default=False)
    tentatives_pin = models.SmallIntegerField(default=0)
    version = models.IntegerField(default=1)

    class Meta:
        db_table = "livraison"
        ordering = ["-date_livraison"]


class PositionGps(models.Model):
    id_position = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    livraison = models.ForeignKey(Livraison, db_column="id_livraison", on_delete=models.CASCADE, related_name="positions")
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    horodatage = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "position_gps"
        ordering = ["-horodatage"]


class IncidentLivraison(models.Model):
    id_incident = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    livraison = models.ForeignKey(Livraison, db_column="id_livraison", on_delete=models.CASCADE, related_name="incidents")
    type_incident = models.CharField(max_length=30)
    description = models.TextField()
    decision_admin = models.CharField(max_length=24, blank=True, default="EN_ANALYSE")
    commentaire_admin = models.TextField(blank=True, default="")
    repas_isole = models.BooleanField(default=False)
    date_signalement = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "incident_livraison"
        ordering = ["-date_signalement"]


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
