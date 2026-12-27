"""REST & /internal/* views for Boutique microservice (incl. commandes, produits, avis, tableaux de bord)."""
from __future__ import annotations

import hmac
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, F, Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from okok_common.audit import noter_avant
from okok_common.events import call_internal_service, publish_domain_event
from okok_common.exceptions import (
    ConflictProblem,
    ForbiddenProblem,
    NotFoundProblem,
    UnauthorizedProblem,
    UnprocessableProblem,
    parse_bool_strict,
    require_decimal,
    require_int,
    require_uuid,
)
from okok_common.pagination import paginate_queryset_response
from okok_common.permissions import IsInternalService, require_roles
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import ia
from .models import (
    Accompagnement,
    Avis,
    Commande,
    EvenementOutbox,
    Fournisseur,
    HistoriqueStatutCommande,
    LigneCommande,
    LignePanier,
    Menu,
    MenuAccompagnement,
    MenuSupplement,
    OffreMenu,
    OffreProduit,
    OffrePromotionnelle,
    Panier,
    Produit,
    Supplement,
)
from .serializers import (
    AccompagnementSerializer,
    AvisPublicSerializer,
    AvisSerializer,
    CommandeCreeeSerializer,
    CommandeSerializer,
    LignePanierSerializer,
    MenuSerializer,
    ProduitDetailSerializer,
    ProduitSerializer,
    PromotionSerializer,
    SupplementSerializer,
)
from .services import (
    OUTBOX_LIVRAISON_A_CREER,
    BoutiqueService,
    normalize_supplements,
    request_delivery_creation,
    resolve_or_create_panier,
    schedule_outbox_retry,
)


def _identity_from_request(request):
    uid = str(request.user.id) if getattr(request.user, "is_authenticated", False) else None
    visitor = request.headers.get("X-Visitor-Token")
    return uid, visitor


def _is_admin(request) -> bool:
    return bool(getattr(request.user, "is_authenticated", False) and getattr(request.user, "role", "").upper() == "ADMIN")


class MenusView(APIView):
    def get_permissions(self):
        return [require_roles("ADMIN")()] if self.request.method == "POST" else [AllowAny()]

    def get(self, request):
        include_inactive = request.query_params.get("inclureInactifs", "").lower() == "true"
        if include_inactive and not _is_admin(request):
            raise ForbiddenProblem("Paramètre inclureInactifs réservé à l'administrateur.")
        qs = Menu.objects.all() if include_inactive else Menu.objects.filter(statut="ACTIF")
        qs = qs.prefetch_related("menu_accompagnements__accompagnement", "menu_supplements__supplement")
        return paginate_queryset_response(qs, request, MenuSerializer)

    @transaction.atomic
    def post(self, request):
        nom = str(request.data.get("nom", "")).strip()
        if not nom:
            raise UnprocessableProblem("Nom du menu requis.")
        if Menu.objects.filter(nom__iexact=nom).exists():
            raise ConflictProblem("Un menu portant ce nom existe déjà.")
        categorie = str(request.data.get("categorie", "PLAT_CUISINE")).upper()
        if categorie not in ("FEUILLES_CONDITIONNEES", "PLAT_CUISINE", "OKOK"):
            raise UnprocessableProblem("Catégorie invalide (FEUILLES_CONDITIONNEES, PLAT_CUISINE ou OKOK).")

        accomp_ids = request.data.get("accompagnements", []) or []
        supp_ids = request.data.get("supplements", []) or []
        if categorie == "PLAT_CUISINE" and not accomp_ids:
            raise UnprocessableProblem("Un menu plat cuisiné requiert au moins un accompagnement.")

        menu = Menu.objects.create(
            nom=nom,
            categorie=categorie,
            description=request.data.get("description", ""),
            image_url=request.data.get("imageUrl", ""),
        )
        for aid in accomp_ids:
            a_uuid = require_uuid(aid, "accompagnements")
            acc = Accompagnement.objects.filter(id_accompagnement=a_uuid, actif=True).first()
            if not acc:
                raise NotFoundProblem(f"Accompagnement {a_uuid} introuvable.")
            MenuAccompagnement.objects.get_or_create(menu=menu, accompagnement=acc)
        for sid in supp_ids:
            s_uuid = require_uuid(sid, "supplements")
            supp = Supplement.objects.filter(id_supplement=s_uuid).first()
            if not supp:
                raise NotFoundProblem(f"Supplément {s_uuid} introuvable.")
            MenuSupplement.objects.get_or_create(menu=menu, supplement=supp)
        return Response(MenuSerializer(menu).data, status=status.HTTP_201_CREATED)


class MenuDetailView(APIView):
    """Édition et suppression d'un menu (ADMIN)."""

    permission_classes = [require_roles("ADMIN")]

    @transaction.atomic
    def patch(self, request, id_menu: str):
        menu = Menu.objects.select_for_update().filter(id_menu=id_menu).first()
        if not menu:
            raise NotFoundProblem("Menu introuvable.")
        if "nom" in request.data:
            new_nom = str(request.data["nom"]).strip()
            if not new_nom:
                raise UnprocessableProblem("Nom du menu invalide.")
            if Menu.objects.filter(nom__iexact=new_nom).exclude(id_menu=menu.id_menu).exists():
                raise ConflictProblem("Un autre menu porte déjà ce nom.")
            menu.nom = new_nom
        if "categorie" in request.data:
            cat = str(request.data["categorie"]).upper()
            if cat not in ("FEUILLES_CONDITIONNEES", "PLAT_CUISINE", "OKOK"):
                raise UnprocessableProblem("Catégorie invalide.")
            menu.categorie = cat
        if "description" in request.data:
            menu.description = str(request.data["description"])
        if "imageUrl" in request.data:
            menu.image_url = str(request.data["imageUrl"])
        if "statut" in request.data:
            st = str(request.data["statut"]).upper()
            if st not in ("ACTIF", "INACTIF", "RETIRE"):
                raise UnprocessableProblem("Statut menu invalide (ACTIF, INACTIF, RETIRE).")
            menu.statut = st
        menu.save()

        if "accompagnements" in request.data:
            accomp_ids = request.data.get("accompagnements") or []
            if menu.categorie == "PLAT_CUISINE" and not accomp_ids:
                raise UnprocessableProblem("Un menu plat cuisiné requiert au moins un accompagnement.")
            MenuAccompagnement.objects.filter(menu=menu).delete()
            for aid in accomp_ids:
                acc = Accompagnement.objects.filter(id_accompagnement=require_uuid(aid, "accompagnements"), actif=True).first()
                if not acc:
                    raise NotFoundProblem("Accompagnement introuvable.")
                MenuAccompagnement.objects.create(menu=menu, accompagnement=acc)
        if "supplements" in request.data:
            MenuSupplement.objects.filter(menu=menu).delete()
            for sid in (request.data.get("supplements") or []):
                supp = Supplement.objects.filter(id_supplement=require_uuid(sid, "supplements")).first()
                if not supp:
                    raise NotFoundProblem("Supplément introuvable.")
                MenuSupplement.objects.create(menu=menu, supplement=supp)
        return Response(MenuSerializer(menu).data, status=status.HTTP_200_OK)

    @transaction.atomic
    def delete(self, _request, id_menu: str):
        menu = Menu.objects.select_for_update().filter(id_menu=id_menu).first()
        if not menu:
            raise NotFoundProblem("Menu introuvable.")
        if Produit.objects.filter(menu=menu).exclude(statut_publication__in=("RETIRE", "SUPPRIME")).exists():
            raise ConflictProblem("Suppression impossible : des produits issus de ce menu sont encore actifs.")
        menu.statut = "RETIRE"
        menu.save(update_fields=["statut"])
        return Response({"ok": True}, status=status.HTTP_200_OK)


class MenuOptionsView(APIView):
    def get_permissions(self):
        return [require_roles("ADMIN")()] if self.request.method == "POST" else [AllowAny()]

    def get(self, _request):
        return Response(
            {
                "accompagnements": AccompagnementSerializer(Accompagnement.objects.filter(actif=True), many=True).data,
                "supplements": SupplementSerializer(Supplement.objects.all(), many=True).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        kind = str(request.data.get("type", "")).upper()
        nom = str(request.data.get("nom", "")).strip()
        if not nom:
            raise UnprocessableProblem("Nom requis.")
        if kind == "ACCOMPAGNEMENT":
            poids = require_int(request.data.get("poidsNetG", 150), "poidsNetG", min_val=1)
            obj = Accompagnement.objects.create(nom=nom, poids_net_g=poids)
            return Response(AccompagnementSerializer(obj).data, status=status.HTTP_201_CREATED)
        if kind == "SUPPLEMENT":
            prix = require_decimal(request.data.get("prixFcfa"), "prixFcfa", allow_zero=False)
            qte_max = require_int(request.data.get("qteMaxParPlat", 3), "qteMaxParPlat", min_val=1)
            obj = Supplement.objects.create(
                nom=nom,
                unite=str(request.data.get("unite", "portion")),
                prix_fcfa=prix,
                qte_max_par_plat=qte_max,
            )
            return Response(SupplementSerializer(obj).data, status=status.HTTP_201_CREATED)
        raise UnprocessableProblem("Champ 'type' requis (ACCOMPAGNEMENT ou SUPPLEMENT).")


class ProduitsListCreateView(APIView):
    def get_permissions(self):
        return [require_roles("FOURNISSEUR", "ADMIN")()] if self.request.method == "POST" else [AllowAny()]

    def get(self, request):
        qs = Produit.objects.select_related("menu", "fournisseur").exclude(statut_publication__in=("SUPPRIME", "RETIRE"))
        if request.query_params.get("mine", "").lower() == "true":
            if not getattr(request.user, "is_authenticated", False):
                return Response(
                    {"type": "https://okoktinent.cm/errors/unauthorized", "title": "Unauthorized", "status": 401, "detail": "Authentification requise pour ?mine=true."},
                    status=status.HTTP_401_UNAUTHORIZED,
                    content_type="application/problem+json",
                )
            if getattr(request.user, "role", "").upper() not in ("FOURNISSEUR", "ADMIN"):
                raise ForbiddenProblem("Filtre mine=true réservé au fournisseur.")
            if request.user.role.upper() == "FOURNISSEUR":
                qs = qs.filter(fournisseur__id_utilisateur_ref=request.user.id)
        else:
            qs = qs.exclude(statut_publication="BROUILLON")

        if cat := request.query_params.get("categorie"):
            qs = qs.filter(menu__categorie__iexact=cat)
        if request.query_params.get("disponible", "").lower() == "true":
            qs = qs.filter(stock_disponible__gt=0, statut_publication="PUBLIE")
        return paginate_queryset_response(qs, request, ProduitSerializer)

    def post(self, request):
        menu_id = require_uuid(request.data.get("idMenu"), "idMenu")
        menu = Menu.objects.filter(id_menu=menu_id, statut="ACTIF").first()
        if not menu:
            raise NotFoundProblem("Menu parent introuvable.")

        fournisseur, _ = Fournisseur.objects.get_or_create(
            id_utilisateur_ref=request.user.id,
            defaults={"nom_etablissement": "Fournisseur OkokTinent", "telephone": "+237600000000"},
        )
        prix = require_decimal(request.data.get("prixFcfa"), "prixFcfa", allow_zero=False)
        poids = require_int(request.data.get("poidsNetG"), "poidsNetG", min_val=1)
        stock = require_int(request.data.get("stockDisponible", 0), "stockDisponible", min_val=0)
        seuil = require_int(request.data.get("stockSeuilCritique", 5), "stockSeuilCritique", min_val=0)
        nom = str(request.data.get("nom") or menu.nom).strip()
        if not nom:
            raise UnprocessableProblem("Nom du produit requis.")
        if Produit.objects.filter(fournisseur=fournisseur, nom__iexact=nom).exclude(statut_publication__in=("SUPPRIME", "RETIRE")).exists():
            raise ConflictProblem("Vous possédez déjà un produit actif avec ce nom.")

        req_statut = str(request.data.get("statutPublication", "")).upper()
        if req_statut == "BROUILLON":
            statut_pub = "BROUILLON"
        else:
            statut_pub = "PUBLIE" if stock > 0 else "INDISPONIBLE"

        prod = Produit.objects.create(
            menu=menu,
            fournisseur=fournisseur,
            nom=nom,
            prix_fcfa=prix,
            poids_net_g=poids,
            unite_vente=str(request.data.get("uniteVente", "PLAT")),
            composition=str(request.data.get("composition", "")),
            allergenes=str(request.data.get("allergenes", "")),
            image_url=str(request.data.get("imageUrl", "")),
            stock_disponible=stock,
            stock_seuil_critique=seuil,
            statut_publication=statut_pub,
        )
        return Response(ProduitDetailSerializer(prod).data, status=status.HTTP_201_CREATED)


class ProduitDetailView(APIView):
    def get_permissions(self):
        return [AllowAny()] if self.request.method == "GET" else [require_roles("FOURNISSEUR", "ADMIN")()]

    def get(self, request, id_produit: str):
        prod = (
            Produit.objects.select_related("fournisseur", "menu")
            .prefetch_related("menu__menu_accompagnements__accompagnement", "menu__menu_supplements__supplement")
            .filter(id_produit=id_produit)
            .exclude(statut_publication__in=("SUPPRIME", "RETIRE"))
            .first()
        )
        if not prod:
            raise NotFoundProblem("Produit introuvable.")
        if prod.statut_publication == "BROUILLON":
            uid = str(request.user.id) if getattr(request.user, "is_authenticated", False) else None
            is_owner = uid and (str(prod.fournisseur.id_utilisateur_ref) == uid or _is_admin(request))
            if not is_owner:
                raise NotFoundProblem("Produit introuvable.")
        return Response(ProduitDetailSerializer(prod).data, status=status.HTTP_200_OK)

    def _get_owned_product(self, id_produit: str, request, *, lock: bool = False) -> Produit:
        qs = Produit.objects.select_related("fournisseur", "menu").filter(id_produit=id_produit).exclude(statut_publication__in=("SUPPRIME", "RETIRE"))
        if lock:
            qs = qs.select_for_update()
        prod = qs.first()
        if not prod:
            raise NotFoundProblem("Produit introuvable.")
        if request.user.role.upper() != "ADMIN" and str(prod.fournisseur.id_utilisateur_ref) != str(request.user.id):
            raise ForbiddenProblem("Ce produit appartient à un autre fournisseur.")
        return prod

    @transaction.atomic
    def patch(self, request, id_produit: str):
        prod = self._get_owned_product(str(id_produit), request, lock=True)
        noter_avant(request, {"prix_fcfa": prod.prix_fcfa, "statut": getattr(prod, "statut", ""), "version": prod.version})
        client_version = request.data.get("version")
        if client_version is not None:
            parsed_ver = require_int(client_version, "version", min_val=1)
            if parsed_ver != prod.version:
                raise ConflictProblem("Modification concurrente détectée sur le produit.")

        if "prixFcfa" in request.data:
            prod.prix_fcfa = require_decimal(request.data["prixFcfa"], "prixFcfa", allow_zero=False)
        if "poidsNetG" in request.data:
            prod.poids_net_g = require_int(request.data["poidsNetG"], "poidsNetG", min_val=1)
        if "stockDisponible" in request.data:
            ancien_stock = prod.stock_disponible
            prod.stock_disponible = require_int(request.data["stockDisponible"], "stockDisponible", min_val=0)
            if prod.stock_disponible == 0:
                prod.statut_publication = "INDISPONIBLE"
            elif prod.stock_disponible > ancien_stock and prod.statut_publication == "INDISPONIBLE":
                # Reassort : le formulaire renvoie toujours le stock, seule une hausse republie.
                prod.statut_publication = "PUBLIE"
        if "stockSeuilCritique" in request.data:
            prod.stock_seuil_critique = require_int(request.data["stockSeuilCritique"], "stockSeuilCritique", min_val=0)
        if "nom" in request.data:
            prod.nom = str(request.data["nom"]).strip() or prod.nom
        if "composition" in request.data:
            prod.composition = str(request.data["composition"])
        if "allergenes" in request.data:
            prod.allergenes = str(request.data["allergenes"])
        if "imageUrl" in request.data:
            prod.image_url = str(request.data["imageUrl"])
        if "uniteVente" in request.data:
            prod.unite_vente = str(request.data["uniteVente"])
        if "statutPublication" in request.data:
            st = str(request.data["statutPublication"]).upper()
            if st not in ("BROUILLON", "PUBLIE", "INDISPONIBLE", "RETIRE", "SUPPRIME"):
                raise UnprocessableProblem("statutPublication invalide.")
            prod.statut_publication = st

        prod.version += 1
        prod.save()
        if prod.stock_disponible <= prod.stock_seuil_critique:
            publish_domain_event(
                "events:notification",
                {
                    "id_evenement_source": f"stock:{prod.id_produit}:v{prod.version}",
                    "code_evenement": "ALERTE_STOCK_BAS",
                    "id_utilisateur_ref": str(prod.fournisseur.id_utilisateur_ref),
                    "canal": "IN_APP",
                    "contact_destinataire": prod.fournisseur.telephone,
                    "langue": "fr",
                    "variables": {"produit": prod.nom, "stock": prod.stock_disponible},
                },
            )
        return Response(ProduitDetailSerializer(prod).data, status=status.HTTP_200_OK)

    @transaction.atomic
    def delete(self, request, id_produit: str):
        prod = self._get_owned_product(str(id_produit), request, lock=True)
        LignePanier.objects.filter(produit=prod).delete()
        prod.statut_publication = "RETIRE"
        prod.save(update_fields=["statut_publication"])
        return Response({"ok": True}, status=status.HTTP_200_OK)


class PromotionsView(APIView):
    def get_permissions(self):
        return [require_roles("ADMIN")()] if self.request.method == "POST" else [AllowAny()]

    def get(self, request):
        qs = OffrePromotionnelle.objects.all()
        if statut := request.query_params.get("statut"):
            qs = qs.filter(statut=statut.upper())
        return paginate_queryset_response(qs, request, PromotionSerializer)

    @transaction.atomic
    def post(self, request):
        prod_ids = request.data.get("produits", []) or []
        menu_ids = request.data.get("menus", []) or []
        if (prod_ids and menu_ids) or (not prod_ids and not menu_ids):
            raise UnprocessableProblem("Une promotion cible des produits OU des menus.")

        nom = str(request.data.get("nom", "")).strip()
        if not nom:
            raise UnprocessableProblem("Nom de l'offre promotionnelle requis.")
        type_red = str(request.data.get("typeReduction", "")).upper()
        if type_red not in ("POURCENTAGE", "MONTANT_FIXE"):
            raise UnprocessableProblem("typeReduction invalide (POURCENTAGE ou MONTANT_FIXE).")
        valeur = require_decimal(request.data.get("valeur"), "valeur", allow_zero=False)
        if type_red == "POURCENTAGE" and valeur > 100:
            raise UnprocessableProblem("Le pourcentage de réduction doit être <= 100.")

        # dateDebut est facultative (Swagger) : sans elle, l'offre commence tout de suite.
        brut_debut = request.data.get("dateDebut")
        dt_debut = parse_datetime(str(brut_debut)) if brut_debut not in (None, "") else timezone.now()
        dt_fin = parse_datetime(str(request.data.get("dateFin", "")))
        if not dt_debut or not dt_fin or dt_fin <= dt_debut:
            raise UnprocessableProblem("Plage dateDebut/dateFin invalide (dateFin > dateDebut requis).")
        if timezone.is_naive(dt_debut):
            dt_debut = timezone.make_aware(dt_debut)
        if timezone.is_naive(dt_fin):
            dt_fin = timezone.make_aware(dt_fin)

        statut_initial = "PROGRAMMEE" if dt_debut > timezone.now() else "ACTIVE"
        offre = OffrePromotionnelle.objects.create(
            nom=nom,
            type_reduction=type_red,
            valeur=valeur,
            date_debut=dt_debut,
            date_fin=dt_fin,
            statut=statut_initial,
        )
        for pid in prod_ids:
            p_uuid = require_uuid(pid, "produits")
            p = Produit.objects.filter(id_produit=p_uuid).exclude(statut_publication__in=("SUPPRIME", "RETIRE")).first()
            if not p:
                raise NotFoundProblem(f"Produit {p_uuid} introuvable ou retiré.")
            OffreProduit.objects.create(offre=offre, produit=p)
        for mid in menu_ids:
            m_uuid = require_uuid(mid, "menus")
            m = Menu.objects.filter(id_menu=m_uuid, statut="ACTIF").first()
            if not m:
                raise NotFoundProblem(f"Menu {m_uuid} introuvable.")
            OffreMenu.objects.create(offre=offre, menu=m)
        return Response(PromotionSerializer(offre).data, status=status.HTTP_201_CREATED)


class PromotionDetailView(APIView):
    permission_classes = [require_roles("ADMIN")]

    def delete(self, _request, id_offre: str):
        offre = OffrePromotionnelle.objects.filter(id_offre=id_offre).first()
        if not offre:
            raise NotFoundProblem("Promotion introuvable.")
        offre.statut = "ANNULEE"
        offre.save(update_fields=["statut"])
        return Response({"ok": True}, status=status.HTTP_200_OK)


def _panier_response_payload(panier: Panier) -> dict:
    lignes = panier.lignes.select_related("produit", "accompagnement").all()
    return {
        "id_panier": str(panier.id_panier),
        "jeton_visiteur": str(panier.jeton_visiteur),
        "lignes": LignePanierSerializer(lignes, many=True).data,
    }


class PanierLignesView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        uid, visitor = _identity_from_request(request)
        panier = resolve_or_create_panier(uid, visitor)
        return Response(_panier_response_payload(panier))

    @transaction.atomic
    def post(self, request):
        uid, visitor = _identity_from_request(request)
        panier_base = resolve_or_create_panier(uid, visitor)
        panier = Panier.objects.select_for_update().get(id_panier=panier_base.id_panier)
        prod_uuid = require_uuid(request.data.get("idProduit"), "idProduit")
        qte = require_int(request.data.get("quantite", 1), "quantite", min_val=1, max_val=_quantite_max())
        prod = Produit.objects.select_related("menu").filter(id_produit=prod_uuid, statut_publication="PUBLIE").first()
        if not prod or prod.stock_disponible < qte:
            raise ConflictProblem("Produit indisponible ou stock insuffisant.")

        acc_obj = None
        if raw_acc := request.data.get("idAccomp"):
            acc_uuid = require_uuid(raw_acc, "idAccomp")
            link = MenuAccompagnement.objects.select_related("accompagnement").filter(
                menu=prod.menu, accompagnement_id=acc_uuid, accompagnement__actif=True
            ).first()
            if not link:
                raise UnprocessableProblem("Accompagnement invalide pour ce menu.")
            acc_obj = link.accompagnement

        menu_supps = {
            str(ms.supplement_id): ms.supplement
            for ms in MenuSupplement.objects.select_related("supplement").filter(menu=prod.menu)
        }
        norm_supps = normalize_supplements(request.data.get("supplements", []), menu_supps)

        lp = None
        for candidate in LignePanier.objects.filter(panier=panier, produit=prod, accompagnement=acc_obj):
            if (candidate.supplements_json or []) == norm_supps:
                lp = candidate
                break

        if lp:
            if lp.quantite + qte > _quantite_max():
                raise UnprocessableProblem(f"Au plus {_quantite_max()} unités par article.")
            if lp.quantite + qte > prod.stock_disponible:
                raise ConflictProblem("Quantité cumulée supérieure au stock disponible.")
            lp.quantite += qte
            lp.save(update_fields=["quantite"])
        else:
            if LignePanier.objects.filter(panier=panier).count() >= int(getattr(settings, "PANIER_LIGNES_MAX", 30)):
                raise UnprocessableProblem("Panier plein : retirez un article avant d'en ajouter un autre.")
            LignePanier.objects.create(
                panier=panier,
                produit=prod,
                accompagnement=acc_obj,
                quantite=qte,
                supplements_json=norm_supps,
            )

        return Response(_panier_response_payload(panier))


def _quantite_max() -> int:
    """R37 : quantite bornee par ligne de panier (en plus du stock)."""
    return int(getattr(settings, "QUANTITE_MAX_PAR_ARTICLE", 20))


class PanierLigneDetailView(APIView):
    permission_classes = [AllowAny]

    @transaction.atomic
    def patch(self, request, id_ligne: str):
        """Fixe la quantité exacte (>= 1) d'une ligne de panier (0 refusé en 422, utiliser DELETE)."""
        uid, visitor = _identity_from_request(request)
        panier_base = resolve_or_create_panier(uid, visitor)
        panier = Panier.objects.select_for_update().get(id_panier=panier_base.id_panier)
        lp = LignePanier.objects.select_for_update().select_related("produit").filter(
            id_ligne_panier=id_ligne, panier=panier
        ).first()
        if not lp:
            raise NotFoundProblem("Ligne de panier introuvable.")
        qte = require_int(request.data.get("quantite"), "quantite", min_val=1, max_val=_quantite_max())
        if lp.produit.statut_publication != "PUBLIE" or qte > lp.produit.stock_disponible:
            raise ConflictProblem("Stock disponible insuffisant pour cette quantité.")
        lp.quantite = qte
        lp.save(update_fields=["quantite"])
        return Response(_panier_response_payload(panier), status=status.HTTP_200_OK)

    def delete(self, request, id_ligne: str):
        uid, visitor = _identity_from_request(request)
        panier = resolve_or_create_panier(uid, visitor)
        deleted, _ = LignePanier.objects.filter(id_ligne_panier=id_ligne, panier=panier).delete()
        if not deleted:
            raise NotFoundProblem("Ligne de panier introuvable.")
        return Response({"ok": True}, status=status.HTTP_200_OK)


class CommandesView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [AllowAny()]

    def get(self, request):
        role = request.user.role.upper()
        qs = Commande.objects.prefetch_related("lignes__supplements", "historiques").all()
        hide_phone = False
        if role == "ADMIN":
            pass
        elif role == "FOURNISSEUR":
            qs = qs.filter(lignes__produit__fournisseur__id_utilisateur_ref=request.user.id).distinct()
            hide_phone = True
        else:
            qs = qs.filter(id_client_ref=request.user.id)

        if st := request.query_params.get("statut"):
            qs = qs.filter(statut_commande=st.upper())
        return paginate_queryset_response(
            qs,
            request,
            CommandeSerializer,
            serializer_context={"request": request, "hide_phone": hide_phone},
        )

    def post(self, request):
        idemp_key = request.headers.get("Idempotency-Key") or request.data.get("idempotencyKey")
        if not idemp_key:
            raise UnprocessableProblem("En-tête Idempotency-Key requis.")
        uid, visitor = _identity_from_request(request)
        canal = str(request.data.get("canalVente", "EN_LIGNE")).upper()
        role = getattr(request.user, "role", "").upper() if getattr(request.user, "is_authenticated", False) else ""
        if canal == "VENTE_DIRECTE" and role not in ("FOURNISSEUR", "ADMIN"):
            raise ForbiddenProblem("Seul un fournisseur ou administrateur peut enregistrer une VENTE_DIRECTE.")

        frais = require_int(request.data.get("fraisLivraisonFcfa", 0), "fraisLivraisonFcfa", min_val=0)
        nom_dest = str(request.data.get("nomDestinataire") or request.data.get("nomVisiteur") or "")
        tel_dest = str(request.data.get("telDestinataire") or request.data.get("telVisiteur") or "")
        cmd = BoutiqueService.create_order(
            user_id=uid,
            jeton_visiteur=visitor,
            idemp_key=str(idemp_key),
            mode_remise=str(request.data.get("modeRemise", "LIVRAISON")),
            id_creneau_ref=str(request.data.get("idCreneau", "")),
            id_zone_ref=request.data.get("idZone"),
            nom_destinataire=nom_dest,
            tel_destinataire=tel_dest,
            adresse_livraison=str(request.data.get("adresseLivraison", "")),
            repere_livraison=str(request.data.get("repereLivraison", "")),
            frais_livraison_fcfa=frais,
            canal_vente=canal,
            correlation_id=getattr(request, "correlation_id", ""),
            ip=request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", ""),
        )
        # R32 : le jeton du lien de suivi n'est remis qu'a la creation, a celui qui commande.
        return Response(CommandeCreeeSerializer(cmd).data, status=status.HTTP_201_CREATED)


def jeton_suivi_valide(cmd: Commande, jeton: str) -> bool:
    return bool(jeton and cmd.jeton_suivi and hmac.compare_digest(str(jeton), cmd.jeton_suivi))


def _authorize_order_reader(request, cmd: Commande, *, allow_visitor: bool = True) -> bool:
    """Authorize ADMIN, owner CLIENT, involved FOURNISSEUR (hide_phone=True), or visitor holding the tracking token (R32)."""
    if getattr(request.user, "is_authenticated", False):
        role = request.user.role.upper()
        if role == "ADMIN" or str(cmd.id_client_ref) == str(request.user.id):
            return False
        if role == "FOURNISSEUR":
            if cmd.lignes.filter(produit__fournisseur__id_utilisateur_ref=request.user.id).exists():
                return True
            raise ForbiddenProblem("Cette commande ne concerne pas vos produits.")
        raise ForbiddenProblem("Accès refusé.")

    if allow_visitor and jeton_suivi_valide(cmd, request.headers.get("X-Suivi-Token", "")):
        return False
    raise NotFoundProblem("Commande introuvable.")


class CommandeDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, id_commande: str):
        cmd = Commande.objects.prefetch_related("lignes__supplements", "historiques").filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        hide_phone = _authorize_order_reader(request, cmd)
        return Response(CommandeSerializer(cmd, context={"hide_phone": hide_phone}).data, status=status.HTTP_200_OK)


class CommandeCodeRemiseView(APIView):
    """Nouveau code de remise, affiche uniquement au compte qui a passe la commande."""

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, id_commande: str):
        cmd = Commande.objects.select_for_update().filter(id_commande=id_commande, id_client_ref=request.user.id).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        return Response({"codeRemise": BoutiqueService.renew_pin(cmd)}, status=status.HTTP_200_OK)


class CommandeSuiviVisiteurView(APIView):
    """Suivi visiteur par lien secret (R32) : le jeton du lien, envoye dans l'en-tete X-Suivi-Token, ouvre la commande."""

    permission_classes = [AllowAny]

    def get(self, request):
        jeton = request.headers.get("X-Suivi-Token", "").strip()
        cmd = (
            Commande.objects.prefetch_related("lignes__supplements", "historiques").filter(jeton_suivi=jeton).first()
            if jeton
            else None
        )
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        return Response(CommandeSerializer(cmd).data, status=status.HTTP_200_OK)


class CommandeLivraisonView(APIView):
    """Retrouve la livraison associée à une commande (ou retourne id_livraison=null si pas encore prête)."""

    permission_classes = [AllowAny]

    def get(self, request, id_commande: str):
        cmd = Commande.objects.filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        _authorize_order_reader(request, cmd)
        code_http, resp_liv = call_internal_service(
            f"{settings.LIVRAISON_INTERNAL_URL}/livraisons/by-commande/{cmd.id_commande}",
            method="GET",
            correlation_id=getattr(request, "correlation_id", ""),
        )
        if code_http == 404:
            return Response(
                {
                    "id_commande": str(cmd.id_commande),
                    "reference": cmd.reference,
                    "statut_commande": cmd.statut_commande,
                    "id_livraison": None,
                    "carteDisponible": False,
                    "position": None,
                },
                status=status.HTTP_200_OK,
            )
        return Response(
            {
                "id_commande": str(cmd.id_commande),
                "reference": cmd.reference,
                "statut_commande": cmd.statut_commande,
                **resp_liv,
            },
            status=status.HTTP_200_OK,
        )


class CommandePaiementView(APIView):
    """Retrouve le paiement rattaché à une commande (client, admin, ou livreur assigné à sa livraison)."""

    permission_classes = [IsAuthenticated]

    def get(self, request, id_commande: str):
        cmd = Commande.objects.filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        role = request.user.role.upper()
        if role == "ADMIN" or str(cmd.id_client_ref) == str(request.user.id):
            pass
        elif role == "LIVREUR":
            l_code, l_resp = call_internal_service(
                f"{settings.LIVRAISON_INTERNAL_URL}/livraisons/by-commande/{cmd.id_commande}",
                method="GET",
                correlation_id=getattr(request, "correlation_id", ""),
            )
            if l_code != 200 or str(l_resp.get("id_utilisateur_livreur") or "") != str(request.user.id):
                raise ForbiddenProblem("Seul le livreur assigné à cette course peut consulter ce paiement.")
        else:
            raise ForbiddenProblem("Accès refusé.")

        p_code, p_resp = call_internal_service(
            f"{settings.PAIEMENT_INTERNAL_URL}/paiements/by-commande/{cmd.id_commande}",
            method="GET",
            correlation_id=getattr(request, "correlation_id", ""),
        )
        if p_code != 200:
            raise NotFoundProblem("Aucun paiement enregistré pour cette commande.")
        return Response(p_resp, status=status.HTTP_200_OK)


class CommandeAnnulerView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, id_commande: str):
        cmd = Commande.objects.filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        role = request.user.role.upper()
        if role != "ADMIN" and str(cmd.id_client_ref) != str(request.user.id):
            raise ForbiddenProblem("Accès refusé.")
        updated = BoutiqueService.cancel_order(
            id_commande=str(id_commande),
            motif=str(request.data.get("motifAnnulation", "")),
            actor_id=request.user.id,
            actor_role=role,
            correlation_id=getattr(request, "correlation_id", ""),
        )
        return Response(CommandeSerializer(updated).data, status=status.HTTP_200_OK)


class CommandePreparationView(APIView):
    permission_classes = [require_roles("FOURNISSEUR", "ADMIN")]

    @transaction.atomic
    def patch(self, request, id_commande: str):
        cmd = Commande.objects.select_for_update().prefetch_related("lignes").filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        if request.user.role.upper() == "FOURNISSEUR":
            owns_item = cmd.lignes.filter(produit__fournisseur__id_utilisateur_ref=request.user.id).exists()
            if not owns_item:
                raise ForbiddenProblem("Cette commande ne contient aucun de vos produits.")

        new_st = str(request.data.get("statut", "")).upper()
        if new_st not in ("EN_PREPARATION", "PRETE"):
            raise UnprocessableProblem("Statut de préparation invalide.")
        ancien = cmd.statut_commande
        valid_transitions = {
            "CONFIRMEE": {"EN_PREPARATION", "PRETE"},
            "EN_PREPARATION": {"PRETE"},
        }
        if new_st not in valid_transitions.get(ancien, set()):
            raise ConflictProblem(f"Transition impossible de {ancien} vers {new_st}.")

        cmd.statut_commande = new_st
        cmd.save(update_fields=["statut_commande"])
        HistoriqueStatutCommande.objects.create(commande=cmd, ancien_statut=ancien, nouveau_statut=new_st, auteur_ref=request.user.id)

        if new_st == "PRETE" and cmd.mode_remise == "LIVRAISON":
            if not request_delivery_creation(cmd, correlation_id=getattr(request, "correlation_id", "")):
                schedule_outbox_retry(OUTBOX_LIVRAISON_A_CREER, {"id_commande": str(cmd.id_commande)})
        return Response(CommandeSerializer(cmd).data, status=status.HTTP_200_OK)


class ProduitAvisView(APIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        if self.request.method == "DELETE":
            return [require_roles("ADMIN")()]
        return [require_roles("CLIENT")()]

    def get(self, request, id_produit: str):
        """Lecture publique des avis publiés d'un produit + moyenne et total."""
        prod = Produit.objects.filter(id_produit=id_produit).exclude(statut_publication__in=("SUPPRIME", "RETIRE")).first()
        if not prod:
            raise NotFoundProblem("Produit introuvable.")
        qs = Avis.objects.select_related("produit").filter(produit=prod, statut_moderation="APPROUVE")
        agg = qs.aggregate(moyenne=Avg("note"), total=Count("id_avis"))
        resp = paginate_queryset_response(qs, request, AvisPublicSerializer)
        resp.data["summary"] = {
            "moyenne": round(float(agg["moyenne"]), 2) if agg["moyenne"] is not None else None,
            "nombre_avis": agg["total"] or 0,
        }
        return resp

    def post(self, request, id_produit: str):
        brute = request.data.get("note")
        if isinstance(brute, float) and not brute.is_integer():
            raise UnprocessableProblem("Le champ 'note' doit être un entier.")
        note = require_int(brute, "note", min_val=1, max_val=5)
        commentaire = str(request.data.get("commentaire") or "").strip()
        if len(commentaire) > 1000:
            raise UnprocessableProblem("Le commentaire ne doit pas dépasser 1000 caractères.")
        if not Produit.objects.filter(id_produit=id_produit).exclude(statut_publication__in=("SUPPRIME", "RETIRE")).exists():
            raise NotFoundProblem("Produit introuvable.")
        id_cmd = require_uuid(request.data.get("idCommande"), "idCommande")
        cmd = Commande.objects.filter(
            id_commande=id_cmd,
            id_client_ref=request.user.id,
            statut_commande="LIVREE",
            lignes__produit_id=id_produit,
        ).first()
        if not cmd:
            raise ForbiddenProblem("Seul un achat livré vérifié permet de déposer un avis.")

        auteur_label = "Client vérifié"
        if cmd.nom_visiteur:
            auteur_label = cmd.nom_visiteur.split()[0]
        try:
            with transaction.atomic():
                avis = Avis.objects.create(
                    produit_id=id_produit,
                    commande=cmd,
                    id_client_ref=request.user.id,
                    auteur_nom=auteur_label,
                    note=note,
                    commentaire=commentaire,
                )
                ia.queue_review(avis)
        except IntegrityError as exc:
            raise ConflictProblem("Vous avez déjà déposé un avis pour ce produit sur cette commande.") from exc
        return Response(AvisSerializer(avis).data, status=status.HTTP_201_CREATED)

    def delete(self, request, id_produit: str):
        id_avis = require_uuid(request.data.get("idAvis") or request.query_params.get("idAvis"), "idAvis")
        deleted, _ = Avis.objects.filter(id_avis=id_avis, produit_id=id_produit).delete()
        if not deleted:
            raise NotFoundProblem("Avis introuvable.")
        ia.queue_review_removed(id_avis)
        return Response({"ok": True}, status=status.HTTP_200_OK)


class AvisListView(APIView):
    """Modération et consultation des avis pour FOURNISSEUR (ses produits) et ADMIN (tous)."""

    permission_classes = [require_roles("FOURNISSEUR", "ADMIN")]

    def get(self, request):
        qs = Avis.objects.select_related("produit__fournisseur").all()
        if request.user.role.upper() == "FOURNISSEUR":
            qs = qs.filter(produit__fournisseur__id_utilisateur_ref=request.user.id)
        elif raw_f := request.query_params.get("fournisseur"):
            qs = qs.filter(produit__fournisseur_id=require_uuid(raw_f, "fournisseur"))

        if raw_p := request.query_params.get("produit"):
            qs = qs.filter(produit_id=require_uuid(raw_p, "produit"))
        if st := request.query_params.get("statut"):
            qs = qs.filter(statut_moderation=st.strip().upper())
        return paginate_queryset_response(qs, request, AvisSerializer)


class AdminDashboardView(APIView):
    """Agrégats du tableau de bord administrateur."""

    permission_classes = [require_roles("ADMIN")]

    def get(self, request):
        target_date = timezone.localdate()
        if raw_d := request.query_params.get("date"):
            try:
                target_date = date.fromisoformat(raw_d.strip())
            except ValueError as exc:
                raise UnprocessableProblem("date invalide (YYYY-MM-DD attendu).") from exc

        paid_statuses = ("CONFIRMEE", "EN_PREPARATION", "PRETE", "EN_LIVRAISON", "LIVREE")
        ca_jour = Commande.objects.filter(
            statut_commande__in=paid_statuses,
            date_commande__date=target_date,
        ).aggregate(total=Sum("montant_total"))["total"] or Decimal("0")
        ca_total = Commande.objects.filter(statut_commande__in=paid_statuses).aggregate(total=Sum("montant_total"))["total"] or Decimal("0")

        by_status = {
            row["statut_commande"]: row["count"]
            for row in Commande.objects.values("statut_commande").annotate(count=Count("id_commande"))
        }
        low_stock_qs = Produit.objects.select_related("menu").filter(
            stock_disponible__lte=F("stock_seuil_critique")
        ).exclude(statut_publication__in=("SUPPRIME", "RETIRE"))[:20]

        liv_stats = {"livraisons_en_cours": 0, "incidents_ouverts": 0}
        l_code, l_resp = call_internal_service(
            f"{settings.LIVRAISON_INTERNAL_URL}/stats",
            method="GET",
            correlation_id=getattr(request, "correlation_id", ""),
        )
        if l_code == 200:
            liv_stats = l_resp

        recent_cmds = Commande.objects.prefetch_related("lignes__supplements", "historiques").all()[:10]
        return Response(
            {
                "date": target_date.isoformat(),
                "chiffre_affaires_jour_fcfa": str(ca_jour),
                "chiffre_affaires_periode_fcfa": str(ca_total),
                "commandes_par_statut": by_status,
                "produits_stock_bas": ProduitSerializer(low_stock_qs, many=True).data,
                "livraisons_en_cours": liv_stats.get("livraisons_en_cours", 0),
                "incidents_ouverts": liv_stats.get("incidents_ouverts", 0),
                "dernieres_commandes": CommandeSerializer(recent_cmds, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class FournisseurDashboardView(APIView):
    """Tableau de bord synthétique pour le fournisseur."""

    permission_classes = [require_roles("FOURNISSEUR")]

    def get(self, request):
        uid = request.user.id
        orders = Commande.objects.filter(lignes__produit__fournisseur__id_utilisateur_ref=uid).distinct()
        by_status = {
            row["statut_commande"]: row["count"]
            for row in orders.values("statut_commande").annotate(count=Count("id_commande"))
        }
        ca_fournisseur = (
            LigneCommande.objects.filter(
                produit__fournisseur__id_utilisateur_ref=uid,
                commande__statut_commande__in=("CONFIRMEE", "EN_PREPARATION", "PRETE", "EN_LIVRAISON", "LIVREE"),
            ).aggregate(total=Sum("sous_total"))["total"]
            or Decimal("0")
        )
        low_stock = Produit.objects.select_related("menu").filter(
            fournisseur__id_utilisateur_ref=uid,
            stock_disponible__lte=F("stock_seuil_critique"),
        ).exclude(statut_publication__in=("SUPPRIME", "RETIRE"))[:20]
        recent = orders.prefetch_related("lignes__supplements", "historiques")[:10]
        return Response(
            {
                "chiffre_affaires_fcfa": str(ca_fournisseur),
                "commandes_par_statut": by_status,
                "produits_stock_bas": ProduitSerializer(low_stock, many=True).data,
                "dernieres_commandes": CommandeSerializer(recent, many=True, context={"hide_phone": True}).data,
            },
            status=status.HTTP_200_OK,
        )


from okok_common.permissions import internal_from  # noqa: E402  (R43, place ici pour limiter les conflits)


class InternalVerifyPinView(APIView):
    authentication_classes = []
    permission_classes = [internal_from("livraison")]

    def post(self, request, id_commande: str):
        cmd = Commande.objects.filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        if not BoutiqueService.verify_pin(cmd=cmd, code_pin=str(request.data.get("codePin", ""))):
            raise UnprocessableProblem("Code PIN de remise invalide.")
        return Response({"valid": True}, status=status.HTTP_200_OK)


class InternalPaymentConfirmedView(APIView):
    authentication_classes = []
    permission_classes = [internal_from("paiement")]

    def post(self, request, id_commande: str):
        cmd, _ = BoutiqueService.confirm_payment(
            id_commande=str(id_commande),
            ref_tx=str(request.data.get("refTx", "")),
        )
        return Response({"ok": True, "statut": cmd.statut_commande}, status=status.HTTP_200_OK)


class InternalCommandeStatusView(APIView):
    authentication_classes = []
    permission_classes = [internal_from("livraison")]

    @transaction.atomic
    def post(self, request, id_commande: str):
        cmd = Commande.objects.select_for_update().filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        new_st = str(request.data.get("statut", "")).upper()
        if new_st not in ("EN_LIVRAISON", "LIVREE", "ECHEC_LIVRAISON"):
            raise ConflictProblem("Statut interne invalide.")
        ancien = cmd.statut_commande
        if ancien in ("EN_ATTENTE_PAIEMENT", "ANNULEE", "EXPIREE", "LIVREE"):
            raise ConflictProblem(f"Transition interne refusée depuis {ancien}.")
        cmd.statut_commande = new_st
        cmd.save(update_fields=["statut_commande"])
        HistoriqueStatutCommande.objects.create(commande=cmd, ancien_statut=ancien, nouveau_statut=new_st)
        if new_st == "ECHEC_LIVRAISON":
            ia.queue_incident(cmd)
        return Response({"ok": True, "statut": new_st}, status=status.HTTP_200_OK)


class InternalVerifierSuiviView(APIView):
    """Paiement et Livraison verifient ici le jeton de suivi d'un visiteur (R32)."""

    authentication_classes = []
    permission_classes = [IsInternalService]

    def post(self, request, id_commande: str):
        cmd = Commande.objects.filter(id_commande=id_commande).only("jeton_suivi").first()
        return Response({"valide": bool(cmd and jeton_suivi_valide(cmd, request.data.get("jeton", "")))}, status=status.HTTP_200_OK)


class InternalCommandePaymentInfoView(APIView):
    authentication_classes = []
    permission_classes = [internal_from("paiement")]

    def get(self, _request, id_commande: str):
        cmd = Commande.objects.filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        return Response(
            {
                "idCommande": str(cmd.id_commande),
                "idClientRef": str(cmd.id_client_ref) if cmd.id_client_ref else None,
                "telDestinataire": cmd.tel_visiteur,
                "montantTotal": str(cmd.montant_total),
                "statutCommande": cmd.statut_commande,
                "expireReservationA": cmd.expire_reservation_a.isoformat(),
            },
            status=status.HTTP_200_OK,
        )


class InternalClientActiveOrdersView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    def get(self, _request, id_client: str):
        has_active = Commande.objects.filter(
            id_client_ref=id_client,
            statut_commande__in=("EN_ATTENTE_PAIEMENT", "CONFIRMEE", "EN_PREPARATION", "PRETE", "EN_LIVRAISON"),
        ).exists()
        return Response({"hasActiveOrders": has_active}, status=status.HTTP_200_OK)


class InternalFournisseurProvisionView(APIView):
    authentication_classes = []
    permission_classes = [IsInternalService]

    def post(self, request):
        uid = require_uuid(request.data.get("idUtilisateur"), "idUtilisateur")
        f, created = Fournisseur.objects.update_or_create(
            id_utilisateur_ref=uid,
            defaults={
                "nom_etablissement": str(request.data.get("nomEtablissement", "Fournisseur OkokTinent")),
                "telephone": str(request.data.get("telephone", "+237600000000")),
                "adresse": str(request.data.get("adresse", "")),
                "nom_responsable": str(request.data.get("nomResponsable", "")),
                "statut": "ACTIF",
            },
        )
        return Response({"id_fournisseur": str(f.id_fournisseur)}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


from .api_docs import apply_api_docs  # noqa: E402

apply_api_docs(globals())


from drf_spectacular.utils import inline_serializer  # noqa: E402
from okok_common.media import store_image  # noqa: E402
from okok_common.openapi import safe_extend_schema  # noqa: E402
from rest_framework import serializers  # noqa: E402
from rest_framework.parsers import MultiPartParser  # noqa: E402

_UPLOAD_SCHEMA = {
    "multipart/form-data": {
        "type": "object",
        "properties": {"file": {"type": "string", "format": "binary", "description": "Image JPEG, PNG ou WebP, 4 Mo au plus."}},
        "required": ["file"],
    }
}


class MediaUploadView(APIView):
    """Envoi d'une photo de produit ou de menu. L'URL renvoyee se met ensuite dans imageUrl du produit ou du menu."""

    permission_classes = [require_roles("FOURNISSEUR", "ADMIN")]
    parser_classes = [MultiPartParser]

    @safe_extend_schema(
        tags=["Boutique - Catalogue (menus, produits, promotions)"],
        summary="Envoyer une photo de produit",
        description=(
            "Enregistre une image (JPEG, PNG ou WebP, 4 Mo au plus ; le type est vérifié sur le contenu du fichier) "
            "et renvoie son URL publique, par exemple /media/produits/<nom>.jpg. Mettre ensuite cette URL dans "
            "imageUrl du produit (PATCH /api/v1/produits/{id}) ou du menu. Les images sont servies sans clé d'application. "
            "Réservé aux fournisseurs et administrateurs."
        ),
        request=_UPLOAD_SCHEMA,
        responses={201: inline_serializer("MediaUploadOut", {"imageUrl": serializers.CharField()})},
    )
    def post(self, request):
        url = store_image(request.FILES.get("file") or request.FILES.get("photo"), url_prefix=settings.MEDIA_URL_PREFIX)
        return Response({"imageUrl": url}, status=status.HTTP_201_CREATED)


from drf_spectacular.types import OpenApiTypes  # noqa: E402
from drf_spectacular.utils import inline_serializer  # noqa: E402
from okok_common.openapi import safe_extend_schema  # noqa: E402
from rest_framework import serializers  # noqa: E402

_T_IA = "Boutique - Intelligence artificielle (recommandations)"


class IaRecommandationsInSerializer(serializers.Serializer):
    contexte = serializers.ChoiceField(choices=ia.CONTEXTES, help_text="Où s'affichent les suggestions : product, cart, home ou chat.")
    idProduit = serializers.UUIDField(required=False, help_text="Produit affiché ; obligatoire si contexte = product.")
    panier = serializers.ListField(child=serializers.DictField(), required=False, max_length=50, help_text="Articles du panier : idProduit, idAccompagnement, supplements, quantite.")
    preferences = serializers.CharField(required=False, max_length=200, help_text="Texte libre du client (ex. « sans sucre »), jamais stocké.")
    allergenes = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=10)
    creneau = serializers.CharField(required=False, max_length=50, help_text="Ex. jeudi-12h.")
    langue = serializers.ChoiceField(choices=["fr", "en"], required=False, default="fr")
    limite = serializers.IntegerField(required=False, min_value=1, max_value=10, default=3)

    def validate(self, attrs):
        if attrs["contexte"] == "product" and not attrs.get("idProduit"):
            raise serializers.ValidationError({"idProduit": "Obligatoire pour le contexte product."})
        return attrs


class IaRecommandationsView(APIView):
    """Proxy vers le microservice IA : le frontend n'appelle jamais l'IA directement."""

    permission_classes = [AllowAny]

    @safe_extend_schema(
        tags=[_T_IA],
        summary="Obtenir des suggestions de produits",
        description=(
            "Transmet la demande au microservice IA et renvoie des suggestions triées par score. Délai maximal 1,5 s, "
            "réponses identiques gardées 2 minutes. Si l'IA est lente ou en panne, la réponse est 200 avec une liste vide : "
            "masquer alors le bloc de suggestions. Seuls les produits, accompagnements et suppléments existants et publiés "
            "sont renvoyés. Pour un client connecté, ses habitudes d'achat sont jointes sans aucun identifiant. "
            "Ouvert aux visiteurs et aux clients."
        ),
        request=IaRecommandationsInSerializer,
        responses={200: inline_serializer("IaRecommandationsOut", {
            "items": serializers.ListField(child=serializers.DictField(), help_text="idProduit, type (produit, accompagnement, supplement), score (0 à 1), motif."),
            "strategie": serializers.CharField(help_text="personnalise, panier, mieux_notes ou defaut."),
        })},
    )
    def post(self, request):
        ser = IaRecommandationsInSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = {k: (str(v) if k == "idProduit" else v) for k, v in ser.validated_data.items()}
        user = request.user
        id_client = str(user.id) if getattr(user, "is_authenticated", False) and str(getattr(user, "role", "")).upper() == "CLIENT" else None
        return Response(
            ia.get_recommendations(data, id_client=id_client, correlation_id=getattr(request, "correlation_id", "")),
            status=status.HTTP_200_OK,
        )


class IaCatalogueView(APIView):
    """Lecture du catalogue par le microservice IA (jeton dedie, aucune donnee personnelle)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @safe_extend_schema(
        tags=[_T_IA],
        summary="Lire le catalogue (réservé au microservice IA)",
        description=(
            "Résumé du catalogue en snake_case pour le moteur de recommandation : produits (prix, stock disponible et "
            "réservé, statut de publication, allergènes, note moyenne), menus avec accompagnements et suppléments "
            "autorisés, accompagnements, suppléments. Aucune donnée personnelle. Exige l'en-tête "
            "Authorization: Bearer <IA_CATALOGUE_TOKEN> en plus de X-App-Key. Dans Swagger, bouton Authorize : "
            "coller IA_CATALOGUE_TOKEN dans BearerAuth (à la place d'un jeton de connexion) et la clé dans AppKeyAuth. "
            "Erreur : 401 jeton absent ou faux."
        ),
        auth=[{"BearerAuth": []}],
        responses={200: OpenApiTypes.OBJECT, 401: None},
    )
    def get(self, request):
        if not ia.catalogue_token_ok(request.headers.get("Authorization", "")):
            raise UnauthorizedProblem("Jeton du microservice IA absent ou invalide.")
        return Response(ia.catalogue_snapshot(), status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Administration : fournisseurs, accompagnements et supplements, modification des promotions.
from drf_spectacular.types import OpenApiTypes  # noqa: E402
from drf_spectacular.utils import OpenApiParameter, inline_serializer  # noqa: E402
from okok_common.openapi import safe_extend_schema  # noqa: E402
from rest_framework import serializers as drf_serializers  # noqa: E402

from .models import Fournisseur, LigneCommandeSupplement  # noqa: E402

_T_ADM = "Boutique - Administration"


def _path_uuid(name: str, desc: str):
    return OpenApiParameter(name, str, OpenApiParameter.PATH, description=desc)


class FournisseurAdminSerializer(drf_serializers.ModelSerializer):
    nb_produits = drf_serializers.IntegerField(read_only=True)

    class Meta:
        model = Fournisseur
        fields = ["id_fournisseur", "id_utilisateur_ref", "nom_etablissement", "telephone", "adresse", "nom_responsable", "statut", "nb_produits"]


class FournisseursAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=[_T_ADM],
        summary="Lister les fournisseurs",
        description="Liste paginée des fournisseurs avec le nombre de produits non retirés. Filtre statut (ACTIF, SUSPENDU). Réservé aux administrateurs.",
        parameters=[OpenApiParameter("statut", str, OpenApiParameter.QUERY, required=False, description="ACTIF ou SUSPENDU.")],
        responses={200: FournisseurAdminSerializer(many=True)},
    )
    def get(self, request):
        from django.db.models import Count, Q

        qs = Fournisseur.objects.annotate(
            nb_produits=Count("produits", filter=~Q(produits__statut_publication__in=("SUPPRIME", "RETIRE")))
        ).order_by("nom_etablissement")
        if st := request.query_params.get("statut"):
            qs = qs.filter(statut=st.strip().upper())
        return paginate_queryset_response(qs, request, FournisseurAdminSerializer)


class FournisseurAdminDetailView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=[_T_ADM],
        summary="Modifier un fournisseur",
        description=(
            "Met à jour l'établissement (nom, adresse, responsable) ou le statut. SUSPENDU dépublie ses produits "
            "(statut BROUILLON) : ils ne sont plus vendus ; ACTIF ne les republie pas automatiquement. Erreurs : 404, 422."
        ),
        parameters=[_path_uuid("id_fournisseur", "Identifiant du fournisseur.")],
        request=inline_serializer("FournisseurAdminPatchIn", {
            "nomEtablissement": drf_serializers.CharField(required=False, max_length=120),
            "adresse": drf_serializers.CharField(required=False),
            "nomResponsable": drf_serializers.CharField(required=False, max_length=120),
            "statut": drf_serializers.ChoiceField(choices=["ACTIF", "SUSPENDU"], required=False),
        }),
        responses={200: FournisseurAdminSerializer},
    )
    @transaction.atomic
    def patch(self, request, id_fournisseur: str):
        f = Fournisseur.objects.select_for_update().filter(id_fournisseur=id_fournisseur).first()
        if not f:
            raise NotFoundProblem("Fournisseur introuvable.")
        champs = []
        for cle, attr, maxlen in (("nomEtablissement", "nom_etablissement", 120), ("adresse", "adresse", 10000), ("nomResponsable", "nom_responsable", 120)):
            if cle in request.data:
                val = str(request.data[cle]).strip()
                if cle == "nomEtablissement" and not val:
                    raise UnprocessableProblem("nomEtablissement ne peut pas être vide.")
                setattr(f, attr, val[:maxlen])
                champs.append(attr)
        if "statut" in request.data:
            st = str(request.data["statut"]).upper()
            if st not in ("ACTIF", "SUSPENDU"):
                raise UnprocessableProblem("statut attendu : ACTIF ou SUSPENDU.")
            if st == "SUSPENDU" and f.statut != "SUSPENDU":
                Produit.objects.filter(fournisseur=f, statut_publication="PUBLIE").update(statut_publication="BROUILLON")
            f.statut = st
            champs.append("statut")
        if champs:
            f.save(update_fields=champs)
        f.nb_produits = f.produits.exclude(statut_publication__in=("SUPPRIME", "RETIRE")).count()
        return Response(FournisseurAdminSerializer(f).data, status=status.HTTP_200_OK)


class AccompagnementAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=[_T_ADM],
        summary="Modifier un accompagnement",
        description="Change le nom, le poids ou l'état (actif) d'un accompagnement. Erreurs : 404, 409 nom déjà pris, 422.",
        parameters=[_path_uuid("id_accompagnement", "Identifiant de l'accompagnement.")],
        request=inline_serializer("AccompagnementPatchIn", {
            "nom": drf_serializers.CharField(required=False, max_length=100),
            "poidsNetG": drf_serializers.IntegerField(required=False, min_value=1),
            "actif": drf_serializers.BooleanField(required=False),
        }),
        responses={200: AccompagnementSerializer},
    )
    def patch(self, request, id_accompagnement: str):
        a = Accompagnement.objects.filter(id_accompagnement=id_accompagnement).first()
        if not a:
            raise NotFoundProblem("Accompagnement introuvable.")
        if "nom" in request.data:
            a.nom = str(request.data["nom"]).strip()[:100] or a.nom
        if "poidsNetG" in request.data:
            a.poids_net_g = require_int(request.data["poidsNetG"], "poidsNetG", min_val=1)
        if "actif" in request.data:
            a.actif = parse_bool_strict(request.data["actif"], "actif")
        try:
            with transaction.atomic():
                a.save()
        except IntegrityError as exc:
            raise ConflictProblem("Un accompagnement porte déjà ce nom.") from exc
        return Response(AccompagnementSerializer(a).data, status=status.HTTP_200_OK)

    @safe_extend_schema(
        tags=[_T_ADM],
        summary="Retirer un accompagnement",
        description="Désactive l'accompagnement (actif = false) : il n'est plus proposé, les anciennes commandes gardent leur historique. Erreur : 404.",
        parameters=[_path_uuid("id_accompagnement", "Identifiant de l'accompagnement.")],
        responses={200: AccompagnementSerializer},
    )
    def delete(self, _request, id_accompagnement: str):
        a = Accompagnement.objects.filter(id_accompagnement=id_accompagnement).first()
        if not a:
            raise NotFoundProblem("Accompagnement introuvable.")
        a.actif = False
        a.save(update_fields=["actif"])
        return Response(AccompagnementSerializer(a).data, status=status.HTTP_200_OK)


class SupplementAdminView(APIView):
    permission_classes = [require_roles("ADMIN")]

    @safe_extend_schema(
        tags=[_T_ADM],
        summary="Modifier un supplément",
        description="Change le nom, l'unité, le prix ou la quantité maximale par plat. Le prix des commandes passées ne change pas. Erreurs : 404, 409 nom déjà pris, 422.",
        parameters=[_path_uuid("id_supplement", "Identifiant du supplément.")],
        request=inline_serializer("SupplementPatchIn", {
            "nom": drf_serializers.CharField(required=False, max_length=100),
            "unite": drf_serializers.CharField(required=False, max_length=30),
            "prixFcfa": drf_serializers.DecimalField(required=False, max_digits=12, decimal_places=0),
            "qteMaxParPlat": drf_serializers.IntegerField(required=False, min_value=1),
        }),
        responses={200: SupplementSerializer},
    )
    def patch(self, request, id_supplement: str):
        s = Supplement.objects.filter(id_supplement=id_supplement).first()
        if not s:
            raise NotFoundProblem("Supplément introuvable.")
        noter_avant(request, {"nom": s.nom, "prix_fcfa": s.prix_fcfa})
        if "nom" in request.data:
            s.nom = str(request.data["nom"]).strip()[:100] or s.nom
        if "unite" in request.data:
            s.unite = str(request.data["unite"]).strip()[:30] or s.unite
        if "prixFcfa" in request.data:
            s.prix_fcfa = require_decimal(request.data["prixFcfa"], "prixFcfa", allow_zero=False)
        if "qteMaxParPlat" in request.data:
            s.qte_max_par_plat = require_int(request.data["qteMaxParPlat"], "qteMaxParPlat", min_val=1)
        try:
            with transaction.atomic():
                s.save()
        except IntegrityError as exc:
            raise ConflictProblem("Un supplément porte déjà ce nom.") from exc
        return Response(SupplementSerializer(s).data, status=status.HTTP_200_OK)

    @safe_extend_schema(
        tags=[_T_ADM],
        summary="Supprimer un supplément",
        description="Supprime un supplément jamais commandé et le retire des menus. Un supplément déjà présent dans une commande ne peut pas être supprimé (409) : le retirer des menus concernés à la place. Erreur : 404.",
        parameters=[_path_uuid("id_supplement", "Identifiant du supplément.")],
        responses={200: OpenApiTypes.OBJECT},
    )
    @transaction.atomic
    def delete(self, _request, id_supplement: str):
        s = Supplement.objects.filter(id_supplement=id_supplement).first()
        if not s:
            raise NotFoundProblem("Supplément introuvable.")
        if LigneCommandeSupplement.objects.filter(supplement=s).exists():
            raise ConflictProblem("Supplément déjà commandé : retirez-le des menus au lieu de le supprimer.")
        MenuSupplement.objects.filter(supplement=s).delete()
        s.delete()
        return Response({"ok": True}, status=status.HTTP_200_OK)


def _promotion_patch(self, request, id_offre: str):
    offre = OffrePromotionnelle.objects.filter(id_offre=id_offre).first()
    if not offre:
        raise NotFoundProblem("Promotion introuvable.")
    if offre.statut in ("ANNULEE", "EXPIREE"):
        raise ConflictProblem(f"Promotion {offre.statut} : modification impossible.")
    if "nom" in request.data:
        nom = str(request.data["nom"]).strip()
        if not nom:
            raise UnprocessableProblem("Nom de l'offre promotionnelle requis.")
        offre.nom = nom[:120]
    if "valeur" in request.data:
        valeur = require_decimal(request.data["valeur"], "valeur", allow_zero=False)
        if offre.type_reduction == "POURCENTAGE" and valeur > 100:
            raise UnprocessableProblem("Le pourcentage de réduction doit être <= 100.")
        offre.valeur = valeur
    for cle, attr in (("dateDebut", "date_debut"), ("dateFin", "date_fin")):
        if cle in request.data:
            dt = parse_datetime(str(request.data[cle]))
            if not dt:
                raise UnprocessableProblem(f"{cle} invalide (ISO 8601 attendu).")
            setattr(offre, attr, timezone.make_aware(dt) if timezone.is_naive(dt) else dt)
    if offre.date_fin <= offre.date_debut:
        raise UnprocessableProblem("Plage dateDebut/dateFin invalide (dateFin > dateDebut requis).")
    if offre.statut in ("ACTIVE", "PROGRAMMEE"):
        offre.statut = "PROGRAMMEE" if offre.date_debut > timezone.now() else "ACTIVE"
    offre.save()
    return Response(PromotionSerializer(offre).data, status=status.HTTP_200_OK)


PromotionDetailView.patch = safe_extend_schema(
    tags=[_T_ADM],
    summary="Modifier une promotion",
    description="Change le nom, la valeur ou les dates d'une promotion active ou programmée (le type et les cibles ne changent pas). Erreurs : 404, 409 promotion annulée ou expirée, 422.",
    parameters=[_path_uuid("id_offre", "Identifiant de la promotion.")],
    request=inline_serializer("PromotionPatchIn", {
        "nom": drf_serializers.CharField(required=False),
        "valeur": drf_serializers.DecimalField(required=False, max_digits=12, decimal_places=2),
        "dateDebut": drf_serializers.DateTimeField(required=False),
        "dateFin": drf_serializers.DateTimeField(required=False),
    }),
    responses={200: PromotionSerializer},
)(_promotion_patch)

