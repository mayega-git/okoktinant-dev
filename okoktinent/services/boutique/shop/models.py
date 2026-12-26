"""MLD schema_boutique models (strict alignment with boutique_02_mld.puml + R-02/R-04/R-05)."""
from __future__ import annotations

import secrets
import uuid
from django.db import models
from okok_common.audit import JournalAuditBase


class Fournisseur(models.Model):
    id_fournisseur = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    id_utilisateur_ref = models.UUIDField(unique=True)
    nom_etablissement = models.CharField(max_length=120)
    telephone = models.CharField(max_length=20)
    adresse = models.TextField(blank=True, default="")
    nom_responsable = models.CharField(max_length=120, blank=True, default="")
    statut = models.CharField(max_length=20, default="ACTIF")

    class Meta:
        db_table = "fournisseur"


class Menu(models.Model):
    id_menu = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom = models.CharField(max_length=120, unique=True)
    categorie = models.CharField(max_length=32)
    description = models.TextField(blank=True, default="")
    image_url = models.CharField(max_length=255, blank=True, default="")
    statut = models.CharField(max_length=20, default="ACTIF")

    class Meta:
        db_table = "menu"
        ordering = ["nom"]


class Accompagnement(models.Model):
    id_accompagnement = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom = models.CharField(max_length=100, unique=True)
    poids_net_g = models.IntegerField(default=250)
    actif = models.BooleanField(default=True)

    class Meta:
        db_table = "accompagnement"


class Supplement(models.Model):
    id_supplement = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom = models.CharField(max_length=100, unique=True)
    unite = models.CharField(max_length=30, default="portion")
    prix_fcfa = models.DecimalField(max_digits=12, decimal_places=0)
    qte_max_par_plat = models.IntegerField(default=3)

    class Meta:
        db_table = "supplement"


class MenuAccompagnement(models.Model):
    menu = models.ForeignKey(Menu, db_column="id_menu", on_delete=models.CASCADE, related_name="menu_accompagnements")
    accompagnement = models.ForeignKey(Accompagnement, db_column="id_accompagnement", on_delete=models.CASCADE)

    class Meta:
        db_table = "menu_accompagnement"
        constraints = [
            models.UniqueConstraint(fields=["menu", "accompagnement"], name="uq_menu_accompagnement"),
        ]


class MenuSupplement(models.Model):
    menu = models.ForeignKey(Menu, db_column="id_menu", on_delete=models.CASCADE, related_name="menu_supplements")
    supplement = models.ForeignKey(Supplement, db_column="id_supplement", on_delete=models.CASCADE)

    class Meta:
        db_table = "menu_supplement"
        constraints = [
            models.UniqueConstraint(fields=["menu", "supplement"], name="uq_menu_supplement"),
        ]


class Produit(models.Model):
    id_produit = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    menu = models.ForeignKey(Menu, db_column="id_menu", on_delete=models.PROTECT, related_name="produits")
    fournisseur = models.ForeignKey(Fournisseur, db_column="id_fournisseur", on_delete=models.PROTECT, related_name="produits")
    nom = models.CharField(max_length=120)
    prix_fcfa = models.DecimalField(max_digits=12, decimal_places=0)
    poids_net_g = models.IntegerField()
    unite_vente = models.CharField(max_length=24, default="PLAT")
    composition = models.TextField(blank=True, default="")
    allergenes = models.TextField(blank=True, default="")
    stock_disponible = models.IntegerField(default=0)
    stock_reserve = models.IntegerField(default=0)
    stock_seuil_critique = models.IntegerField(default=5)
    image_url = models.CharField(max_length=255, blank=True, default="")
    statut_publication = models.CharField(max_length=20, default="PUBLIE", db_index=True)
    version = models.IntegerField(default=1)

    class Meta:
        db_table = "produit"
        ordering = ["nom"]


class OffrePromotionnelle(models.Model):
    id_offre = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom = models.CharField(max_length=120)
    type_reduction = models.CharField(max_length=20)  # POURCENTAGE | MONTANT_FIXE
    valeur = models.DecimalField(max_digits=12, decimal_places=2)
    date_debut = models.DateTimeField()
    date_fin = models.DateTimeField()
    statut = models.CharField(max_length=20, default="ACTIVE")

    class Meta:
        db_table = "offre_promotionnelle"
        ordering = ["-date_debut"]


class OffreProduit(models.Model):
    offre = models.ForeignKey(OffrePromotionnelle, db_column="id_offre", on_delete=models.CASCADE, related_name="cibles_produits")
    produit = models.ForeignKey(Produit, db_column="id_produit", on_delete=models.CASCADE, related_name="offres")

    class Meta:
        db_table = "offre_produit"
        constraints = [
            models.UniqueConstraint(fields=["offre", "produit"], name="uq_offre_produit"),
        ]


class OffreMenu(models.Model):
    offre = models.ForeignKey(OffrePromotionnelle, db_column="id_offre", on_delete=models.CASCADE, related_name="cibles_menus")
    menu = models.ForeignKey(Menu, db_column="id_menu", on_delete=models.CASCADE, related_name="offres")

    class Meta:
        db_table = "offre_menu"
        constraints = [
            models.UniqueConstraint(fields=["offre", "menu"], name="uq_offre_menu"),
        ]


class Panier(models.Model):
    id_panier = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    id_client_ref = models.UUIDField(null=True, blank=True, db_index=True)
    jeton_visiteur = models.UUIDField(unique=True, default=uuid.uuid4)
    date_expiration = models.DateTimeField()

    class Meta:
        db_table = "panier"


class LignePanier(models.Model):
    id_ligne_panier = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    panier = models.ForeignKey(Panier, db_column="id_panier", on_delete=models.CASCADE, related_name="lignes")
    produit = models.ForeignKey(Produit, db_column="id_produit", on_delete=models.CASCADE)
    accompagnement = models.ForeignKey(Accompagnement, db_column="id_accompagnement", on_delete=models.SET_NULL, null=True, blank=True)
    quantite = models.IntegerField(default=1)
    supplements_json = models.JSONField(default=list)

    class Meta:
        db_table = "ligne_panier"


def generer_jeton_suivi() -> str:
    """Jeton du lien de suivi d'une commande : 192 bits aleatoires (R32 : au moins 128 bits)."""
    return secrets.token_urlsafe(24)


class Commande(models.Model):
    id_commande = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    id_client_ref = models.UUIDField(null=True, blank=True, db_index=True)
    id_creneau_ref = models.UUIDField()
    id_zone_ref = models.UUIDField(null=True, blank=True)
    offre_promo = models.ForeignKey(OffrePromotionnelle, db_column="id_offre_promo", on_delete=models.SET_NULL, null=True, blank=True)
    cle_idempotence = models.UUIDField(unique=True, default=uuid.uuid4)
    reference = models.CharField(max_length=32, unique=True)
    # R32 : seul ce jeton secret (lien de suivi) ouvre la commande a un visiteur ; la reference ne suffit pas.
    jeton_suivi = models.CharField(max_length=64, unique=True, null=True, blank=True, default=generer_jeton_suivi, editable=False)
    nom_visiteur = models.CharField(max_length=120, blank=True, default="")
    tel_visiteur = models.CharField(max_length=20, blank=True, default="")
    adresse_livraison = models.CharField(max_length=255, blank=True, default="")
    repere_livraison = models.CharField(max_length=255, blank=True, default="")
    mode_remise = models.CharField(max_length=24, default="LIVRAISON")  # LIVRAISON | RETRAIT
    canal_vente = models.CharField(max_length=20, default="EN_LIGNE")  # R-05: EN_LIGNE | VENTE_DIRECTE
    montant_produits = models.DecimalField(max_digits=12, decimal_places=0)
    frais_livraison = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    montant_remise = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    montant_total = models.DecimalField(max_digits=12, decimal_places=0)
    statut_commande = models.CharField(max_length=24, default="EN_ATTENTE_PAIEMENT", db_index=True)
    code_remise_hache = models.CharField(max_length=128, blank=True, default="")
    expire_reservation_a = models.DateTimeField()
    date_commande = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "commande"
        ordering = ["-date_commande"]


class LigneCommande(models.Model):
    id_ligne_commande = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    commande = models.ForeignKey(Commande, db_column="id_commande", on_delete=models.CASCADE, related_name="lignes")
    produit = models.ForeignKey(Produit, db_column="id_produit", on_delete=models.PROTECT)
    accompagnement = models.ForeignKey(Accompagnement, db_column="id_accompagnement", on_delete=models.SET_NULL, null=True, blank=True)
    nom_produit_snapshot = models.CharField(max_length=120)
    prix_unitaire_snapshot = models.DecimalField(max_digits=12, decimal_places=0)
    montant_remise_ligne = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    nom_accomp_snapshot = models.CharField(max_length=100, blank=True, default="")
    quantite = models.IntegerField()
    sous_total = models.DecimalField(max_digits=12, decimal_places=0)

    class Meta:
        db_table = "ligne_commande"


class LigneCommandeSupplement(models.Model):
    id_ligne_supplement = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ligne_commande = models.ForeignKey(LigneCommande, db_column="id_ligne_commande", on_delete=models.CASCADE, related_name="supplements")
    supplement = models.ForeignKey(Supplement, db_column="id_supplement", on_delete=models.PROTECT)
    nom_supp_snapshot = models.CharField(max_length=100)
    quantite = models.IntegerField()
    prix_unitaire_snapshot = models.DecimalField(max_digits=12, decimal_places=0)
    sous_total = models.DecimalField(max_digits=12, decimal_places=0)

    class Meta:
        db_table = "ligne_commande_supplement"


class HistoriqueStatutCommande(models.Model):
    id_historique = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    commande = models.ForeignKey(Commande, db_column="id_commande", on_delete=models.CASCADE, related_name="historiques")
    ancien_statut = models.CharField(max_length=24, blank=True, default="")
    nouveau_statut = models.CharField(max_length=24)
    auteur_ref = models.UUIDField(null=True, blank=True)
    horodatage = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "historique_statut_commande"
        ordering = ["horodatage"]


class Avis(models.Model):
    id_avis = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    produit = models.ForeignKey(Produit, db_column="id_produit", on_delete=models.CASCADE, related_name="avis")
    commande = models.ForeignKey(Commande, db_column="id_commande", on_delete=models.CASCADE, related_name="avis")
    id_client_ref = models.UUIDField()
    auteur_nom = models.CharField(max_length=80, blank=True, default="")
    note = models.SmallIntegerField()
    commentaire = models.TextField(blank=True, default="")
    statut_moderation = models.CharField(max_length=20, default="APPROUVE")
    achat_verifie = models.BooleanField(default=True)
    date_publication = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "avis"
        ordering = ["-date_publication"]
        constraints = [
            # R-04 : un seul avis par produit/commande/client
            models.UniqueConstraint(fields=["produit", "commande", "id_client_ref"], name="uq_avis_produit_cmd_client"),
        ]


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
