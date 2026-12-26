import secrets

from django.db import migrations, models

import shop.models


def remplir_jetons(apps, schema_editor):
    Commande = apps.get_model("shop", "Commande")
    for cmd in Commande.objects.filter(jeton_suivi__isnull=True).only("id_commande"):
        Commande.objects.filter(pk=cmd.pk).update(jeton_suivi=secrets.token_urlsafe(24))


class Migration(migrations.Migration):
    dependencies = [("shop", "0002_produit_image_commande_adresse")]

    operations = [
        migrations.AddField(
            model_name="commande",
            name="jeton_suivi",
            field=models.CharField(blank=True, editable=False, max_length=64, null=True),
        ),
        migrations.RunPython(remplir_jetons, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="commande",
            name="jeton_suivi",
            field=models.CharField(
                blank=True, default=shop.models.generer_jeton_suivi, editable=False, max_length=64, null=True, unique=True
            ),
        ),
    ]
