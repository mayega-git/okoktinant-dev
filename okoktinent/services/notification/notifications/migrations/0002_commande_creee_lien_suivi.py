"""Ajoute le lien de suivi ({suivi}, R32) aux modeles COMMANDE_CREEE encore identiques au texte d'origine."""
from django.db import migrations

TEXTES = {
    "fr": (
        "OkokTinent : commande {reference} enregistrée ({montant} FCFA). Finalisez le paiement sous 15 min.",
        "OkokTinent : commande {reference} enregistrée ({montant} FCFA). Finalisez le paiement sous 15 min.{suivi}",
    ),
    "en": (
        "OkokTinent: order {reference} created ({montant} FCFA). Complete payment within 15 min.",
        "OkokTinent: order {reference} created ({montant} FCFA). Complete payment within 15 min.{suivi}",
    ),
}


def ajouter(apps, schema_editor):
    Modele = apps.get_model("notifications", "ModeleNotification")
    for langue, (ancien, nouveau) in TEXTES.items():
        Modele.objects.filter(code_evenement="COMMANDE_CREEE", langue=langue, corps_template=ancien).update(corps_template=nouveau)


def retirer(apps, schema_editor):
    Modele = apps.get_model("notifications", "ModeleNotification")
    for langue, (ancien, nouveau) in TEXTES.items():
        Modele.objects.filter(code_evenement="COMMANDE_CREEE", langue=langue, corps_template=nouveau).update(corps_template=ancien)


class Migration(migrations.Migration):
    dependencies = [("notifications", "0001_initial")]
    operations = [migrations.RunPython(ajouter, retirer)]
