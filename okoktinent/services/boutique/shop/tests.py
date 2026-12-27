import os
import uuid
from datetime import timedelta
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from django.core.management import call_command

from shop.models import Commande, EvenementOutbox, Fournisseur, Menu, Produit
from shop.services import OUTBOX_MAX_TENTATIVES, BoutiqueService

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIV = _KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
_PUB = _KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def _jwt(sub: str, role: str) -> str:
    now = timezone.now()
    return jwt.encode(
        {"iss": "okoktinent-auth", "sub": sub, "role": role, "jti": str(uuid.uuid4()), "token_type": "access", "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=15)).timestamp())},
        _PRIV,
        algorithm="RS256",
    )


@override_settings(JWT_PUBLIC_KEY=_PUB)
class BoutiqueEndpointsTests(APITestCase):
    @patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "s2s-btq"})
    @patch("shop.views.call_internal_service")
    @patch("shop.services.call_internal_service")
    def test_full_catalog_cart_promo_order_prep_avis_and_internal_flows(self, mock_svc_int, mock_view_int):
        admin_id = str(uuid.uuid4())
        fourn_id = str(uuid.uuid4())
        client_id = str(uuid.uuid4())

        # 1. Admin creates Accompagnement, Supplement, and Menu (cooked dish requires accomp)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        ra = self.client.post("/api/v1/menus/options", {"type": "ACCOMPAGNEMENT", "nom": "Bâton manioc", "poidsNetG": 150}, format="json")
        rs = self.client.post("/api/v1/menus/options", {"type": "SUPPLEMENT", "nom": "Sucre brun 5g", "prixFcfa": 200, "qteMaxParPlat": 2}, format="json")
        self.assertEqual(ra.status_code, 201)
        self.assertEqual(rs.status_code, 201)

        self.assertEqual(self.client.post("/api/v1/menus", {"nom": "Plat sans accomp", "categorie": "PLAT_CUISINE"}, format="json").status_code, 422)
        rm = self.client.post(
            "/api/v1/menus",
            {"nom": "Okok Sucré", "categorie": "PLAT_CUISINE", "accompagnements": [ra.data["id_accompagnement"]], "supplements": [rs.data["id_supplement"]]},
            format="json",
        )
        self.assertEqual(rm.status_code, 201)
        menu_id = rm.data["id_menu"]
        self.assertEqual(len(self.client.get("/api/v1/menus").data["data"]), 1)

        # 2. Internal fournisseur provisioning + CRUD produit + optimistic lock + soft delete RETIRE
        self.client.credentials()
        self.assertEqual(
            self.client.post("/internal/fournisseurs", {"idUtilisateur": fourn_id, "nomEtablissement": "Chez Mama", "telephone": "+237690111222"}, HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-btq", format="json").status_code,
            201,
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        rp = self.client.post("/api/v1/produits", {"idMenu": menu_id, "nom": "Okok Traditionnel", "prixFcfa": 2500, "poidsNetG": 250, "stockDisponible": 10}, format="json")
        self.assertEqual(rp.status_code, 201)
        prod_id = rp.data["id_produit"]
        self.assertEqual(self.client.post("/api/v1/produits", {"idMenu": menu_id, "nom": "Okok Traditionnel", "prixFcfa": 2500, "poidsNetG": 250, "stockDisponible": 5}, format="json").status_code, 409)
        self.assertEqual(self.client.patch(f"/api/v1/produits/{prod_id}", {"version": 99, "prixFcfa": 3000}, format="json").status_code, 409)
        self.assertEqual(self.client.patch(f"/api/v1/produits/{prod_id}", {"version": 1, "prixFcfa": 2500}, format="json").status_code, 200)

        # 3. Promotions (active 20% + scheduled + delete)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        now = timezone.now()
        r_promo = self.client.post(
            "/api/v1/promotions",
            {"nom": "Promo Pilote", "typeReduction": "POURCENTAGE", "valeur": 20, "dateDebut": (now - timedelta(hours=1)).isoformat(), "dateFin": (now + timedelta(days=2)).isoformat(), "produits": [prod_id]},
            format="json",
        )
        self.assertEqual(r_promo.status_code, 201)
        self.assertEqual(r_promo.data["statut"], "ACTIVE")

        # 4. Cart lines differentiate supplements  + delete line
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(client_id, 'CLIENT')}")
        c1 = self.client.post("/api/v1/panier/lignes", {"idProduit": prod_id, "idAccomp": ra.data["id_accompagnement"], "quantite": 1}, format="json")
        c2 = self.client.post("/api/v1/panier/lignes", {"idProduit": prod_id, "idAccomp": ra.data["id_accompagnement"], "quantite": 1, "supplements": [{"id_supplement": rs.data["id_supplement"], "quantite": 1}]}, format="json")
        self.assertEqual(c2.status_code, 200)
        self.assertEqual(len(c2.data["lignes"]), 2)
        del_line = c1.data["lignes"][0]["id_ligne_panier"]
        self.assertEqual(self.client.delete(f"/api/v1/panier/lignes/{del_line}").status_code, 200)

        # 5. Create order: server-authoritative zone fee & promo calculation + slot compensation
        def _liv_side_effect(url, **_kwargs):
            if "/zones/" in url:
                return (200, {"tarif_fcfa": 1000})
            if "/reserve" in url:
                return (409, {"detail": "Créneau complet."})
            return (200, {"ok": True})

        mock_svc_int.side_effect = _liv_side_effect
        self.assertEqual(
            self.client.post("/api/v1/commandes", {"modeRemise": "LIVRAISON", "idCreneau": str(uuid.uuid4()), "idZone": str(uuid.uuid4()), "telVisiteur": "+237690000111"}, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()), format="json").status_code,
            409,
        )
        self.assertEqual(Produit.objects.get(id_produit=prod_id).stock_disponible, 10)

        # R39 : zone non verifiee (Livraison injoignable) -> 503, jamais le tarif envoye par le client
        mock_svc_int.side_effect = lambda url, **_kw: (503, {}) if "/zones/" in url else (201, {"ok": True})
        self.assertEqual(
            self.client.post("/api/v1/commandes", {"modeRemise": "LIVRAISON", "idCreneau": str(uuid.uuid4()), "idZone": str(uuid.uuid4()), "telVisiteur": "+237690000111", "fraisLivraisonFcfa": 0}, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()), format="json").status_code,
            503,
        )
        self.assertEqual(Produit.objects.get(id_produit=prod_id).stock_disponible, 10)

        def _liv_ok(url, **_kwargs):
            if "/zones/" in url:
                return (200, {"tarif_fcfa": 1000})
            if "/reserve" in url:
                return (201, {"ok": True})
            return (200, {"ok": True})

        mock_svc_int.side_effect = _liv_ok
        ro = self.client.post(
            "/api/v1/commandes",
            {"modeRemise": "LIVRAISON", "idCreneau": str(uuid.uuid4()), "idZone": str(uuid.uuid4()), "telVisiteur": "+237690000111", "fraisLivraisonFcfa": 0},
            HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
            format="json",
        )
        self.assertEqual(ro.status_code, 201)
        # 2500 - 20% (500) + 200 (supp) + 1000 (zone fee from server) = 3200 FCFA
        self.assertEqual(ro.data["montant_total"], "3200")
        cmd_id = ro.data["id_commande"]

        # 6. Internal payment-confirmed + Verify PIN + Preparation PRETE -> auto-create Livraison + Status LIVREE
        self.client.credentials()
        self.assertEqual(
            self.client.get(f"/internal/clients/{client_id}/active-orders", HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-btq").data["hasActiveOrders"],
            True,
        )
        cmd_obj, pin = BoutiqueService.confirm_payment(id_commande=cmd_id, ref_tx="TX-1")
        self.assertEqual(cmd_obj.statut_commande, "CONFIRMEE")
        self.assertEqual(
            self.client.post(f"/internal/commandes/{cmd_id}/verify-pin", {"codePin": pin}, HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-btq", format="json").status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/internal/commandes/{cmd_id}/verify-pin", {"codePin": "9999"}, HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-btq", format="json").status_code,
            422,
        )

        # Client cannot cancel once EN_PREPARATION
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        mock_view_int.return_value = (201, {"id_livraison": str(uuid.uuid4())})
        self.assertEqual(self.client.patch(f"/api/v1/commandes/{cmd_id}/preparation", {"statut": "EN_PREPARATION"}, format="json").status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(client_id, 'CLIENT')}")
        self.assertEqual(self.client.post(f"/api/v1/commandes/{cmd_id}/annuler", {"motifAnnulation": "Trop tard"}, format="json").status_code, 409)

        # Transition to PRETE triggers internal Livraison creation, then internal status LIVREE
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        self.assertEqual(self.client.patch(f"/api/v1/commandes/{cmd_id}/preparation", {"statut": "PRETE"}, format="json").status_code, 200)
        self.assertTrue(any(c.args and c.args[0].endswith("/livraisons") for c in mock_svc_int.call_args_list))
        self.assertFalse(EvenementOutbox.objects.filter(type_evenement="LIVRAISON_A_CREER").exists())

        self.client.credentials()
        self.assertEqual(
            self.client.post(f"/internal/commandes/{cmd_id}/status", {"statut": "LIVREE"}, HTTP_X_INTERNAL_SERVICE_TOKEN="s2s-btq", format="json").status_code,
            200,
        )

        # 7. Avis (verified purchase, composite unique 409, admin delete)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(client_id, 'CLIENT')}")
        rav = self.client.post(f"/api/v1/produits/{prod_id}/avis", {"idCommande": cmd_id, "note": 5, "commentaire": "Excellent!"}, format="json")
        self.assertEqual(rav.status_code, 201)
        self.assertEqual(self.client.post(f"/api/v1/produits/{prod_id}/avis", {"idCommande": cmd_id, "note": 4}, format="json").status_code, 409)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        self.assertEqual(self.client.delete(f"/api/v1/produits/{prod_id}/avis?idAvis={rav.data['id_avis']}").status_code, 200)

    @patch("shop.services.call_internal_service")
    def test_expire_unpaid_orders_restores_stock_and_cancels_cleanly(self, mock_int):
        mock_int.return_value = (200, {"ok": True})
        admin_id, fourn_id, client_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        rm = self.client.post("/api/v1/menus", {"nom": "Feuilles", "categorie": "FEUILLES_CONDITIONNEES"}, format="json")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        rp = self.client.post("/api/v1/produits", {"idMenu": rm.data["id_menu"], "nom": "Feuilles 500g", "prixFcfa": 1500, "poidsNetG": 500, "stockDisponible": 4}, format="json")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(client_id, 'CLIENT')}")
        self.client.post("/api/v1/panier/lignes", {"idProduit": rp.data["id_produit"], "quantite": 2}, format="json")
        ro = self.client.post("/api/v1/commandes", {"modeRemise": "RETRAIT", "idCreneau": str(uuid.uuid4())}, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()), format="json")
        self.assertEqual(ro.status_code, 201)
        Commande.objects.filter(id_commande=ro.data["id_commande"]).update(expire_reservation_a=timezone.now() - timedelta(minutes=1))
        self.assertEqual(BoutiqueService.expire_unpaid_orders(), 1)
        p = Produit.objects.get(id_produit=rp.data["id_produit"])
        self.assertEqual(p.stock_disponible, 4)
        self.assertEqual(p.stock_reserve, 0)

    @patch.dict(os.environ, {"INTERNAL_SERVICE_TOKEN": "s2s-btq"})
    @patch("shop.views.call_internal_service")
    @patch("shop.services.call_internal_service")
    def test_frontend_evolutions_b01_to_b07_b11_b13_b16_b18(self, mock_svc_int, mock_view_int):
        # La route zones/{id} de Livraison repond 200 ; les reservations 201
        mock_svc_int.side_effect = lambda url, **_kw: (200 if "/zones/" in url else 201, {"tarif_fcfa": 1000})
        admin_id, fourn_id, client_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())

        # Menu + Produit image_url + ?mine=true + GET /produits/{id} + PATCH/DELETE menu
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        rm = self.client.post("/api/v1/menus", {"nom": "Menu B16", "categorie": "FEUILLES_CONDITIONNEES"}, format="json")
        menu_id = rm.data["id_menu"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        rp = self.client.post("/api/v1/produits", {"idMenu": menu_id, "nom": "Okok B16", "prixFcfa": 2000, "poidsNetG": 300, "stockDisponible": 5, "imageUrl": "https://cdn.cm/okok.jpg", "statutPublication": "BROUILLON"}, format="json")
        prod_id = rp.data["id_produit"]
        self.assertEqual(rp.data["image_url"], "https://cdn.cm/okok.jpg")

        # Public cannot see BROUILLON, owner sees ?mine=true & GET /produits/{id}
        self.client.credentials()
        self.assertEqual(self.client.get(f"/api/v1/produits/{prod_id}").status_code, 404)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        self.assertEqual(len(self.client.get("/api/v1/produits?mine=true").data["data"]), 1)
        self.assertEqual(self.client.get(f"/api/v1/produits/{prod_id}").status_code, 200)
        self.assertEqual(self.client.patch(f"/api/v1/produits/{prod_id}", {"statutPublication": "PUBLIE"}, format="json").status_code, 200)

        # Public reads published product
        self.client.credentials()
        r_pub = self.client.get(f"/api/v1/produits/{prod_id}")
        self.assertEqual(r_pub.status_code, 200)
        self.assertIn("accompagnements", r_pub.data)

        # Admin cannot delete menu with active product -> 409
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        self.assertEqual(self.client.delete(f"/api/v1/menus/{menu_id}").status_code, 409)
        self.assertEqual(self.client.patch(f"/api/v1/menus/{menu_id}", {"description": "Modifiée"}, format="json").status_code, 200)

        # Visitor adds to cart + PATCH quantite
        self.client.credentials()
        r_add = self.client.post("/api/v1/panier/lignes", {"idProduit": prod_id, "quantite": 3}, format="json")
        visitor_tok = r_add.data["jeton_visiteur"]
        line_id = r_add.data["lignes"][0]["id_ligne_panier"]
        r_upd = self.client.patch(f"/api/v1/panier/lignes/{line_id}", {"quantite": 1}, HTTP_X_VISITOR_TOKEN=visitor_tok, format="json")
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.data["lignes"][0]["quantite"], 1)
        # R37 : quantite au-dela de la borne par article -> 422 (avant meme le controle de stock)
        self.assertEqual(self.client.patch(f"/api/v1/panier/lignes/{line_id}", {"quantite": 99}, HTTP_X_VISITOR_TOKEN=visitor_tok, format="json").status_code, 422)

        # Visitor checkout with nomDestinataire/telDestinataire/adresseLivraison + visitor lookup
        ro = self.client.post(
            "/api/v1/commandes",
            {
                "modeRemise": "LIVRAISON",
                "idCreneau": str(uuid.uuid4()),
                "idZone": str(uuid.uuid4()),
                "nomDestinataire": "Aïcha N.",
                "telDestinataire": "+237690123456",
                "adresseLivraison": "Mvan carrefour Abbia",
                "repereLivraison": "Portail vert",
            },
            HTTP_X_VISITOR_TOKEN=visitor_tok,
            HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
            format="json",
        )
        self.assertEqual(ro.status_code, 201)
        cmd_id = ro.data["id_commande"]
        ref = ro.data["reference"]
        self.assertEqual(ro.data["adresse_livraison"], "Mvan carrefour Abbia")
        self.assertEqual(self.client.get(f"/api/v1/commandes/{cmd_id}").status_code, 404)
        # R32 : le telephone (meme avec la reference) n'ouvre plus la commande ; seul le jeton du lien de suivi le fait
        self.assertEqual(self.client.get(f"/api/v1/commandes/{cmd_id}?telephone=%2B237690123456").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/commandes/suivi?reference={ref}&telephone=%2B237690123456").status_code, 404)
        jeton = ro.data["jeton_suivi"]
        self.assertGreaterEqual(len(jeton), 32)
        self.assertEqual(self.client.get(f"/api/v1/commandes/{cmd_id}", HTTP_X_SUIVI_TOKEN=jeton).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/commandes/suivi", HTTP_X_SUIVI_TOKEN=jeton).data["id_commande"], cmd_id)
        self.assertNotIn("jeton_suivi", self.client.get(f"/api/v1/commandes/{cmd_id}", HTTP_X_SUIVI_TOKEN=jeton).data)

        # Supplier lists & reads orders containing their products (phone masked)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        r_flist = self.client.get("/api/v1/commandes")
        self.assertEqual(r_flist.status_code, 200)
        self.assertEqual(len(r_flist.data["data"]), 1)
        self.assertEqual(r_flist.data["data"][0]["tel_destinataire"], "")

        # Order -> Livraison & Paiement lookup + dashboards
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        mock_view_int.return_value = (404, {"detail": "None"})
        self.assertIsNone(self.client.get(f"/api/v1/commandes/{cmd_id}/livraison").data["id_livraison"])
        mock_view_int.return_value = (200, {"id_paiement": str(uuid.uuid4()), "statut_paiement": "EN_ATTENTE"})
        self.assertEqual(self.client.get(f"/api/v1/commandes/{cmd_id}/paiement").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/tableau-de-bord").status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        self.assertEqual(self.client.get("/api/v1/fournisseur/tableau-de-bord").status_code, 200)

        # Public product reviews + supplier/admin /avis list
        self.client.credentials()
        self.assertEqual(self.client.get(f"/api/v1/produits/{prod_id}/avis").data["summary"]["nombre_avis"], 0)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        self.assertEqual(self.client.get("/api/v1/avis").status_code, 200)


class OpenApiContractTests(APITestCase):
    """Garde-fou : le schema Boutique doit etre complet et lisible."""

    def test_every_write_operation_has_body_and_clean_french_docs(self):
        import re

        from drf_spectacular.generators import SchemaGenerator

        schema = SchemaGenerator().get_schema(request=None, public=True)
        self.assertTrue(schema["paths"])
        for path, methods in schema["paths"].items():
            for method, op in methods.items():
                if method not in {"get", "post", "put", "patch", "delete"}:
                    continue
                label = f"{method.upper()} {path}"
                self.assertTrue(op.get("summary"), f"summary manquant : {label}")
                text = f"{op.get('summary', '')} {op.get('description', '')}"
                self.assertIsNone(re.search(r"\b(UC|B|EF)-\d", text), f"code interne dans la doc : {label}")
                if method in {"post", "put", "patch"} and "/internal/" not in path:
                    self.assertIn("requestBody", op, f"requestBody manquant : {label}")


class SeedDemoTests(APITestCase):
    def test_seed_demo_needs_the_test_supplier_then_builds_catalogue_once(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from shop.models import Fournisseur, Menu

        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=open(os.devnull, "w"))
        Fournisseur.objects.create(id_utilisateur_ref=uuid.uuid4(), nom_etablissement="Test", telephone="+237699000002")
        call_command("seed_demo", stdout=open(os.devnull, "w"))
        call_command("seed_demo", stdout=open(os.devnull, "w"))
        self.assertEqual(Menu.objects.count(), 5)
        self.assertEqual(Produit.objects.filter(statut_publication="PUBLIE").count(), 5)
        r = self.client.get("/api/v1/produits")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data["data"]), 5)


@override_settings(JWT_PUBLIC_KEY=_PUB)
class SchedulerAndOutboxTests(APITestCase):
    """Expiration planifiee des commandes et rejeu des appels inter-services rates."""

    def _pending_order(self) -> str:
        admin_id, fourn_id, client_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(admin_id, 'ADMIN')}")
        rm = self.client.post("/api/v1/menus", {"nom": "Feuilles", "categorie": "FEUILLES_CONDITIONNEES"}, format="json")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(fourn_id, 'FOURNISSEUR')}")
        rp = self.client.post("/api/v1/produits", {"idMenu": rm.data["id_menu"], "nom": "Feuilles 500g", "prixFcfa": 1500, "poidsNetG": 500, "stockDisponible": 4}, format="json")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(client_id, 'CLIENT')}")
        self.client.post("/api/v1/panier/lignes", {"idProduit": rp.data["id_produit"], "quantite": 2}, format="json")
        ro = self.client.post("/api/v1/commandes", {"modeRemise": "RETRAIT", "idCreneau": str(uuid.uuid4())}, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()), format="json")
        self.assertEqual(ro.status_code, 201)
        self.client.credentials()
        self.produit_id = rp.data["id_produit"]
        return ro.data["id_commande"]

    @staticmethod
    def _urls(mock_int):
        return [c.args[0] for c in mock_int.call_args_list if c.args]

    @patch("shop.services.call_internal_service")
    def test_payment_confirms_slot_reservation(self, mock_int):
        mock_int.return_value = (200, {"ok": True})
        cmd_id = self._pending_order()
        BoutiqueService.confirm_payment(id_commande=cmd_id, ref_tx="TX-1")
        self.assertTrue(any(u.endswith(f"/creneaux/reservations/{cmd_id}/confirm") for u in self._urls(mock_int)))
        self.assertFalse(EvenementOutbox.objects.filter(type_evenement="CRENEAU_A_CONFIRMER").exists())

    @patch("shop.services.call_internal_service")
    def test_failed_slot_confirmation_is_replayed_until_success(self, mock_int):
        mock_int.return_value = (200, {"ok": True})
        cmd_id = self._pending_order()
        mock_int.return_value = (503, {})
        BoutiqueService.confirm_payment(id_commande=cmd_id, ref_tx="TX-1")
        evt = EvenementOutbox.objects.get(type_evenement="CRENEAU_A_CONFIRMER")
        self.assertEqual(evt.statut_publication, "EN_ATTENTE")

        self.assertEqual(BoutiqueService.replay_outbox(), 0)  # pas encore l'heure
        EvenementOutbox.objects.filter(pk=evt.pk).update(prochaine_tentative=timezone.now() - timedelta(seconds=1))
        self.assertEqual(BoutiqueService.replay_outbox(), 0)  # Livraison toujours en panne
        evt.refresh_from_db()
        self.assertEqual((evt.statut_publication, evt.nb_tentatives), ("EN_ATTENTE", 2))
        self.assertGreater(evt.prochaine_tentative, timezone.now() + timedelta(seconds=90))  # delai double

        mock_int.return_value = (200, {"ok": True})
        EvenementOutbox.objects.filter(pk=evt.pk).update(prochaine_tentative=timezone.now() - timedelta(seconds=1))
        self.assertEqual(BoutiqueService.replay_outbox(), 1)
        evt.refresh_from_db()
        self.assertEqual(evt.statut_publication, "PUBLIE")
        self.assertIsNotNone(evt.publie_a)

    @patch("shop.services.call_internal_service")
    def test_outbox_gives_up_after_max_attempts(self, mock_int):
        mock_int.return_value = (503, {})
        evt = EvenementOutbox.objects.create(
            type_evenement="CRENEAU_A_CONFIRMER", charge_json={"id_commande": str(uuid.uuid4())},
            nb_tentatives=OUTBOX_MAX_TENTATIVES - 1, prochaine_tentative=timezone.now() - timedelta(seconds=1),
        )
        with self.assertLogs("okok.boutique", level="ERROR"):
            BoutiqueService.replay_outbox()
        evt.refresh_from_db()
        self.assertEqual(evt.statut_publication, "ECHEC")

    @patch("shop.services.call_internal_service")
    def test_refund_replay_stops_on_client_error_and_retries_on_server_error(self, mock_int):
        past = timezone.now() - timedelta(seconds=1)
        a = EvenementOutbox.objects.create(type_evenement="REMBOURSEMENT_A_RELANCER", charge_json={"id_commande": str(uuid.uuid4()), "motif": "x"}, nb_tentatives=1, prochaine_tentative=past)
        mock_int.return_value = (409, {"detail": "Aucun paiement payé remboursable."})
        BoutiqueService.replay_outbox()
        a.refresh_from_db()
        self.assertEqual(a.statut_publication, "PUBLIE")
        self.assertEqual(mock_int.call_args.kwargs["payload"]["motif"], "x")

        b = EvenementOutbox.objects.create(type_evenement="REMBOURSEMENT_A_RELANCER", charge_json={"id_commande": str(uuid.uuid4()), "motif": "y"}, nb_tentatives=1, prochaine_tentative=past)
        mock_int.return_value = (503, {})
        BoutiqueService.replay_outbox()
        b.refresh_from_db()
        self.assertEqual(b.statut_publication, "EN_ATTENTE")

    @patch("shop.services.call_internal_service")
    def test_delivery_creation_not_replayed_for_order_no_longer_ready(self, mock_int):
        mock_int.return_value = (200, {"ok": True})
        cmd_id = self._pending_order()  # statut EN_ATTENTE_PAIEMENT, pas PRETE
        mock_int.reset_mock()
        evt = EvenementOutbox.objects.create(type_evenement="LIVRAISON_A_CREER", charge_json={"id_commande": cmd_id}, nb_tentatives=1, prochaine_tentative=timezone.now() - timedelta(seconds=1))
        BoutiqueService.replay_outbox()
        evt.refresh_from_db()
        self.assertEqual(evt.statut_publication, "PUBLIE")
        self.assertFalse(mock_int.called)

    @patch("shop.services.call_internal_service")
    def test_run_scheduler_once_expires_unpaid_orders(self, mock_int):
        mock_int.return_value = (200, {"ok": True})
        cmd_id = self._pending_order()
        Commande.objects.filter(id_commande=cmd_id).update(expire_reservation_a=timezone.now() - timedelta(minutes=1))
        call_command("run_scheduler", "--once")
        self.assertEqual(Commande.objects.get(id_commande=cmd_id).statut_commande, "EXPIREE")
        p = Produit.objects.get(id_produit=self.produit_id)
        self.assertEqual((p.stock_disponible, p.stock_reserve), (4, 0))
        self.assertTrue(any(u.endswith(f"/creneaux/reservations/{cmd_id}") for u in self._urls(mock_int)))


@override_settings(JWT_PUBLIC_KEY=_PUB)
class RestockStatusTests(APITestCase):
    """Un plat epuise doit redevenir publie quand son stock remonte."""

    def setUp(self):
        owner = str(uuid.uuid4())
        fournisseur = Fournisseur.objects.create(id_utilisateur_ref=owner, nom_etablissement="F", telephone="+237690000001")
        menu = Menu.objects.create(nom="M", categorie="OKOK")
        self.prod = Produit.objects.create(
            menu=menu, fournisseur=fournisseur, nom="P", prix_fcfa=1500, poids_net_g=300,
            stock_disponible=0, statut_publication="INDISPONIBLE",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {_jwt(owner, 'FOURNISSEUR')}")

    def _patch(self, status_before, stock_before, payload):
        Produit.objects.filter(pk=self.prod.pk).update(statut_publication=status_before, stock_disponible=stock_before)
        r = self.client.patch(f"/api/v1/produits/{self.prod.pk}", payload, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.prod.refresh_from_db()
        return self.prod.statut_publication

    def test_restock_republishes_sold_out_product(self):
        self.assertEqual(self._patch("INDISPONIBLE", 0, {"stockDisponible": 50}), "PUBLIE")

    def test_price_change_resending_same_stock_keeps_manual_unavailability(self):
        self.assertEqual(self._patch("INDISPONIBLE", 8, {"stockDisponible": 8, "prixFcfa": 2000}), "INDISPONIBLE")

    def test_draft_stays_draft(self):
        self.assertEqual(self._patch("BROUILLON", 0, {"stockDisponible": 50}), "BROUILLON")

    def test_explicit_status_wins(self):
        self.assertEqual(self._patch("INDISPONIBLE", 0, {"stockDisponible": 50, "statutPublication": "INDISPONIBLE"}), "INDISPONIBLE")
