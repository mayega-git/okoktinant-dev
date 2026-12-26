from rest_framework import serializers

from .models import Paiement, Remboursement


class PaiementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Paiement
        fields = [
            "id_paiement",
            "id_commande_ref",
            "reference_transaction",
            "montant_fcfa",
            "devise",
            "mode_paiement",
            "operateur",
            "statut_paiement",
            "reference_operateur",
            "date_paiement",
        ]


class RemboursementSerializer(serializers.ModelSerializer):
    class Meta:
        model = Remboursement
        fields = ["id_remboursement", "paiement", "motif", "montant_rembourse_fcfa", "statut_remboursement", "date_demande", "date_traitement"]


class PaiementInitierSerializer(serializers.Serializer):
    idCommande = serializers.UUIDField(help_text="Identifiant de la commande à payer.")
    montantFcfa = serializers.DecimalField(
        max_digits=12, decimal_places=2, help_text="Montant à payer en francs CFA (strictement positif)."
    )
    operateur = serializers.ChoiceField(
        choices=["MTN_MOMO", "ORANGE_MONEY", "ESPECES", "SANDBOX"],
        default="SANDBOX",
        required=False,
        help_text="Moyen de paiement choisi par le client. ESPECES = paiement en espèces à la livraison.",
    )
    telPayeur = serializers.CharField(
        required=False, allow_blank=True, help_text="Numéro de téléphone Mobile Money du payeur (format +237...)."
    )
    idempotencyKey = serializers.UUIDField(
        required=False,
        help_text="Clé d'idempotence (UUID), alternative à l'en-tête Idempotency-Key.",
    )


class RemboursementAdminSerializer(serializers.Serializer):
    montantFcfa = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        help_text="Montant à rembourser. Si absent, le paiement est remboursé en totalité.",
    )
    motif = serializers.CharField(
        required=False, default="Remboursement admin", help_text="Raison du remboursement, conservée dans l'historique."
    )


class RemboursementInterneSerializer(serializers.Serializer):
    idCommande = serializers.UUIDField(help_text="Identifiant de la commande dont le paiement doit être remboursé.")
    motif = serializers.CharField(required=False, default="Annulation / incident", help_text="Raison du remboursement.")


class WebhookOperateurSerializer(serializers.Serializer):
    idEvenementOperateur = serializers.CharField(help_text="Identifiant unique de l'événement chez l'opérateur (anti-doublon).")
    referenceTransaction = serializers.CharField(help_text="Référence de transaction communiquée au client lors de l'initiation.")
    statut = serializers.CharField(help_text="Résultat du paiement selon l'opérateur (par exemple SUCCESSFUL ou FAILED).")
    montantFcfa = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False,
        help_text="Montant confirmé par l'opérateur, contrôlé côté serveur. Obligatoire quand statut vaut SUCCES.",
    )
    devise = serializers.CharField(required=False, help_text="Devise ISO 4217 ; si présente, doit être XAF.")
