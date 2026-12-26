"""Serializers for Auth microservice."""
from __future__ import annotations

import re
from rest_framework import serializers

from .models import ApplicationClient, CompteUtilisateur, JournalActivite

PHONE_REGEX = re.compile(r"^\+?[0-9]{8,15}$")


class RegisterSerializer(serializers.Serializer):
    nom = serializers.CharField(max_length=100)
    prenom = serializers.CharField(max_length=100, required=False, default="", allow_blank=True)
    telephone = serializers.CharField(max_length=20)
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True)
    adresse = serializers.CharField(max_length=255, required=False, default="", allow_blank=True)
    motDePasse = serializers.CharField(min_length=8, max_length=128)
    confirmationMotDePasse = serializers.CharField(min_length=8, max_length=128, required=False, allow_blank=False)
    acceptePolitique = serializers.BooleanField(
        help_text="Consentement explicite au traitement des donnees personnelles (case non pre-cochee) : doit valoir true."
    )
    languePreferee = serializers.ChoiceField(choices=["fr", "en"], default="fr")

    def validate_telephone(self, value: str) -> str:
        if not PHONE_REGEX.match(value):
            raise serializers.ValidationError("Format de numéro de téléphone invalide.")
        return value

    def validate(self, attrs: dict) -> dict:
        confirm = attrs.get("confirmationMotDePasse")
        if confirm is not None and confirm != attrs["motDePasse"]:
            raise serializers.ValidationError({"confirmationMotDePasse": "Les mots de passe ne correspondent pas."})
        if attrs.get("acceptePolitique") is not True:
            raise serializers.ValidationError({"acceptePolitique": "L'acceptation de la politique de confidentialité est obligatoire."})
        return attrs


class ResendOtpSerializer(serializers.Serializer):
    telephone = serializers.CharField(max_length=20)

    def validate_telephone(self, value: str) -> str:
        if not PHONE_REGEX.match(value):
            raise serializers.ValidationError("Format de numéro de téléphone invalide.")
        return value


class VerifyOtpSerializer(serializers.Serializer):
    telephone = serializers.CharField(max_length=20)
    codeOtp = serializers.CharField(min_length=4, max_length=10)


class LoginSerializer(serializers.Serializer):
    telephone = serializers.CharField(max_length=20)
    motDePasse = serializers.CharField(max_length=128)


class ChangePasswordSerializer(serializers.Serializer):
    ancienMotDePasse = serializers.CharField(max_length=128)
    nouveauMotDePasse = serializers.CharField(min_length=8, max_length=128)
    confirmationMotDePasse = serializers.CharField(min_length=8, max_length=128, required=False)

    def validate(self, attrs: dict) -> dict:
        confirm = attrs.get("confirmationMotDePasse")
        if confirm is not None and confirm != attrs["nouveauMotDePasse"]:
            raise serializers.ValidationError({"confirmationMotDePasse": "Les mots de passe ne correspondent pas."})
        if attrs["nouveauMotDePasse"] == attrs["ancienMotDePasse"]:
            raise serializers.ValidationError({"nouveauMotDePasse": "Le nouveau mot de passe doit être différent de l'ancien."})
        return attrs


class RefreshSerializer(serializers.Serializer):
    refreshToken = serializers.CharField()


class LogoutSerializer(serializers.Serializer):
    refreshToken = serializers.CharField(required=False, allow_blank=True)


class ProfileOutSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="role.code_role", read_only=True)

    class Meta:
        model = CompteUtilisateur
        fields = [
            "id_utilisateur",
            "role",
            "nom",
            "prenom",
            "telephone",
            "email",
            "adresse",
            "photo_url",
            "statut_compte",
            "langue_preferee",
            "doit_changer_mdp",
            "date_inscription",
            "date_consentement",
            "version_politique",
        ]


class ExportJournalSerializer(serializers.ModelSerializer):
    class Meta:
        model = JournalActivite
        fields = ["type_action", "adresse_ip", "horodatage"]


class ExportDonneesSerializer(serializers.Serializer):
    """Export des donnees personnelles gardees par le service d'authentification (R47, droit d'acces)."""

    profil = ProfileOutSerializer()
    journal = ExportJournalSerializer(many=True)
    date_export = serializers.DateTimeField()
    autres_donnees = serializers.CharField()


class ProfilePatchSerializer(serializers.Serializer):
    nom = serializers.CharField(max_length=100, required=False)
    prenom = serializers.CharField(max_length=100, required=False, allow_blank=True)
    adresse = serializers.CharField(max_length=255, required=False, allow_blank=True)
    telephone = serializers.CharField(max_length=20, required=False)
    languePreferee = serializers.ChoiceField(choices=["fr", "en"], required=False, source="langue_preferee")

    def validate_telephone(self, value: str) -> str:
        if not PHONE_REGEX.match(value):
            raise serializers.ValidationError("Format de numéro de téléphone invalide.")
        return value


class DeleteAccountSerializer(serializers.Serializer):
    motDePasse = serializers.CharField(max_length=128)
    motif = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class StaffCreateSerializer(serializers.Serializer):
    role = serializers.CharField(max_length=24)
    nom = serializers.CharField(max_length=100)
    prenom = serializers.CharField(max_length=100, required=False, default="", allow_blank=True)
    telephone = serializers.CharField(max_length=20)
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True)
    adresse = serializers.CharField(max_length=255, required=False, default="", allow_blank=True)
    infosMetier = serializers.DictField(required=False, default=dict)

    def validate_telephone(self, value: str) -> str:
        if not PHONE_REGEX.match(value):
            raise serializers.ValidationError("Format de numéro de téléphone invalide.")
        return value


class StaffUpdateSerializer(serializers.Serializer):
    nom = serializers.CharField(max_length=100, required=False)
    prenom = serializers.CharField(max_length=100, required=False, allow_blank=True)
    telephone = serializers.CharField(max_length=20, required=False)
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True)
    adresse = serializers.CharField(max_length=255, required=False, allow_blank=True)

    def validate_telephone(self, value: str) -> str:
        if not PHONE_REGEX.match(value):
            raise serializers.ValidationError("Format de numéro de téléphone invalide.")
        return value


class StatutChangeSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["SUSPENDRE", "REACTIVER"])


class AppKeyCreateSerializer(serializers.Serializer):
    nom = serializers.CharField(max_length=100)
    description = serializers.CharField(max_length=255, required=False, default="", allow_blank=True)


class AppKeyOutSerializer(serializers.ModelSerializer):
    class Meta:
        model = ApplicationClient
        fields = [
            "id_application",
            "nom",
            "description",
            "prefixe_cle",
            "est_active",
            "date_creation",
            "date_derniere_utilisation",
            "date_revocation",
        ]


class AppKeyCreatedOutSerializer(AppKeyOutSerializer):
    cle = serializers.CharField(read_only=True)

    class Meta(AppKeyOutSerializer.Meta):
        fields = [*AppKeyOutSerializer.Meta.fields, "cle"]


class PasswordResetRequestSerializer(serializers.Serializer):
    identifiant = serializers.CharField(max_length=150, help_text="Téléphone (+2376...) ou adresse e-mail du compte.")


class PasswordResetConfirmSerializer(serializers.Serializer):
    identifiant = serializers.CharField(max_length=150, help_text="Le même téléphone ou e-mail qu'à la demande.")
    code = serializers.RegexField(r"^\d{6}$", help_text="Code à 6 chiffres reçu par e-mail (ou SMS).")
    nouveauMotDePasse = serializers.CharField(min_length=8, max_length=128)
