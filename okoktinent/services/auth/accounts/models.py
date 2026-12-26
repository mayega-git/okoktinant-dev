"""MLD schema_auth models (strict alignment with auth_02_mld.puml)."""
from __future__ import annotations

import uuid
from django.db import models


class RoleActeur(models.Model):
    id_role = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code_role = models.CharField(max_length=32, unique=True)
    libelle = models.CharField(max_length=100)
    permissions_json = models.JSONField(default=dict)

    class Meta:
        db_table = "role_acteur"


class CompteUtilisateur(models.Model):
    class Statut(models.TextChoices):
        NON_ACTIVE = "NON_ACTIVE", "Non activé"
        ACTIF = "ACTIF", "Actif"
        SUSPENDU = "SUSPENDU", "Suspendu"
        SUPPRIME = "SUPPRIME", "Supprimé"

    id_utilisateur = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.ForeignKey(
        RoleActeur,
        db_column="id_role",
        on_delete=models.PROTECT,
        related_name="comptes",
    )
    nom = models.CharField(max_length=100)
    prenom = models.CharField(max_length=100, blank=True, default="")
    telephone = models.CharField(max_length=20, unique=True)
    email = models.EmailField(max_length=150, unique=True, null=True, blank=True)
    adresse = models.CharField(max_length=255, blank=True, default="")
    photo_url = models.CharField(max_length=255, blank=True, default="")
    mot_de_passe_hache = models.CharField(max_length=255)
    statut_compte = models.CharField(max_length=20, choices=Statut.choices, default=Statut.NON_ACTIVE, db_index=True)
    langue_preferee = models.CharField(max_length=2, default="fr")
    doit_changer_mdp = models.BooleanField(default=False)
    expiration_provisoire = models.DateTimeField(null=True, blank=True)
    tentatives_echec_connexion = models.SmallIntegerField(default=0)
    bloque_jusqua = models.DateTimeField(null=True, blank=True)
    # Second facteur TOTP des administrateurs (R29) : secret chiffre, actif apres le premier code valide.
    totp_secret_chiffre = models.CharField(max_length=255, blank=True, default="")
    totp_actif = models.BooleanField(default=False)
    totp_dernier_pas = models.BigIntegerField(null=True, blank=True)
    # R47 : preuve du consentement donne a l'inscription (case non pre-cochee) et version du texte accepte.
    date_consentement = models.DateTimeField(null=True, blank=True)
    version_politique = models.CharField(max_length=20, blank=True, default="")
    date_inscription = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "compte_utilisateur"
        ordering = ["-date_inscription"]


class VerificationOtp(models.Model):
    id_otp = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    utilisateur = models.ForeignKey(
        CompteUtilisateur,
        db_column="id_utilisateur",
        on_delete=models.CASCADE,
        related_name="otps",
    )
    telephone_cible = models.CharField(max_length=20, db_index=True)
    code_hache = models.CharField(max_length=128)
    motif = models.CharField(max_length=24)  # INSCRIPTION | CHANGEMENT_NUMERO
    nombre_tentatives = models.SmallIntegerField(default=0)
    date_expiration = models.DateTimeField()
    est_consomme = models.BooleanField(default=False)
    date_creation = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "verification_otp"
        ordering = ["-date_creation"]


class JetonRafraichissement(models.Model):
    id_jeton = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    utilisateur = models.ForeignKey(
        CompteUtilisateur,
        db_column="id_utilisateur",
        on_delete=models.CASCADE,
        related_name="refresh_tokens",
    )
    identifiant_jti = models.CharField(max_length=64, unique=True)
    derniere_activite = models.DateTimeField(auto_now_add=True)
    date_expiration = models.DateTimeField()
    est_revoque = models.BooleanField(default=False)

    class Meta:
        db_table = "jeton_rafraichissement"


class JournalActivite(models.Model):
    id_journal = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    utilisateur = models.ForeignKey(
        CompteUtilisateur,
        db_column="id_utilisateur",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="journaux",
    )
    type_action = models.CharField(max_length=40, db_index=True)
    adresse_ip = models.CharField(max_length=45, blank=True, default="")
    details_json = models.JSONField(default=dict)
    horodatage = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "journal_activite"
        ordering = ["-horodatage"]


class ApplicationClient(models.Model):
    """Application cliente autorisée via en-tête X-App-Key (ADR-007)."""

    id_application = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, default="")
    prefixe_cle = models.CharField(max_length=24, db_index=True)
    cle_hachee = models.CharField(max_length=128, db_index=True)
    est_active = models.BooleanField(default=True, db_index=True)
    cree_par = models.ForeignKey(
        CompteUtilisateur,
        db_column="id_utilisateur_createur",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="app_keys_crees",
    )
    date_creation = models.DateTimeField(auto_now_add=True)
    date_derniere_utilisation = models.DateTimeField(null=True, blank=True)
    date_revocation = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "application_client"
        ordering = ["-date_creation"]


class LimiteEssais(models.Model):
    """Compteur d'echecs par cle (numero, adresse IP, compte) pour limiter les essais (R02)."""

    cle = models.CharField(max_length=120, primary_key=True)
    nb_echecs = models.SmallIntegerField(default=0)
    niveau = models.SmallIntegerField(default=0)
    bloque_jusqua = models.DateTimeField(null=True, blank=True, db_index=True)
    date_dernier_echec = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "limite_essais"
