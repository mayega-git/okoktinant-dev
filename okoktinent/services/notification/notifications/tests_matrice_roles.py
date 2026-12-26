"""R06 : refus par defaut, matrice des roles verifiee sur toutes les routes du service."""
from django.test import SimpleTestCase

from okok_common.matrice_roles import ecarts, matrice


class MatriceRolesTests(SimpleTestCase):
    def test_toutes_les_routes_declarent_leurs_permissions(self):
        self.assertTrue(matrice(), "aucune route DRF trouvee")
        self.assertEqual(ecarts(), [])
