"""Business logic for Boutique (Catalogue, Promos, Panier, Commande C-01 TTL, Avis R-04, Outbox R-02)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from okok_common.events import call_internal_service, publish_domain_event
from okok_common.exceptions import (
    ConflictProblem,
    NotFoundProblem,
    ServiceUnavailableProblem,
    UnprocessableProblem,
    require_int,
    require_uuid,
)

from . import ia
from .models import (
    Commande,
    EvenementOutbox,
    HistoriqueStatutCommande,
    LigneCommande,
    LigneCommandeSupplement,
    LignePanier,
    OffrePromotionnelle,
    Panier,
    Produit,
    Supplement,
)


logger = logging.getLogger("okok.boutique")

# Appels inter-services rates, rejoues par replay_outbox() (commande run_scheduler).
OUTBOX_CRENEAU_A_CONFIRMER = "CRENEAU_A_CONFIRMER"
OUTBOX_LIVRAISON_A_CREER = "LIVRAISON_A_CREER"
OUTBOX_REMBOURSEMENT_A_RELANCER = "REMBOURSEMENT_A_RELANCER"
OUTBOX_REJOUABLES = (OUTBOX_CRENEAU_A_CONFIRMER, OUTBOX_LIVRAISON_A_CREER, OUTBOX_REMBOURSEMENT_A_RELANCER)
OUTBOX_MAX_TENTATIVES = 10
OUTBOX_DELAI_MAX_SEC = 3600


def schedule_outbox_retry(type_evenement: str, charge_json: dict[str, Any]) -> EvenementOutbox:
    """Enregistre un appel inter-services rate pour qu'il soit retente dans 60 s."""
    return EvenementOutbox.objects.create(
        type_evenement=type_evenement,
        charge_json=charge_json,
        nb_tentatives=1,
        prochaine_tentative=timezone.now() + timedelta(seconds=60),
    )


def request_delivery_creation(cmd: Commande, correlation_id: str = "") -> bool:
    """Demande a Livraison de creer la course d'une commande prete. True si la course existe."""
    nb_articles = sum(lc.quantite for lc in cmd.lignes.all())
    code_http, _ = call_internal_service(
        f"{settings.LIVRAISON_INTERNAL_URL}/livraisons",
        method="POST",
        payload={
            "idCommande": str(cmd.id_commande),
            "referenceCommande": cmd.reference,
            "idClientRef": str(cmd.id_client_ref) if cmd.id_client_ref else None,
            "idCreneauRef": str(cmd.id_creneau_ref),
            "idZoneRef": str(cmd.id_zone_ref),
            "fraisLivraison": str(cmd.frais_livraison),
            "nomDestinataire": cmd.nom_visiteur or "Client",
            "telDestinataire": cmd.tel_visiteur or "",
            "adresseLivraison": cmd.adresse_livraison,
            "repereLivraison": cmd.repere_livraison,
            "nbArticles": nb_articles,
        },
        correlation_id=correlation_id,
    )
    return code_http in (200, 201)


def confirm_slot_reservation(id_commande: str, correlation_id: str = "") -> bool:
    """Demande a Livraison de rendre definitive la reservation de creneau d'une commande payee.

    Renvoie False seulement si l'appel doit etre retente (Livraison injoignable ou en erreur).
    404 = aucune reservation pour cette commande : rien a confirmer, pas de nouvel essai.
    """
    code_http, _ = call_internal_service(
        f"{settings.LIVRAISON_INTERNAL_URL}/creneaux/reservations/{id_commande}/confirm",
        method="POST",
        correlation_id=correlation_id,
    )
    return code_http in (200, 404)


def _hash_pin(pin: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode("utf-8"), pin.encode("utf-8"), hashlib.sha256).hexdigest()


def _compute_promo_for_product(produit: Produit, offres: list[OffrePromotionnelle]) -> tuple[Decimal, OffrePromotionnelle | None]:
    for offre in offres:
        prod_ids = {p.produit_id for p in offre.cibles_produits.all()}
        menu_ids = {m.menu_id for m in offre.cibles_menus.all()}
        if produit.id_produit in prod_ids or produit.menu_id in menu_ids:
            if offre.type_reduction == "POURCENTAGE":
                remise = (produit.prix_fcfa * offre.valeur / Decimal("100")).quantize(Decimal("1"))
            else:
                remise = min(produit.prix_fcfa, offre.valeur.quantize(Decimal("1")))
            return remise, offre
    return Decimal("0"), None


def resolve_or_create_panier(user_id: str | None, jeton_visiteur: str | None) -> Panier:
    exp = timezone.now() + timedelta(days=3)
    if user_id:
        try:
            panier, _ = Panier.objects.get_or_create(id_client_ref=user_id, defaults={"date_expiration": exp})
            return panier
        except IntegrityError:
            return Panier.objects.filter(id_client_ref=user_id).first()
    if jeton_visiteur:
        try:
            u = uuid.UUID(str(jeton_visiteur))
            panier, _ = Panier.objects.get_or_create(jeton_visiteur=u, defaults={"date_expiration": exp})
            return panier
        except (ValueError, IntegrityError):
            pass
    return Panier.objects.create(date_expiration=exp)


def normalize_supplements(raw_supps: Any, menu_supps_by_id: dict[str, Supplement]) -> list[dict[str, Any]]:
    if not raw_supps:
        return []
    if not isinstance(raw_supps, list):
        raise UnprocessableProblem("Le champ 'supplements' doit être une liste.")
    aggregated: dict[str, int] = {}
    for entry in raw_supps:
        if not isinstance(entry, dict):
            raise UnprocessableProblem("Chaque supplément doit être un objet {id_supplement, quantite}.")
        s_id = require_uuid(entry.get("id_supplement") or entry.get("idSupplement"), "id_supplement")
        if s_id not in menu_supps_by_id:
            raise UnprocessableProblem(f"Supplément {s_id} non autorisé pour ce menu.")
        s_qte = require_int(entry.get("quantite", 1), "quantite", min_val=1)
        new_qte = aggregated.get(s_id, 0) + s_qte
        supp_obj = menu_supps_by_id[s_id]
        if new_qte > supp_obj.qte_max_par_plat:
            raise UnprocessableProblem(f"Quantité max dépassée pour {supp_obj.nom} ({supp_obj.qte_max_par_plat}).")
        aggregated[s_id] = new_qte
    return [{"id_supplement": sid, "quantite": q} for sid, q in sorted(aggregated.items())]


def texte_lien_suivi(cmd: Commande) -> str:
    """Lien secret de suivi (R32) ajoute au message de commande, si l'adresse publique du site est configuree."""
    base = getattr(settings, "FRONTEND_BASE_URL", "").rstrip("/")
    if not base or not cmd.jeton_suivi:
        return ""
    # Le jeton est dans le fragment (#) : il n'est jamais envoye au serveur ni ecrit dans ses journaux.
    return f" Suivi : {base}/suivi/{cmd.id_commande}#{cmd.jeton_suivi}"


class BoutiqueService:
    @staticmethod
    @transaction.atomic
    def create_order(
        *,
        user_id: str | None,
        jeton_visiteur: str | None,
        idemp_key: str,
        mode_remise: str,
        id_creneau_ref: str,
        id_zone_ref: str | None,
        nom_destinataire: str = "",
        tel_destinataire: str = "",
        adresse_livraison: str = "",
        repere_livraison: str = "",
        frais_livraison_fcfa: int = 0,
        canal_vente: str = "EN_LIGNE",
        correlation_id: str = "",
        ip: str = "",
    ) -> Commande:
        idemp_uuid = require_uuid(idemp_key, "Idempotency-Key")
        creneau_uuid = require_uuid(id_creneau_ref, "idCreneau")
        mode = str(mode_remise).upper()
        if mode not in ("LIVRAISON", "RETRAIT"):
            raise UnprocessableProblem("modeRemise invalide (LIVRAISON ou RETRAIT attendu).")
        canal = str(canal_vente).upper()
        if canal not in ("EN_LIGNE", "VENTE_DIRECTE"):
            raise UnprocessableProblem("canalVente invalide (EN_LIGNE ou VENTE_DIRECTE attendu).")

        existing = Commande.objects.filter(cle_idempotence=idemp_uuid).first()
        if existing:
            return existing

        zone_uuid: str | None = None
        if mode == "LIVRAISON":
            zone_uuid = require_uuid(id_zone_ref, "idZone")

        # Préremplissage depuis Auth si client connecté et champs manquants
        final_nom = nom_destinataire.strip()
        final_tel = tel_destinataire.strip()
        final_addr = adresse_livraison.strip()
        if user_id and (not final_nom or not final_tel or not final_addr):
            a_code, a_resp = call_internal_service(
                f"{getattr(settings, 'AUTH_INTERNAL_URL', 'http://auth:8000/internal')}/users/{user_id}",
                method="GET",
                correlation_id=correlation_id,
            )
            if a_code == 200:
                if not final_nom:
                    final_nom = f"{a_resp.get('nom', '')} {a_resp.get('prenom', '')}".strip()
                if not final_tel:
                    final_tel = str(a_resp.get("telephone", "")).strip()
                if not final_addr:
                    final_addr = str(a_resp.get("adresse", "")).strip()

        panier_base = resolve_or_create_panier(user_id, jeton_visiteur)
        panier = Panier.objects.select_for_update().get(id_panier=panier_base.id_panier)
        lignes = list(
            panier.lignes.select_related("produit__menu", "produit__fournisseur", "accompagnement")
            .order_by("produit_id", "id_ligne_panier")
        )
        if not lignes:
            raise UnprocessableProblem("Le panier est vide.")

        if not user_id and (not final_nom or not final_tel):
            raise UnprocessableProblem("Nom et téléphone du destinataire requis pour une commande visiteur.")
        if canal == "EN_LIGNE":
            _limiter_commandes_en_attente(user_id=user_id, telephone=final_tel, ip=ip)

        if getattr(settings, "ORDER_WINDOW_ENABLED", False):
            dispo_code, dispo_resp = call_internal_service(
                f"{settings.LIVRAISON_INTERNAL_URL}/creneaux/{creneau_uuid}/disponibilite",
                method="GET",
                correlation_id=correlation_id,
            )
            if dispo_code == 200 and not dispo_resp.get("disponible"):
                raise UnprocessableProblem("Commandes fermées ou créneau indisponible.")

        frais = Decimal("0")
        if mode == "LIVRAISON":
            z_code, z_resp = call_internal_service(
                f"{settings.LIVRAISON_INTERNAL_URL}/zones/{zone_uuid}",
                method="GET",
                correlation_id=correlation_id,
            )
            if z_code == 404:
                raise UnprocessableProblem("Zone de livraison introuvable ou inactive.")
            if z_code != 200 or "tarif_fcfa" not in z_resp:
                # Le tarif vient toujours de Livraison, jamais du client (refus par defaut si elle ne repond pas).
                raise ServiceUnavailableProblem("Vérification de la zone de livraison impossible pour le moment, réessayez.")
            frais = Decimal(str(z_resp["tarif_fcfa"]))

        now = timezone.now()
        active_offers = list(
            OffrePromotionnelle.objects.filter(statut="ACTIVE", date_debut__lte=now, date_fin__gte=now)
            .prefetch_related("cibles_produits", "cibles_menus")
            .order_by("-date_debut")
        )
        supp_ids: set[str] = set()
        for lp in lignes:
            for s_entry in lp.supplements_json or []:
                if isinstance(s_entry, dict) and s_entry.get("id_supplement"):
                    supp_ids.add(str(s_entry["id_supplement"]))
        supps_map = {str(s.id_supplement): s for s in Supplement.objects.filter(id_supplement__in=supp_ids)} if supp_ids else {}

        reserved_items: list[tuple[Produit, int]] = []
        low_stock_alerts: list[tuple[Produit, int]] = []
        for lp in lignes:
            updated = Produit.objects.filter(
                id_produit=lp.produit.id_produit,
                statut_publication="PUBLIE",
                stock_disponible__gte=lp.quantite,
            ).update(
                stock_disponible=F("stock_disponible") - lp.quantite,
                stock_reserve=F("stock_reserve") + lp.quantite,
            )
            if not updated:
                raise ConflictProblem(f"Stock insuffisant pour {lp.produit.nom}.")
            reserved_items.append((lp.produit, lp.quantite))
            new_avail = lp.produit.stock_disponible - lp.quantite
            if new_avail <= lp.produit.stock_seuil_critique:
                low_stock_alerts.append((lp.produit, new_avail))

        temp_order_id = uuid.uuid4()
        code_http, resp_liv = call_internal_service(
            f"{settings.LIVRAISON_INTERNAL_URL}/creneaux/{creneau_uuid}/reserve",
            method="POST",
            payload={"idCommande": str(temp_order_id), "ttlMin": 15},
            correlation_id=correlation_id,
        )
        if code_http not in (200, 201):
            for prod, qty in reserved_items:
                Produit.objects.filter(id_produit=prod.id_produit).update(
                    stock_disponible=F("stock_disponible") + qty,
                    stock_reserve=F("stock_reserve") - qty,
                )
            raise ConflictProblem(resp_liv.get("detail", "Créneau complet ou indisponible."))

        montant_produits = Decimal("0")
        montant_remise = Decimal("0")
        best_offre: OffrePromotionnelle | None = None
        line_payloads: list[dict[str, Any]] = []

        for lp in lignes:
            prod = lp.produit
            remise_u, offre = _compute_promo_for_product(prod, active_offers)
            if offre and not best_offre:
                best_offre = offre
            pu = prod.prix_fcfa
            line_sub = (pu - remise_u) * lp.quantite

            supp_models: list[tuple[Supplement, int, Decimal]] = []
            for s_entry in lp.supplements_json or []:
                s_id = str(s_entry.get("id_supplement", ""))
                s_qte = int(s_entry.get("quantite", 1))
                supp = supps_map.get(s_id)
                if supp and s_qte > 0:
                    s_sub = supp.prix_fcfa * s_qte
                    line_sub += s_sub
                    supp_models.append((supp, s_qte, s_sub))

            montant_produits += pu * lp.quantite
            montant_remise += remise_u * lp.quantite
            line_payloads.append({
                "lp": lp,
                "pu": pu,
                "remise_u": remise_u,
                "line_sub": line_sub,
                "supp_models": supp_models,
            })

        montant_total = sum((x["line_sub"] for x in line_payloads), Decimal("0")) + frais

        try:
            cmd = Commande.objects.create(
                id_commande=temp_order_id,
                id_client_ref=user_id,
                id_creneau_ref=creneau_uuid,
                id_zone_ref=zone_uuid,
                offre_promo=best_offre,
                cle_idempotence=idemp_uuid,
                reference=f"OKK-{secrets.token_hex(4).upper()}",
                nom_visiteur=final_nom,
                tel_visiteur=final_tel,
                adresse_livraison=final_addr,
                repere_livraison=repere_livraison.strip(),
                mode_remise=mode,
                canal_vente=canal,
                montant_produits=montant_produits,
                frais_livraison=frais,
                montant_remise=montant_remise,
                montant_total=montant_total,
                statut_commande="EN_ATTENTE_PAIEMENT",
                expire_reservation_a=now + timedelta(minutes=15),
            )
        except IntegrityError as exc:
            call_internal_service(
                f"{settings.LIVRAISON_INTERNAL_URL}/creneaux/reservations/{temp_order_id}",
                method="DELETE",
                correlation_id=correlation_id,
            )
            raise ConflictProblem("Commande déjà créée pour cette Idempotency-Key.") from exc

        for entry in line_payloads:
            lp = entry["lp"]
            lc = LigneCommande.objects.create(
                commande=cmd,
                produit=lp.produit,
                accompagnement=lp.accompagnement,
                nom_produit_snapshot=lp.produit.nom,
                prix_unitaire_snapshot=entry["pu"],
                montant_remise_ligne=entry["remise_u"] * lp.quantite,
                nom_accomp_snapshot=lp.accompagnement.nom if lp.accompagnement else "",
                quantite=lp.quantite,
                sous_total=entry["line_sub"],
            )
            for supp, s_qte, s_sub in entry["supp_models"]:
                LigneCommandeSupplement.objects.create(
                    ligne_commande=lc,
                    supplement=supp,
                    nom_supp_snapshot=supp.nom,
                    quantite=s_qte,
                    prix_unitaire_snapshot=supp.prix_fcfa,
                    sous_total=s_sub,
                )

        HistoriqueStatutCommande.objects.create(
            commande=cmd, ancien_statut="", nouveau_statut="EN_ATTENTE_PAIEMENT", auteur_ref=user_id
        )
        EvenementOutbox.objects.create(
            type_evenement="COMMANDE_CREEE",
            charge_json={"id_commande": str(cmd.id_commande), "reference": cmd.reference, "montant_total": str(montant_total)},
        )
        panier.lignes.all().delete()

        for prod, new_avail in low_stock_alerts:
            publish_domain_event(
                "events:notification",
                {
                    "id_evenement_source": f"stock-low:{prod.id_produit}:{cmd.id_commande}",
                    "code_evenement": "ALERTE_STOCK_BAS",
                    "id_utilisateur_ref": str(prod.fournisseur.id_utilisateur_ref),
                    "canal": "IN_APP",
                    "contact_destinataire": prod.fournisseur.telephone,
                    "langue": "fr",
                    "variables": {"produit": prod.nom, "stock": new_avail},
                },
            )

        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"cmd-created:{cmd.id_commande}",
                "code_evenement": "COMMANDE_CREEE",
                "id_utilisateur_ref": str(user_id or ""),
                "canal": "SMS",
                "contact_destinataire": final_tel or "client",
                "langue": "fr",
                "variables": {"reference": cmd.reference, "montant": str(montant_total), "suivi": texte_lien_suivi(cmd)},
            },
        )
        return cmd

    @staticmethod
    @transaction.atomic
    def cancel_order(*, id_commande: str, motif: str, actor_id: str | None, actor_role: str = "CLIENT", correlation_id: str = "") -> Commande:
        if not motif.strip():
            raise UnprocessableProblem("Le motif d'annulation est obligatoire.")
        cmd = Commande.objects.select_for_update().filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        if cmd.statut_commande in ("EN_LIVRAISON", "LIVREE", "ANNULEE", "EXPIREE"):
            raise ConflictProblem(f"Commande non annulable au statut {cmd.statut_commande}.")
        if actor_role.upper() != "ADMIN" and cmd.statut_commande in ("EN_PREPARATION", "PRETE"):
            raise ConflictProblem("Annulation client impossible après le début de la préparation.")

        was_paid = cmd.statut_commande in ("CONFIRMEE", "EN_PREPARATION", "PRETE")
        ancien = cmd.statut_commande
        cmd.statut_commande = "ANNULEE"
        cmd.save(update_fields=["statut_commande"])

        for lc in cmd.lignes.select_related("produit").order_by("produit_id"):
            if was_paid:
                Produit.objects.filter(id_produit=lc.produit_id).update(stock_disponible=F("stock_disponible") + lc.quantite)
            else:
                Produit.objects.filter(id_produit=lc.produit_id).update(
                    stock_disponible=F("stock_disponible") + lc.quantite,
                    stock_reserve=F("stock_reserve") - lc.quantite,
                )

        liv_code, _ = call_internal_service(
            f"{settings.LIVRAISON_INTERNAL_URL}/creneaux/reservations/{cmd.id_commande}",
            method="DELETE",
            correlation_id=correlation_id,
        )
        if was_paid:
            pay_code, _ = call_internal_service(
                f"{settings.PAIEMENT_INTERNAL_URL}/paiements/refund",
                method="POST",
                payload={"idCommande": str(cmd.id_commande), "motif": motif},
                correlation_id=correlation_id,
            )
            if pay_code >= 500:
                schedule_outbox_retry(OUTBOX_REMBOURSEMENT_A_RELANCER, {"id_commande": str(cmd.id_commande), "motif": motif})

        HistoriqueStatutCommande.objects.create(
            commande=cmd, ancien_statut=ancien, nouveau_statut="ANNULEE", auteur_ref=actor_id
        )
        if was_paid:
            ia.queue_cancellation(cmd)
        EvenementOutbox.objects.create(
            type_evenement="COMMANDE_ANNULEE",
            charge_json={"id_commande": str(cmd.id_commande), "motif": motif, "liv_sync_code": liv_code},
        )
        return cmd

    @staticmethod
    @transaction.atomic
    def confirm_payment(*, id_commande: str, ref_tx: str = "") -> tuple[Commande, str]:
        cmd = Commande.objects.select_for_update().filter(id_commande=id_commande).first()
        if not cmd:
            raise NotFoundProblem("Commande introuvable.")
        if cmd.statut_commande in ("ANNULEE", "EXPIREE"):
            raise ConflictProblem(f"Impossible de confirmer le paiement : commande {cmd.statut_commande}.")
        if cmd.statut_commande in ("CONFIRMEE", "EN_PREPARATION", "PRETE", "EN_LIVRAISON", "LIVREE"):
            return cmd, "ALREADY_CONFIRMED"

        pin = f"{secrets.randbelow(10000):04d}"
        ancien = cmd.statut_commande
        cmd.statut_commande = "CONFIRMEE"
        cmd.code_remise_hache = _hash_pin(pin)
        cmd.save(update_fields=["statut_commande", "code_remise_hache"])

        for lc in cmd.lignes.order_by("produit_id"):
            Produit.objects.filter(id_produit=lc.produit_id, stock_reserve__gte=lc.quantite).update(
                stock_reserve=F("stock_reserve") - lc.quantite
            )

        HistoriqueStatutCommande.objects.create(commande=cmd, ancien_statut=ancien, nouveau_statut="CONFIRMEE")
        # La reservation de creneau devient definitive : sinon Livraison la rend apres le TTL de 15 min.
        if not confirm_slot_reservation(str(cmd.id_commande)):
            schedule_outbox_retry(OUTBOX_CRENEAU_A_CONFIRMER, {"id_commande": str(cmd.id_commande)})
        ia.queue_sale(cmd)
        EvenementOutbox.objects.create(
            type_evenement="COMMANDE_CONFIRMEE",
            charge_json={"id_commande": str(cmd.id_commande), "ref_tx": ref_tx},
        )
        publish_domain_event(
            "events:notification",
            {
                "id_evenement_source": f"cmd-paid:{cmd.id_commande}",
                "code_evenement": "COMMANDE_CONFIRMEE",
                "id_utilisateur_ref": str(cmd.id_client_ref or ""),
                "canal": "SMS",
                "contact_destinataire": cmd.tel_visiteur or "client",
                "langue": "fr",
                "variables": {"reference": cmd.reference, "pin": pin},
            },
        )
        return cmd, pin

    @staticmethod
    def renew_pin(cmd: Commande) -> str:
        """Remplace le code de remise (seul son hache est conserve, il ne se relit pas)."""
        if cmd.statut_commande not in ("CONFIRMEE", "EN_PREPARATION", "PRETE", "EN_LIVRAISON"):
            raise ConflictProblem(f"Aucun code de remise pour une commande {cmd.statut_commande}.")
        pin = f"{secrets.randbelow(10000):04d}"
        cmd.code_remise_hache = _hash_pin(pin)
        cmd.save(update_fields=["code_remise_hache"])
        return pin

    @staticmethod
    def verify_pin(*, cmd: Commande, code_pin: str) -> bool:
        if not cmd.code_remise_hache:
            return False
        return hmac.compare_digest(cmd.code_remise_hache, _hash_pin(code_pin))

    @staticmethod
    def expire_unpaid_orders() -> int:
        now = timezone.now()
        expired_ids = list(
            Commande.objects.filter(statut_commande="EN_ATTENTE_PAIEMENT", expire_reservation_a__lt=now)
            .values_list("id_commande", flat=True)[:100]
        )
        count = 0
        for cid in expired_ids:
            with transaction.atomic():
                cmd = (
                    Commande.objects.select_for_update(skip_locked=True)
                    .filter(id_commande=cid, statut_commande="EN_ATTENTE_PAIEMENT")
                    .first()
                )
                if not cmd:
                    continue
                cmd.statut_commande = "EXPIREE"
                cmd.save(update_fields=["statut_commande"])
                for lc in cmd.lignes.order_by("produit_id"):
                    Produit.objects.filter(id_produit=lc.produit_id).update(
                        stock_disponible=F("stock_disponible") + lc.quantite,
                        stock_reserve=F("stock_reserve") - lc.quantite,
                    )
                HistoriqueStatutCommande.objects.create(
                    commande=cmd, ancien_statut="EN_ATTENTE_PAIEMENT", nouveau_statut="EXPIREE"
                )
            call_internal_service(f"{settings.LIVRAISON_INTERNAL_URL}/creneaux/reservations/{cid}", method="DELETE")
            count += 1
        return count

    @staticmethod
    def replay_outbox(limit: int = 50) -> int:
        """Rejoue les appels inter-services rates dont l'heure de nouvelle tentative est passee.

        Delai exponentiel (60 s, 120 s, ... plafonne a 1 h). Apres OUTBOX_MAX_TENTATIVES essais,
        la ligne passe en ECHEC et une erreur est journalisee pour traitement manuel.
        Renvoie le nombre d'appels aboutis.
        """
        now = timezone.now()
        ids = list(
            EvenementOutbox.objects.filter(
                type_evenement__in=OUTBOX_REJOUABLES,
                statut_publication="EN_ATTENTE",
                prochaine_tentative__lte=now,
            )
            .order_by("prochaine_tentative")
            .values_list("id_evenement", flat=True)[:limit]
        )
        reussis = 0
        for id_evt in ids:
            with transaction.atomic():
                evt = (
                    EvenementOutbox.objects.select_for_update(skip_locked=True)
                    .filter(id_evenement=id_evt, statut_publication="EN_ATTENTE")
                    .first()
                )
                if not evt:
                    continue
                ok = _replay_outbox_event(evt)
                evt.nb_tentatives += 1
                if ok:
                    evt.statut_publication = "PUBLIE"
                    evt.publie_a = timezone.now()
                    reussis += 1
                elif evt.nb_tentatives >= OUTBOX_MAX_TENTATIVES:
                    evt.statut_publication = "ECHEC"
                    logger.error(
                        "Outbox %s %s abandonne apres %s tentatives : traitement manuel requis.",
                        evt.type_evenement, evt.id_evenement, evt.nb_tentatives,
                    )
                else:
                    delai = min(60 * 2 ** (evt.nb_tentatives - 1), OUTBOX_DELAI_MAX_SEC)
                    evt.prochaine_tentative = timezone.now() + timedelta(seconds=delai)
                evt.save(update_fields=["statut_publication", "publie_a", "nb_tentatives", "prochaine_tentative"])
        return reussis


def _replay_outbox_event(evt: EvenementOutbox) -> bool:
    """Execute l'appel d'une ligne d'outbox. True si l'action est faite ou n'a plus lieu d'etre."""
    id_commande = str(evt.charge_json.get("id_commande", ""))
    if evt.type_evenement == OUTBOX_CRENEAU_A_CONFIRMER:
        return confirm_slot_reservation(id_commande)
    if evt.type_evenement == OUTBOX_LIVRAISON_A_CREER:
        cmd = Commande.objects.filter(id_commande=id_commande).first()
        if not cmd or cmd.statut_commande != "PRETE":
            return True  # commande annulee ou deja partie : plus de course a creer
        return request_delivery_creation(cmd)
    if evt.type_evenement == OUTBOX_REMBOURSEMENT_A_RELANCER:
        code_http, _ = call_internal_service(
            f"{settings.PAIEMENT_INTERNAL_URL}/paiements/refund",
            method="POST",
            payload={"idCommande": id_commande, "motif": str(evt.charge_json.get("motif", ""))},
        )
        if 400 <= code_http < 500:
            # 409 : deja rembourse ou aucun paiement remboursable. Rejouer ne changera rien.
            logger.warning("Remboursement de %s refuse par Paiement (HTTP %s), relance arretee.", id_commande, code_http)
        return code_http < 500
    logger.warning("Type d'outbox non rejouable : %s", evt.type_evenement)
    return True


# R37 / R38 : regroupe en fin de fichier.
from django.db.models import Q  # noqa: E402
from okok_common.exceptions import TooManyRequestsProblem  # noqa: E402


def _limiter_commandes_en_attente(*, user_id: str | None, telephone: str, ip: str) -> None:
    """R38 : limite les commandes non payees par telephone (ou compte) et le nombre de commandes par adresse IP."""
    max_attente = int(getattr(settings, "COMMANDES_EN_ATTENTE_MAX", 3))
    en_attente = Commande.objects.filter(statut_commande="EN_ATTENTE_PAIEMENT", expire_reservation_a__gt=timezone.now())
    cibles = Q(tel_visiteur=telephone) if telephone else Q()
    if user_id:
        cibles = (cibles | Q(id_client_ref=user_id)) if telephone else Q(id_client_ref=user_id)
    if (telephone or user_id) and en_attente.filter(cibles).count() >= max_attente:
        raise TooManyRequestsProblem(
            f"Vous avez déjà {max_attente} commandes en attente de paiement. Payez-les ou attendez leur expiration (15 min)."
        )
    redis_client = getattr(settings, "OKOK_REDIS_CACHE", None)
    if not ip or redis_client is None:
        return
    cle = f"okok:commandes:ip:{ip}"
    try:
        nb = redis_client.incr(cle)
        if nb == 1:
            redis_client.expire(cle, 15 * 60)
    except Exception:  # cache indisponible : la limite par telephone reste active
        logger.warning("R38 : compteur de commandes par IP indisponible")
        return
    if nb > int(getattr(settings, "COMMANDES_PAR_IP_MAX_15MIN", 10)):
        raise TooManyRequestsProblem("Trop de commandes depuis cette connexion. Réessayez dans quelques minutes.")
