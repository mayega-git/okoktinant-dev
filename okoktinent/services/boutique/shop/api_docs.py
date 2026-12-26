"""Documentation OpenAPI (francais) des endpoints Boutique, appliquee aux vues sans modifier leur logique."""
from __future__ import annotations

from typing import Any

from okok_common.openapi import has_spectacular, safe_extend_schema

from . import serializers as s

_T_CAT = "Boutique - Catalogue (menus, produits, promotions)"
_T_PAN = "Boutique - Panier"
_T_CMD = "Boutique - Commandes"
_T_AVIS = "Boutique - Avis clients"
_T_DASH = "Boutique - Tableaux de bord"
_T_INT = "Boutique - Interne (service a service)"

_PAGE = ("page", "Numero de page (a partir de 1).", "integer")
_SIZE = ("size", "Nombre d'elements par page.", "integer")


def _q(*params: tuple[str, str, str]) -> list[Any]:
    from drf_spectacular.types import OpenApiTypes
    from drf_spectacular.utils import OpenApiParameter

    kinds = {"integer": OpenApiTypes.INT, "string": OpenApiTypes.STR, "uuid": OpenApiTypes.UUID, "date": OpenApiTypes.DATE, "bool": OpenApiTypes.BOOL}
    return [OpenApiParameter(n, kinds[t], OpenApiParameter.QUERY, description=d, required=False) for n, d, t in params]


def _h(name: str, desc: str, required: bool = False) -> Any:
    from drf_spectacular.types import OpenApiTypes
    from drf_spectacular.utils import OpenApiParameter

    return OpenApiParameter(name, OpenApiTypes.STR, OpenApiParameter.HEADER, description=desc, required=required)


def _docs() -> dict[str, dict[str, dict[str, Any]]]:
    from drf_spectacular.types import OpenApiTypes

    OBJ = OpenApiTypes.OBJECT
    page = _q(_PAGE, _SIZE)
    visitor = [_h("X-Visitor-Token", "Jeton du visiteur non connecte, pour retrouver son panier.")]
    suivi = [_h("X-Suivi-Token", "Jeton du lien de suivi (jeton_suivi, remis a la creation de la commande) : ouvre la commande a un visiteur non connecte.")]
    return {
        "MenusView": {
            "get": dict(tags=[_T_CAT], summary="Lister les menus", description="Retourne la liste paginee des menus du catalogue avec leurs accompagnements et supplements actifs. Accessible a tous. Par defaut seuls les menus actifs sont renvoyes.", parameters=page + _q(("categorie", "Filtrer par categorie (FEUILLES_CONDITIONNEES, PLAT_CUISINE, OKOK).", "string"), ("inclureInactifs", "Inclure les menus inactifs (true/false).", "bool")), responses={200: s.MenuSerializer(many=True)}),
            "post": dict(tags=[_T_CAT], summary="Creer un menu", description="Cree un menu du catalogue (administrateur uniquement). Le nom doit etre unique. Un menu de categorie PLAT_CUISINE doit referencer au moins un accompagnement.", request=s.MenuCreateInSerializer, responses={201: s.MenuSerializer}),
        },
        "MenuDetailView": {
            "patch": dict(tags=[_T_CAT], summary="Modifier un menu", description="Met a jour partiellement un menu : nom, categorie, description, image, statut, accompagnements, supplements. Administrateur uniquement.", request=s.MenuUpdateInSerializer, responses={200: s.MenuSerializer}),
            "delete": dict(tags=[_T_CAT], summary="Supprimer un menu", description="Supprime un menu (administrateur). Refuse avec une erreur 409 si un produit actif lui est encore rattache.", request=None, responses={204: None}),
        },
        "MenuOptionsView": {
            "get": dict(tags=[_T_CAT], summary="Lister les accompagnements et supplements", description="Retourne tous les accompagnements et supplements disponibles pour composer les menus. Accessible a tous.", responses={200: s.AccompagnementSerializer(many=True)}),
            "post": dict(tags=[_T_CAT], summary="Creer un accompagnement ou un supplement", description="Ajoute une option au catalogue selon le champ type (ACCOMPAGNEMENT ou SUPPLEMENT). Administrateur uniquement.", request=s.MenuOptionCreateInSerializer, responses={201: s.AccompagnementSerializer}),
        },
        "ProduitsListCreateView": {
            "get": dict(tags=[_T_CAT], summary="Lister les produits", description="Liste paginee des produits publies. Avec mine=true, un fournisseur voit tous ses produits (brouillons inclus) et un administrateur voit tout ; cela exige d'etre connecte.", parameters=page + _q(("categorie", "Categorie du menu parent.", "string"), ("disponible", "true pour ne garder que les produits publies en stock.", "bool"), ("mine", "true pour lister ses propres produits (fournisseur ou administrateur).", "bool")), responses={200: s.ProduitSerializer(many=True)}),
            "post": dict(tags=[_T_CAT], summary="Creer un produit", description="Cree un produit rattache a un menu actif (fournisseur ou administrateur). Le nom doit etre unique parmi les produits actifs du fournisseur. Le produit est publie si le stock est positif, sauf si statutPublication vaut BROUILLON.", request=s.ProduitCreateInSerializer, responses={201: s.ProduitDetailSerializer}),
        },
        "ProduitDetailView": {
            "get": dict(tags=[_T_CAT], summary="Consulter un produit", description="Retourne la fiche complete d'un produit, avec ses accompagnements et supplements.", responses={200: s.ProduitDetailSerializer}),
            "patch": dict(tags=[_T_CAT], summary="Modifier un produit", description="Met a jour partiellement un produit (prix, stock, description, statut de publication...). Fournisseur proprietaire ou administrateur. Fournir version pour detecter les modifications concurrentes.", request=s.ProduitUpdateInSerializer, responses={200: s.ProduitDetailSerializer}),
            "delete": dict(tags=[_T_CAT], summary="Retirer un produit", description="Retire un produit du catalogue (suppression logique). Fournisseur proprietaire ou administrateur.", request=None, responses={204: None}),
        },
        "PromotionsView": {
            "get": dict(tags=[_T_CAT], summary="Lister les promotions", description="Liste paginee des offres promotionnelles.", parameters=page + _q(("statut", "Filtrer par statut de l'offre.", "string")), responses={200: s.PromotionSerializer(many=True)}),
            "post": dict(tags=[_T_CAT], summary="Creer une promotion", description="Cree une offre de reduction (pourcentage ou montant fixe) applicable a des produits ou menus, jusqu'a une date de fin. Administrateur uniquement.", request=s.PromotionCreateInSerializer, responses={201: s.PromotionSerializer}),
        },
        "PromotionDetailView": {
            "delete": dict(tags=[_T_CAT], summary="Supprimer une promotion", description="Supprime une offre promotionnelle. Administrateur uniquement.", request=None, responses={204: None}),
        },
        "PanierLignesView": {
            "get": dict(tags=[_T_PAN], summary="Consulter son panier", description="Retourne le panier courant (client connecte ou visiteur identifie par X-Visitor-Token) avec ses lignes et son total.", parameters=visitor, responses={200: OBJ}),
            "post": dict(tags=[_T_PAN], summary="Ajouter un produit au panier", description="Ajoute un produit publie au panier. Si la meme combinaison produit, accompagnement et supplements existe deja, la quantite est cumulee. Refuse (409) si le stock est insuffisant. Reponse 200 : le panier complet, avec jeton_visiteur.", parameters=visitor, request=s.PanierLigneCreateInSerializer, responses={200: OBJ}),
        },
        "PanierLigneDetailView": {
            "patch": dict(tags=[_T_PAN], summary="Modifier la quantite d'une ligne du panier", description="Fixe la quantite exacte (1 ou plus) d'une ligne du panier.", parameters=visitor, request=s.PanierLigneUpdateInSerializer, responses={200: OBJ}),
            "delete": dict(tags=[_T_PAN], summary="Retirer une ligne du panier", description="Supprime une ligne du panier.", parameters=visitor, request=None, responses={200: OBJ}),
        },
        "CommandesView": {
            "get": dict(tags=[_T_CMD], summary="Lister les commandes", description="Liste paginee des commandes visibles : toutes pour un administrateur, celles contenant ses produits pour un fournisseur (telephone masque), les siennes pour un client.", parameters=page + _q(("statut", "Filtrer par statut de commande.", "string")), responses={200: s.CommandeSerializer(many=True)}),
            "post": dict(tags=[_T_CMD], summary="Passer une commande", description="Cree une commande a partir du panier courant. L'en-tete Idempotency-Key est obligatoire : rejouer la meme cle ne cree pas de doublon. La reponse contient jeton_suivi, le jeton du lien de suivi (a conserver : il n'est plus jamais renvoye). Le canal VENTE_DIRECTE est reserve aux fournisseurs et administrateurs.", parameters=visitor + [_h("Idempotency-Key", "Cle unique de la tentative de commande.", True)], request=s.CommandeCreateInSerializer, responses={201: s.CommandeCreeeSerializer}),
        },
        "CommandeDetailView": {
            "get": dict(tags=[_T_CMD], summary="Consulter une commande", description="Retourne le detail d'une commande avec ses lignes et son historique de statuts, si l'appelant y a droit. Un visiteur non connecte envoie le jeton de son lien de suivi dans X-Suivi-Token.", parameters=suivi, responses={200: s.CommandeSerializer}),
        },
        "CommandeSuiviVisiteurView": {
            "get": dict(tags=[_T_CMD], summary="Suivre une commande en tant que visiteur", description="Lien secret de suivi : retourne la commande dont le jeton (jeton_suivi, 192 bits, remis a la creation et dans le message de confirmation) est envoye dans l'en-tete X-Suivi-Token. La reference seule, ou la reference et le telephone, ne suffisent pas.", parameters=suivi, responses={200: s.CommandeSerializer}),
        },
        "CommandeLivraisonView": {
            "get": dict(tags=[_T_CMD], summary="Retrouver la livraison d'une commande", description="Retourne la livraison associee a la commande, ou un identifiant de livraison nul si elle n'est pas encore creee. Un visiteur non connecte envoie X-Suivi-Token.", parameters=suivi, responses={200: OBJ}),
        },
        "CommandePaiementView": {
            "get": dict(tags=[_T_CMD], summary="Retrouver le paiement d'une commande", description="Retourne le paiement rattache a la commande. Reserve au client proprietaire, a l'administrateur et au livreur assigne a la livraison.", responses={200: OBJ}),
        },
        "CommandeCodeRemiseView": {
            "post": dict(tags=[_T_CMD], summary="Obtenir un nouveau code de remise", description="Reserve au compte qui a passe la commande, entre la confirmation et la livraison. Remplace le code precedent ; le corps est vide.", request={"application/json": {"type": "object"}}, responses={200: s.CodeRemiseOutSerializer}),
        },
        "CommandeAnnulerView": {
            "post": dict(tags=[_T_CMD], summary="Annuler une commande", description="Annule une commande (client proprietaire ou administrateur) tant qu'elle n'est pas en livraison. Un motif peut etre fourni.", request=s.CommandeAnnulerInSerializer, responses={200: s.CommandeSerializer}),
        },
        "CommandePreparationView": {
            "patch": dict(tags=[_T_CMD], summary="Faire avancer la preparation d'une commande", description="Passe une commande confirmee a EN_PREPARATION ou PRETE (fournisseur concerne ou administrateur). Les autres transitions sont refusees avec une erreur 409.", request=s.CommandePreparationInSerializer, responses={200: s.CommandeSerializer}),
        },
        "ProduitAvisView": {
            "get": dict(tags=[_T_AVIS], summary="Lister les avis d'un produit", description="Retourne les avis approuves du produit, avec la note moyenne et le nombre total d'avis.", parameters=page, responses={200: s.AvisPublicSerializer(many=True)}),
            "post": dict(tags=[_T_AVIS], summary="Publier un avis", description="Un client note un produit de 1 a 5 apres une commande livree. L'avis est soumis a moderation.", request=s.AvisCreateInSerializer, responses={201: s.AvisSerializer}),
            "delete": dict(tags=[_T_AVIS], summary="Supprimer un avis", description="Supprime un avis (administrateur). L'identifiant idAvis peut etre fourni dans le corps ou en parametre de requete.", parameters=_q(("idAvis", "Identifiant de l'avis a supprimer.", "uuid")), request=s.AvisDeleteInSerializer, responses={204: None}),
        },
        "AvisListView": {
            "get": dict(tags=[_T_AVIS], summary="Moderer et consulter les avis", description="Liste paginee des avis : ceux de ses produits pour un fournisseur, tous pour un administrateur.", parameters=page + _q(("produit", "Filtrer par produit.", "uuid"), ("fournisseur", "Filtrer par fournisseur (administrateur).", "uuid"), ("statut", "Statut de moderation (EN_ATTENTE, APPROUVE...).", "string")), responses={200: s.AvisSerializer(many=True)}),
        },
        "AdminDashboardView": {
            "get": dict(tags=[_T_DASH], summary="Tableau de bord administrateur", description="Chiffre d'affaires du jour et total, commandes par statut, produits en stock bas, livraisons en cours, incidents ouverts et dernieres commandes.", parameters=_q(("date", "Jour de reference (AAAA-MM-JJ), aujourd'hui par defaut.", "date")), responses={200: OBJ}),
        },
        "FournisseurDashboardView": {
            "get": dict(tags=[_T_DASH], summary="Tableau de bord fournisseur", description="Chiffre d'affaires du fournisseur, commandes par statut, produits en stock bas et dernieres commandes.", responses={200: OBJ}),
        },
        "InternalVerifyPinView": {
            "post": dict(tags=[_T_INT], summary="Verifier le code PIN de remise", description="Appel interne du service Livraison : verifie le code PIN que le client donne au livreur.", request=s.InternalVerifyPinInSerializer, responses={200: OBJ}),
        },
        "InternalPaymentConfirmedView": {
            "post": dict(tags=[_T_INT], summary="Confirmer le paiement d'une commande", description="Appel interne du service Paiement : marque la commande comme payee et confirmee.", request=s.InternalPaymentConfirmedInSerializer, responses={200: OBJ}),
        },
        "InternalCommandeStatusView": {
            "post": dict(tags=[_T_INT], summary="Mettre a jour le statut d'une commande", description="Appel interne du service Livraison : fait evoluer le statut de la commande.", request=s.InternalCommandeStatusInSerializer, responses={200: OBJ}),
        },
        "InternalCommandePaymentInfoView": {
            "get": dict(tags=[_T_INT], summary="Informations de paiement d'une commande", description="Appel interne : retourne le montant et l'etat de paiement d'une commande.", responses={200: OBJ}),
        },
        "InternalClientActiveOrdersView": {
            "get": dict(tags=[_T_INT], summary="Commandes actives d'un client", description="Appel interne : retourne les commandes non terminees d'un client.", responses={200: OBJ}),
        },
        "InternalFournisseurProvisionView": {
            "post": dict(tags=[_T_INT], summary="Creer ou mettre a jour un fournisseur", description="Appel interne du service Auth : cree ou met a jour le profil fournisseur d'un utilisateur.", request=s.InternalFournisseurProvisionInSerializer, responses={200: OBJ, 201: OBJ}),
        },
    }


def apply_api_docs(namespace: dict[str, Any]) -> None:
    """Decore chaque methode HTTP des vues listees avec son schema OpenAPI."""
    if not has_spectacular():
        return
    for view_name, methods in _docs().items():
        view = namespace[view_name]
        for method, kwargs in methods.items():
            kw = dict(kwargs)
            setattr(view, method, safe_extend_schema(**kw)(getattr(view, method)))
