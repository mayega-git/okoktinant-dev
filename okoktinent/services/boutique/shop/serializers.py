from rest_framework import serializers

from .models import (
    Accompagnement,
    Avis,
    Commande,
    HistoriqueStatutCommande,
    LigneCommande,
    LigneCommandeSupplement,
    LignePanier,
    Menu,
    OffrePromotionnelle,
    Produit,
    Supplement,
)


class AccompagnementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Accompagnement
        fields = ["id_accompagnement", "nom", "poids_net_g", "actif"]


class SupplementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplement
        fields = ["id_supplement", "nom", "unite", "prix_fcfa", "qte_max_par_plat"]


class MenuSerializer(serializers.ModelSerializer):
    accompagnements = serializers.SerializerMethodField()
    supplements = serializers.SerializerMethodField()

    class Meta:
        model = Menu
        fields = ["id_menu", "nom", "categorie", "description", "image_url", "statut", "accompagnements", "supplements"]

    def get_accompagnements(self, obj: Menu) -> list[dict]:
        rows = [ma.accompagnement for ma in obj.menu_accompagnements.select_related("accompagnement").all() if ma.accompagnement.actif]
        return AccompagnementSerializer(rows, many=True).data

    def get_supplements(self, obj: Menu) -> list[dict]:
        rows = [ms.supplement for ms in obj.menu_supplements.select_related("supplement").all()]
        return SupplementSerializer(rows, many=True).data


class ProduitSerializer(serializers.ModelSerializer):
    menu_nom = serializers.CharField(source="menu.nom", read_only=True)
    categorie = serializers.CharField(source="menu.categorie", read_only=True)
    id_fournisseur = serializers.UUIDField(source="fournisseur_id", read_only=True)

    class Meta:
        model = Produit
        fields = [
            "id_produit",
            "menu",
            "menu_nom",
            "categorie",
            "fournisseur",
            "id_fournisseur",
            "nom",
            "prix_fcfa",
            "poids_net_g",
            "unite_vente",
            "composition",
            "allergenes",
            "image_url",
            "stock_disponible",
            "stock_reserve",
            "stock_seuil_critique",
            "statut_publication",
            "version",
        ]
        read_only_fields = ["id_produit", "id_fournisseur", "stock_reserve", "version"]


class ProduitDetailSerializer(ProduitSerializer):
    accompagnements = serializers.SerializerMethodField()
    supplements = serializers.SerializerMethodField()

    class Meta(ProduitSerializer.Meta):
        fields = ProduitSerializer.Meta.fields + ["accompagnements", "supplements"]

    def get_accompagnements(self, obj: Produit) -> list[dict]:
        rows = [ma.accompagnement for ma in obj.menu.menu_accompagnements.select_related("accompagnement").all() if ma.accompagnement.actif]
        return AccompagnementSerializer(rows, many=True).data

    def get_supplements(self, obj: Produit) -> list[dict]:
        rows = [ms.supplement for ms in obj.menu.menu_supplements.select_related("supplement").all()]
        return SupplementSerializer(rows, many=True).data


class PromotionSerializer(serializers.ModelSerializer):
    class Meta:
        model = OffrePromotionnelle
        fields = ["id_offre", "nom", "type_reduction", "valeur", "date_debut", "date_fin", "statut"]


class LignePanierSerializer(serializers.ModelSerializer):
    nom_produit = serializers.CharField(source="produit.nom", read_only=True)
    prix_fcfa = serializers.DecimalField(source="produit.prix_fcfa", max_digits=12, decimal_places=0, read_only=True)
    nom_accompagnement = serializers.CharField(source="accompagnement.nom", read_only=True, default="")
    image_url = serializers.CharField(source="produit.image_url", read_only=True)

    class Meta:
        model = LignePanier
        fields = [
            "id_ligne_panier",
            "produit",
            "nom_produit",
            "prix_fcfa",
            "image_url",
            "accompagnement",
            "nom_accompagnement",
            "quantite",
            "supplements_json",
        ]


class LigneCommandeSupplementSerializer(serializers.ModelSerializer):
    class Meta:
        model = LigneCommandeSupplement
        fields = ["id_ligne_supplement", "supplement", "nom_supp_snapshot", "quantite", "prix_unitaire_snapshot", "sous_total"]


class LigneCommandeSerializer(serializers.ModelSerializer):
    supplements = LigneCommandeSupplementSerializer(many=True, read_only=True)

    class Meta:
        model = LigneCommande
        fields = [
            "id_ligne_commande",
            "produit",
            "nom_produit_snapshot",
            "prix_unitaire_snapshot",
            "montant_remise_ligne",
            "nom_accomp_snapshot",
            "quantite",
            "sous_total",
            "supplements",
        ]


class HistoriqueStatutSerializer(serializers.ModelSerializer):
    class Meta:
        model = HistoriqueStatutCommande
        fields = ["id_historique", "ancien_statut", "nouveau_statut", "auteur_ref", "horodatage"]


class CommandeSerializer(serializers.ModelSerializer):
    lignes = LigneCommandeSerializer(many=True, read_only=True)
    historiques = HistoriqueStatutSerializer(many=True, read_only=True)
    nom_destinataire = serializers.CharField(source="nom_visiteur", read_only=True)
    tel_destinataire = serializers.SerializerMethodField()
    nb_articles = serializers.SerializerMethodField()

    class Meta:
        model = Commande
        fields = [
            "id_commande",
            "reference",
            "id_creneau_ref",
            "id_zone_ref",
            "nom_destinataire",
            "tel_destinataire",
            "adresse_livraison",
            "repere_livraison",
            "nb_articles",
            "mode_remise",
            "canal_vente",
            "montant_produits",
            "frais_livraison",
            "montant_remise",
            "montant_total",
            "statut_commande",
            "expire_reservation_a",
            "date_commande",
            "lignes",
            "historiques",
        ]

    def get_tel_destinataire(self, obj: Commande) -> str:
        if self.context.get("hide_phone"):
            return ""
        return obj.tel_visiteur

    def get_nb_articles(self, obj: Commande) -> int:
        return sum(lc.quantite for lc in obj.lignes.all())


class CommandeCreeeSerializer(CommandeSerializer):
    """Reponse de creation : ajoute jeton_suivi, le jeton du lien de suivi (R32), remis une seule fois."""

    jeton_suivi = serializers.CharField(read_only=True, help_text="Jeton du lien de suivi (192 bits). À conserver : il n'est plus renvoyé ensuite.")

    class Meta(CommandeSerializer.Meta):
        fields = CommandeSerializer.Meta.fields + ["jeton_suivi"]


class AvisSerializer(serializers.ModelSerializer):
    produit_nom = serializers.CharField(source="produit.nom", read_only=True)
    auteur_nom = serializers.SerializerMethodField()

    class Meta:
        model = Avis
        fields = [
            "id_avis",
            "produit",
            "produit_nom",
            "commande",
            "auteur_nom",
            "note",
            "commentaire",
            "statut_moderation",
            "achat_verifie",
            "date_publication",
        ]
        read_only_fields = ["id_avis", "statut_moderation", "achat_verifie", "date_publication"]

    def get_auteur_nom(self, obj: Avis) -> str:
        return obj.auteur_nom or "Client vérifié"


class AvisPublicSerializer(AvisSerializer):
    """Lecture publique : sans la commande du client."""

    class Meta(AvisSerializer.Meta):
        fields = [f for f in AvisSerializer.Meta.fields if f != "commande"]


# ---------------------------------------------------------------------------
# Serializers d'entree (documentation du contrat de requete)
# ---------------------------------------------------------------------------

class MenuCreateInSerializer(serializers.Serializer):
    nom = serializers.CharField(help_text="Nom unique du menu.")
    categorie = serializers.ChoiceField(choices=["FEUILLES_CONDITIONNEES", "PLAT_CUISINE", "OKOK"], help_text="Categorie du menu.")
    description = serializers.CharField(required=False, allow_blank=True)
    imageUrl = serializers.CharField(required=False, allow_blank=True)
    accompagnements = serializers.ListField(child=serializers.UUIDField(), required=False, help_text="Identifiants des accompagnements (au moins un pour PLAT_CUISINE).")
    supplements = serializers.ListField(child=serializers.UUIDField(), required=False, help_text="Identifiants des supplements proposes.")


class MenuUpdateInSerializer(MenuCreateInSerializer):
    nom = serializers.CharField(required=False)
    categorie = serializers.ChoiceField(choices=["FEUILLES_CONDITIONNEES", "PLAT_CUISINE", "OKOK"], required=False)
    statut = serializers.ChoiceField(choices=["ACTIF", "INACTIF"], required=False, help_text="Activer ou desactiver le menu.")


class MenuOptionCreateInSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=["ACCOMPAGNEMENT", "SUPPLEMENT"])
    nom = serializers.CharField()
    prixFcfa = serializers.IntegerField(required=False, min_value=0, help_text="Prix en FCFA (supplement).")
    poidsNetG = serializers.IntegerField(required=False, min_value=1, help_text="Poids net en grammes.")
    qteMaxParPlat = serializers.IntegerField(required=False, min_value=1, help_text="Quantite maximale par plat (supplement).")
    unite = serializers.CharField(required=False, help_text="Unite de vente.")


class ProduitCreateInSerializer(serializers.Serializer):
    idMenu = serializers.UUIDField(help_text="Menu actif auquel rattacher le produit.")
    nom = serializers.CharField(required=False, help_text="Nom du produit (par defaut : nom du menu).")
    prixFcfa = serializers.DecimalField(max_digits=12, decimal_places=2, help_text="Prix de vente en FCFA (> 0).")
    poidsNetG = serializers.IntegerField(min_value=1, help_text="Poids net en grammes.")
    stockDisponible = serializers.IntegerField(required=False, min_value=0, default=0)
    stockSeuilCritique = serializers.IntegerField(required=False, min_value=0, default=5)
    uniteVente = serializers.CharField(required=False, default="PLAT")
    composition = serializers.CharField(required=False, allow_blank=True)
    allergenes = serializers.CharField(required=False, allow_blank=True)
    imageUrl = serializers.CharField(required=False, allow_blank=True)
    statutPublication = serializers.ChoiceField(choices=["BROUILLON", "PUBLIE"], required=False, help_text="BROUILLON pour ne pas publier immediatement.")


class ProduitUpdateInSerializer(serializers.Serializer):
    nom = serializers.CharField(required=False)
    prixFcfa = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    poidsNetG = serializers.IntegerField(required=False, min_value=1)
    stockDisponible = serializers.IntegerField(required=False, min_value=0)
    stockSeuilCritique = serializers.IntegerField(required=False, min_value=0)
    uniteVente = serializers.CharField(required=False)
    composition = serializers.CharField(required=False, allow_blank=True)
    allergenes = serializers.CharField(required=False, allow_blank=True)
    imageUrl = serializers.CharField(required=False, allow_blank=True)
    statutPublication = serializers.CharField(required=False)
    version = serializers.IntegerField(required=False, help_text="Version lue, pour la detection de modifications concurrentes.")


class PromotionCreateInSerializer(serializers.Serializer):
    nom = serializers.CharField(help_text="Nom de l'offre promotionnelle.")
    typeReduction = serializers.ChoiceField(choices=["POURCENTAGE", "MONTANT_FIXE"])
    valeur = serializers.DecimalField(max_digits=12, decimal_places=2, help_text="Pourcentage (<= 100) ou montant en FCFA.")
    dateDebut = serializers.DateTimeField(required=False, help_text="Date de debut (ISO 8601). Absente : l'offre commence immediatement.")
    dateFin = serializers.DateTimeField(help_text="Date de fin (ISO 8601).")
    produits = serializers.ListField(child=serializers.UUIDField(), required=False)
    menus = serializers.ListField(child=serializers.UUIDField(), required=False)


class PanierLigneCreateInSerializer(serializers.Serializer):
    idProduit = serializers.UUIDField()
    quantite = serializers.IntegerField(min_value=1, default=1)
    idAccomp = serializers.UUIDField(required=False, help_text="Accompagnement choisi (plats cuisines).")
    supplements = serializers.ListField(child=serializers.DictField(), required=False, help_text="Supplements choisis, ex. [{\"idSupplement\": \"<uuid>\", \"quantite\": 1}].")


class PanierLigneUpdateInSerializer(serializers.Serializer):
    quantite = serializers.IntegerField(min_value=1)


class CommandeCreateInSerializer(serializers.Serializer):
    modeRemise = serializers.ChoiceField(choices=["LIVRAISON", "RETRAIT"], required=False, default="LIVRAISON")
    canalVente = serializers.ChoiceField(choices=["EN_LIGNE", "VENTE_DIRECTE"], required=False, default="EN_LIGNE", help_text="VENTE_DIRECTE reservee aux fournisseurs et administrateurs.")
    idCreneau = serializers.CharField(required=False, help_text="Creneau de livraison.")
    idZone = serializers.CharField(required=False, help_text="Zone de livraison.")
    fraisLivraisonFcfa = serializers.IntegerField(required=False, min_value=0, default=0)
    nomDestinataire = serializers.CharField(required=False)
    telDestinataire = serializers.CharField(required=False)
    nomVisiteur = serializers.CharField(required=False, help_text="Alias de nomDestinataire pour un visiteur.")
    telVisiteur = serializers.CharField(required=False, help_text="Alias de telDestinataire pour un visiteur.")
    adresseLivraison = serializers.CharField(required=False, allow_blank=True)
    repereLivraison = serializers.CharField(required=False, allow_blank=True)
    idempotencyKey = serializers.CharField(required=False, help_text="Alternative a l'en-tete Idempotency-Key.")


class CodeRemiseOutSerializer(serializers.Serializer):
    codeRemise = serializers.CharField(help_text="Code a 4 chiffres a donner au livreur.")


class CommandeAnnulerInSerializer(serializers.Serializer):
    motifAnnulation = serializers.CharField(required=False, allow_blank=True)


class CommandePreparationInSerializer(serializers.Serializer):
    statut = serializers.ChoiceField(choices=["EN_PREPARATION", "PRETE"])


class AvisCreateInSerializer(serializers.Serializer):
    note = serializers.IntegerField(min_value=1, max_value=5)
    idCommande = serializers.UUIDField(help_text="Commande livree contenant ce produit.")
    commentaire = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class AvisDeleteInSerializer(serializers.Serializer):
    idAvis = serializers.UUIDField(required=False, help_text="Peut aussi etre passe en parametre de requete.")


class InternalVerifyPinInSerializer(serializers.Serializer):
    codePin = serializers.CharField()


class InternalPaymentConfirmedInSerializer(serializers.Serializer):
    refTx = serializers.CharField(required=False, help_text="Reference de la transaction de paiement.")


class InternalCommandeStatusInSerializer(serializers.Serializer):
    statut = serializers.CharField()


class InternalFournisseurProvisionInSerializer(serializers.Serializer):
    idUtilisateur = serializers.UUIDField()
    nomEtablissement = serializers.CharField(required=False)
    telephone = serializers.CharField(required=False)
    adresse = serializers.CharField(required=False, allow_blank=True)
    nomResponsable = serializers.CharField(required=False, allow_blank=True)
