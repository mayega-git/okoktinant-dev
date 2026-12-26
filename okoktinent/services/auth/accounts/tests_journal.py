"""R21 : le journal d'activite du service d'authentification est en ajout seul."""
from django.test import TestCase

from accounts.models import JournalActivite
from okok_common.audit import JournalImmuableError


class JournalImmuableTests(TestCase):
    def test_ajout_possible_modification_et_suppression_refusees(self):
        ligne = JournalActivite.objects.create(type_action="LOGIN_SUCCESS", adresse_ip="10.0.0.1")
        ligne.type_action = "AUTRE"
        for action in (ligne.save, ligne.delete,
                       lambda: JournalActivite.objects.filter(pk=ligne.pk).update(type_action="X"),
                       lambda: JournalActivite.objects.all().delete()):
            with self.assertRaises(JournalImmuableError):
                action()
        self.assertEqual(JournalActivite.objects.get().type_action, "LOGIN_SUCCESS")
