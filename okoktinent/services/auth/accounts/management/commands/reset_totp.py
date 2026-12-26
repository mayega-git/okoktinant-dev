"""Retire le second facteur TOTP d'un administrateur (telephone perdu, DJANGO_SECRET_KEY changee).

Usage : python manage.py reset_totp +2376XXXXXXXX
L'administrateur reconfigurera son application d'authentification a sa prochaine connexion.
"""
from django.core.management.base import BaseCommand, CommandError

from accounts.models import CompteUtilisateur
from accounts.services import AuthService


class Command(BaseCommand):
    help = "Retire le second facteur TOTP d'un compte (il sera reconfiguré à la prochaine connexion)."

    def add_arguments(self, parser):
        parser.add_argument("telephone", help="Numéro du compte, ex. +237690000000")

    def handle(self, *args, **options):
        user = CompteUtilisateur.objects.filter(telephone=options["telephone"]).first()
        if not user:
            raise CommandError("Aucun compte pour ce numéro.")
        AuthService.reset_totp(id_utilisateur=str(user.id_utilisateur), acteur=None, ip="manage.py")
        self.stdout.write(self.style.SUCCESS("Second facteur retiré : à reconfigurer à la prochaine connexion."))
