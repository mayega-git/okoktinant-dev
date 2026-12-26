import json
from django.conf import settings
from rest_framework import serializers

from .models import CreneauHoraire, IncidentLivraison, Livraison, Livreur, PositionGps, ZoneLivraison


def resolve_live_gps(liv: Livraison) -> dict | None:
    if liv.statut_livraison not in ("ASSIGNEE", "EN_COURS"):
        return None
    rc = getattr(settings, "OKOK_REDIS_CACHE", None)
    if rc is not None:
        try:
            raw = rc.get(f"gps:livraison:{liv.id_livraison}")
            if raw:
                return json.loads(raw)
        except Exception:
            pass
    last = PositionGps.objects.filter(livraison=liv).first()
    if last:
        return {"lat": str(last.latitude), "lon": str(last.longitude)}
    return None


class ZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = ZoneLivraison
        fields = ["id_zone", "nom_zone", "tarif_fcfa", "duree_max_min", "max_arrets_autorises", "active"]


class CreneauSerializer(serializers.ModelSerializer):
    places_restantes = serializers.SerializerMethodField()

    class Meta:
        model = CreneauHoraire
        fields = [
            "id_creneau",
            "jour_semaine",
            "date_specifique",
            "heure_debut",
            "heure_fin",
            "capacite_max",
            "reservations_actuelles",
            "places_restantes",
            "statut_creneau",
            "ouvert_a_la_commande",
        ]

    ouvert_a_la_commande = serializers.SerializerMethodField(
        help_text="Faux si l'heure limite de commande du créneau est passée (heure du serveur)."
    )

    def get_places_restantes(self, obj) -> int:
        return max(0, obj.capacite_max - obj.reservations_actuelles)

    def get_ouvert_a_la_commande(self, obj) -> bool:
        from .services import creneau_ferme_a_la_commande

        return not creneau_ferme_a_la_commande(obj)


class LivreurMeSerializer(serializers.ModelSerializer):
    nom_zone = serializers.CharField(source="zone_principale.nom_zone", read_only=True)

    class Meta:
        model = Livreur
        fields = [
            "id_livreur",
            "id_utilisateur_ref",
            "zone_principale",
            "nom_zone",
            "nom",
            "prenom",
            "telephone",
            "vehicule",
            "plaque_immatriculation",
            "disponibilite",
            "statut",
        ]


class LivraisonDisponibleSerializer(serializers.ModelSerializer):
    """Liste des courses disponibles avant acceptation : pas de téléphone client."""

    nom_zone = serializers.CharField(source="zone.nom_zone", read_only=True)

    class Meta:
        model = Livraison
        fields = [
            "id_livraison",
            "id_commande_ref",
            "reference_commande",
            "creneau",
            "zone",
            "nom_zone",
            "date_livraison",
            "statut_livraison",
            "frais_livraison",
            "adresse_livraison",
            "nb_articles",
        ]


class LivraisonSerializer(serializers.ModelSerializer):
    nom_zone = serializers.CharField(source="zone.nom_zone", read_only=True)
    id_utilisateur_livreur = serializers.SerializerMethodField()

    class Meta:
        model = Livraison
        fields = [
            "id_livraison",
            "id_commande_ref",
            "reference_commande",
            "livreur",
            "id_utilisateur_livreur",
            "creneau",
            "zone",
            "nom_zone",
            "date_livraison",
            "heure_prise_en_charge",
            "heure_remise",
            "statut_livraison",
            "frais_livraison",
            "nom_destinataire",
            "tel_destinataire",
            "adresse_livraison",
            "repere_livraison",
            "nb_articles",
            "ordre_tournee",
            "integrite_scelle",
            "temp_arrivee_c",
            "code_remise_valide",
            "tentatives_pin",
        ]

    def get_id_utilisateur_livreur(self, obj: Livraison) -> str | None:
        return str(obj.livreur.id_utilisateur_ref) if obj.livreur else None


class LivraisonAdminSerializer(LivraisonSerializer):
    position = serializers.SerializerMethodField()

    class Meta(LivraisonSerializer.Meta):
        fields = LivraisonSerializer.Meta.fields + ["position"]

    def get_position(self, obj: Livraison) -> dict | None:
        return resolve_live_gps(obj)


class LivraisonPublicSuiviSerializer(serializers.ModelSerializer):
    class Meta:
        model = Livraison
        fields = [
            "id_livraison",
            "id_commande_ref",
            "reference_commande",
            "creneau",
            "zone",
            "date_livraison",
            "heure_prise_en_charge",
            "heure_remise",
            "statut_livraison",
            "frais_livraison",
        ]


class PositionGpsSerializer(serializers.ModelSerializer):
    class Meta:
        model = PositionGps
        fields = ["id_position", "latitude", "longitude", "horodatage"]


class IncidentSerializer(serializers.ModelSerializer):
    reference_commande = serializers.CharField(source="livraison.reference_commande", read_only=True)

    class Meta:
        model = IncidentLivraison
        fields = [
            "id_incident",
            "livraison",
            "reference_commande",
            "type_incident",
            "description",
            "decision_admin",
            "commentaire_admin",
            "repas_isole",
            "date_signalement",
        ]


class CreneauCreateSerializer(serializers.Serializer):
    heureDebut = serializers.CharField(help_text="Heure de début du créneau au format HH:MM, par exemple 12:00.")
    heureFin = serializers.CharField(help_text="Heure de fin du créneau au format HH:MM, par exemple 14:00.")
    capaciteMax = serializers.IntegerField(
        required=False, min_value=1, default=20, help_text="Nombre maximal de livraisons acceptées sur ce créneau."
    )
    jourSemaine = serializers.IntegerField(
        required=False, min_value=0, max_value=6, help_text="Jour de la semaine (0 = lundi, 6 = dimanche) pour un créneau récurrent."
    )
    dateSpecifique = serializers.DateField(
        required=False, help_text="Date précise (AAAA-MM-JJ) pour un créneau exceptionnel. Obligatoire si jourSemaine est absent."
    )


class CreneauUpdateSerializer(serializers.Serializer):
    heureDebut = serializers.CharField(required=False, help_text="Nouvelle heure de début (HH:MM).")
    heureFin = serializers.CharField(required=False, help_text="Nouvelle heure de fin (HH:MM).")
    capaciteMax = serializers.IntegerField(
        required=False, min_value=1, help_text="Nouvelle capacité. Ne peut pas être inférieure aux réservations en cours."
    )
    statutCreneau = serializers.ChoiceField(
        required=False,
        choices=["ACTIF", "INACTIF"],
        help_text="ACTIF ou INACTIF. Un créneau ayant des réservations en cours ne peut pas être désactivé.",
    )


class ZoneCreateSerializer(serializers.Serializer):
    nomZone = serializers.CharField(help_text="Nom unique de la zone de livraison, par exemple Yaoundé Centre.")
    tarifFcfa = serializers.IntegerField(min_value=1, help_text="Frais de livraison de la zone, en francs CFA.")
    dureeMaxMin = serializers.IntegerField(
        required=False, min_value=1, default=45, help_text="Durée maximale d'une livraison dans la zone, en minutes."
    )
    maxArrets = serializers.IntegerField(
        required=False, min_value=1, default=2, help_text="Nombre maximal d'arrêts autorisés dans une même tournée."
    )


class ZoneUpdateSerializer(serializers.Serializer):
    nomZone = serializers.CharField(required=False, help_text="Nouveau nom de la zone (doit rester unique).")
    tarifFcfa = serializers.IntegerField(required=False, min_value=1, help_text="Nouveau tarif en francs CFA.")
    dureeMaxMin = serializers.IntegerField(required=False, min_value=1, help_text="Nouvelle durée maximale en minutes.")
    maxArrets = serializers.IntegerField(required=False, min_value=1, help_text="Nouveau nombre maximal d'arrêts.")
    active = serializers.BooleanField(required=False, help_text="Active ou désactive la zone.")


class LivreurDisponibiliteSerializer(serializers.Serializer):
    disponibilite = serializers.BooleanField(
        help_text="true pour recevoir de nouvelles courses, false pour se mettre indisponible (impossible pendant une course active)."
    )


class IncidentDecisionSerializer(serializers.Serializer):
    decisionAdmin = serializers.ChoiceField(
        choices=["EN_ANALYSE", "REMPLACEMENT", "REMBOURSEMENT", "AVOIR", "CLOTURE", "SANS_SUITE"],
        help_text="Décision prise par l'administration sur l'incident.",
    )
    commentaireAdmin = serializers.CharField(required=False, allow_blank=True, help_text="Commentaire libre justifiant la décision.")


class PositionGpsInputSerializer(serializers.Serializer):
    latitude = serializers.DecimalField(max_digits=10, decimal_places=7, help_text="Latitude actuelle du livreur, par exemple 3.8480.")
    longitude = serializers.DecimalField(max_digits=10, decimal_places=7, help_text="Longitude actuelle du livreur, par exemple 11.5021.")


class LivraisonTerminerSerializer(serializers.Serializer):
    tempArriveeC = serializers.DecimalField(
        max_digits=5, decimal_places=1, help_text="Température du repas mesurée à l'arrivée, en degrés Celsius (au moins 60 pour la chaîne du chaud)."
    )
    integriteScelle = serializers.BooleanField(required=False, default=True, help_text="true si le scellé du colis est intact.")
    codeRemise = serializers.CharField(help_text="Code PIN communiqué par le client pour valider la remise.")


class IncidentCreateSerializer(serializers.Serializer):
    description = serializers.CharField(help_text="Description de l'incident rencontré pendant la livraison.")
    typeIncident = serializers.ChoiceField(
        required=False,
        default="RETARD",
        choices=["RETARD", "CLIENT_ABSENT", "COLIS_ENDOMMAGE", "NON_CONFORMITE_CHAINE_CHAUD", "AUTRE"],
        help_text="Catégorie de l'incident.",
    )
    repasIsole = serializers.BooleanField(
        required=False, default=False, help_text="true si le repas est perdu ou inutilisable, ce qui déclenche un remboursement."
    )


class LivraisonAnnulerSerializer(serializers.Serializer):
    motifAnnulation = serializers.CharField(required=False, allow_blank=True, help_text="Motif de l'annulation de la livraison.")
