"""Contrat OpenAPI du service Auth : chaque écriture documente son corps, chaque opération est décrite en français clair."""
import re

from django.test import SimpleTestCase
from drf_spectacular.generators import SchemaGenerator

CODE_INTERNE = re.compile(r"\b(UC|B)-\d")
ECRITURES = {"post", "put", "patch"}


class OpenApiContractTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.schema = SchemaGenerator().get_schema(request=None, public=True)

    def _operations(self):
        for path, methods in self.schema["paths"].items():
            for method, op in methods.items():
                if method in {"get", "post", "put", "patch", "delete"}:
                    yield path, method, op

    def test_chaque_operation_a_un_resume(self):
        for path, method, op in self._operations():
            self.assertTrue(op.get("summary", "").strip(), f"{method.upper()} {path} sans summary")

    def test_chaque_ecriture_a_un_corps_de_requete(self):
        sans_corps = {"/api/v1/admin/app-keys/{id_application}/rotate", "/api/v1/users/{id_utilisateur}/totp/reset"}
        for path, method, op in self._operations():
            if method in ECRITURES and not path.rstrip("/").endswith(tuple(p.rsplit("/", 1)[-1] for p in sans_corps)):
                self.assertIn("requestBody", op, f"{method.upper()} {path} sans requestBody")

    def test_aucun_code_interne_dans_les_textes(self):
        for path, method, op in self._operations():
            for champ in ("summary", "description"):
                self.assertIsNone(CODE_INTERNE.search(op.get(champ, "")), f"{method.upper()} {path} : code interne dans {champ}")
