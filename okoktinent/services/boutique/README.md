# API Microservice `boutique` — Catalogue, Promotions, Panier, Commandes & Avis

- **Base URL via Nginx Gateway** : `/api/v1` (`http://localhost:8080/api/v1`)
- **Format d'erreur standard** : RFC 7807 (`Content-Type: application/problem+json`)
- **Pagination** : `?cursor=<opaque>&limit=20` (max `100`)
- **Sécurité** : les routes `/internal/*` sont strictement bloquées (`403`) par Nginx et réservées aux appels inter-services.

---

## 1. Tableau récapitulatif des endpoints

### Catalogue, Options & Promotions
| Méthode | Chemin | Accès / Rôles | Description | Codes HTTP |
|---|---|---|---|---|
| `GET` | `/api/v1/menus` | Public / `ADMIN` | Lister menus (`?inclureInactifs=true` réservé `ADMIN`) | `200`, `403` |
| `POST` | `/api/v1/menus` | `ADMIN` | Créer un menu (`PLAT_CUISINE` requiert ≥ 1 accompagnement) | `201`, `403`, `404`, `409`, `422` |
| `PATCH` | `/api/v1/menus/{id}` | `ADMIN` | Modifier un menu, son statut ou ses accompagnements/suppléments | `200`, `403`, `404`, `409`, `422` |
| `DELETE` | `/api/v1/menus/{id}` | `ADMIN` | Retirer un menu (`UC-12` : refusé `409` si produits actifs liés) | `200`, `403`, `404`, `409` |
| `GET` | `/api/v1/menus/options` | Public | Lister tous les accompagnements actifs et suppléments autorisés | `200` |
| `POST` | `/api/v1/menus/options` | `ADMIN` | Créer un `ACCOMPAGNEMENT` ou `SUPPLEMENT` | `201`, `403`, `422` |
| `GET` | `/api/v1/produits` | Public / `FOURNISSEUR` | Lister produits (`?categorie=...&disponible=true`, ou `?mine=true` pour mes produits incl. brouillons) | `200`, `401`, `403` |
| `GET` | `/api/v1/produits/{id}` | Public (owner/admin si `BROUILLON`) | Fiche détaillée produit + `accompagnements` & `supplements` du menu (`404` si `RETIRE`) | `200`, `404` |
| `POST` | `/api/v1/produits` | `FOURNISSEUR`, `ADMIN` | Publier un produit rattaché à un menu (`imageUrl` supporté) | `201`, `403`, `404`, `409`, `422` |
| `PATCH` | `/api/v1/produits/{id}` | `FOURNISSEUR` (owner), `ADMIN` | Modifier prix/stock/image/description (verrou optimiste `version`) | `200`, `403`, `404`, `409`, `422` |
| `DELETE` | `/api/v1/produits/{id}` | `FOURNISSEUR` (owner), `ADMIN` | Retirer produit (`RETIRE`) et purger des paniers | `200`, `403`, `404` |
| `GET` | `/api/v1/promotions` | Public | Lister promotions (`?statut=ACTIVE\|PROGRAMMEE\|ANNULEE`) | `200` |
| `POST` | `/api/v1/promotions` | `ADMIN` | Créer une promo (`produits` OU `menus`) | `201`, `403`, `404`, `422` |
| `DELETE` | `/api/v1/promotions/{id}` | `ADMIN` | Annuler immédiatement une promotion | `200`, `403`, `404` |

### Panier, Commandes & Avis
| Méthode | Chemin | Accès / Rôles | Description | Codes HTTP |
|---|---|---|---|---|
| `GET` | `/api/v1/panier/lignes` | Public (`Visiteur` via `X-Visitor-Token` ou `CLIENT`) | Consulter le panier courant | `200` |
| `POST` | `/api/v1/panier/lignes` | Public (`Visiteur` / `CLIENT`) | Ajouter produit + accompagnement + suppléments | `200`, `409`, `422` |
| `PATCH` | `/api/v1/panier/lignes/{id}` | Public (`Visiteur` / `CLIENT`) | Fixer quantité `>= 1` (`422` si `0`, `409` si > stock) ; renvoie panier complet | `200`, `404`, `409`, `422` |
| `DELETE` | `/api/v1/panier/lignes/{id}` | Public (`Visiteur` / `CLIENT`) | Supprimer une ligne du panier | `200`, `404` |
| `GET` | `/api/v1/commandes` | `CLIENT`, `FOURNISSEUR` (ses commandes), `ADMIN` | Historique paginé (`?statut=...`) ; téléphone client masqué côté fournisseur | `200`, `401` |
| `GET` | `/api/v1/commandes/suivi` | Public (`Visiteur`) | Consulter une commande par son lien secret de suivi : en-tête `X-Suivi-Token: <jeton_suivi>` (la référence et le téléphone ne suffisent pas, R32) | `200`, `404` |
| `GET` | `/api/v1/commandes/{id}` | `CLIENT`, `FOURNISSEUR`, `ADMIN` ou `Visiteur` (en-tête `X-Suivi-Token`) | Détail complet + destinataire + adresse + lignes + historique | `200`, `403`, `404` |
| `GET` | `/api/v1/commandes/{id}/livraison` | Idem `GET /commandes/{id}` | Retrouver la livraison & suivi GPS (`id_livraison: null` si pas encore prête) | `200`, `403`, `404` |
| `GET` | `/api/v1/commandes/{id}/paiement` | `CLIENT` (owner), `LIVREUR` (assigné), `ADMIN` | Retrouver le paiement lié (`id_paiement`, `mode_paiement`, `statut_paiement`) | `200`, `403`, `404` |
| `POST` | `/api/v1/commandes` | Public (`Visiteur` / `CLIENT`) | Passer commande (`Idempotency-Key` + destinataire/adresse). La réponse `201` contient `jeton_suivi` (192 bits), remis une seule fois | `201`, `403`, `409`, `422` |
| `POST` | `/api/v1/commandes/{id}/annuler` | `CLIENT` (avant prép.), `ADMIN` | Annuler commande avec `motifAnnulation` obligatoire | `200`, `403`, `404`, `409`, `422` |
| `PATCH` | `/api/v1/commandes/{id}/preparation` | `FOURNISSEUR` (impliqué), `ADMIN` | Passer en `EN_PREPARATION` ou `PRETE` (crée la course Livraison) | `200`, `403`, `404`, `409`, `422` |
| `GET` | `/api/v1/produits/{id}/avis` | Public | Lister avis approuvés d'un produit + `summary: {moyenne, nombre_avis}` | `200`, `404` |
| `POST` | `/api/v1/produits/{id}/avis` | `CLIENT` (`LIVREE` vérifiée) | Déposer une note (1–5) + commentaire (1 avis par achat) | `201`, `403`, `409`, `422` |
| `DELETE` | `/api/v1/produits/{id}/avis?idAvis=...` | `ADMIN` | Supprimer un avis modéré | `200`, `403`, `404`, `422` |
| `GET` | `/api/v1/avis` | `FOURNISSEUR` (ses produits), `ADMIN` (tous) | Liste paginée pour modération (`?produit=&fournisseur=&statut=`) | `200`, `403`, `422` |
| `GET` | `/api/v1/admin/tableau-de-bord` | `ADMIN` | KPIs CA jour/période, statuts, stock bas, livraisons/incidents, 10 dernières | `200`, `403`, `422` |
| `GET` | `/api/v1/fournisseur/tableau-de-bord` | `FOURNISSEUR` | KPIs CA fournisseur, statuts, stocks bas, 10 dernières commandes | `200`, `403` |

---


### Bornes anti-abus (R37, R38)

* Quantité par article : de 1 à `QUANTITE_MAX_PAR_ARTICLE` (20), cumul compris ; au plus `PANIER_LIGNES_MAX` (30) lignes par panier (`422` au-delà).
* Commande en ligne refusée (`429`) si le même téléphone ou le même compte a déjà `COMMANDES_EN_ATTENTE_MAX` (3) commandes non payées et non expirées, ou si la même adresse IP a passé plus de `COMMANDES_PAR_IP_MAX_15MIN` (10) commandes en 15 minutes (compteur Redis ; sans cache, seule la limite par téléphone s'applique). Les ventes directes (fournisseur, admin) ne sont pas limitées.
* Les réservations non payées sont libérées après 15 minutes (déjà en place).

## 2. Contrats détaillés clés

### En-tête visiteur `X-Visitor-Token` (Panier sans connexion)
1. Au premier `GET /api/v1/panier/lignes` ou `POST /api/v1/panier/lignes` sans JWT, la réponse retourne :
```json
{
  "id_panier": "uuid",
  "jeton_visiteur": "uuid-a-persister-dans-localStorage",
  "lignes": []
}
```
2. Le frontend **DOIT** sauvegarder `jeton_visiteur` dans `localStorage` et l'envoyer dans le header `X-Visitor-Token: <uuid>` pour les requêtes panier et commande visiteur suivantes.

### `POST /api/v1/panier/lignes`
```json
{
  "idProduit": "uuid-produit",
  "idAccomp": "uuid-accompagnement-optionnel-pour-feuilles",
  "quantite": 2,
  "supplements": [
    {"id_supplement": "uuid-sucre-brun", "quantite": 1}
  ]
}
```
> Deux ajouts identiques (`idProduit` + `idAccomp` + mêmes `supplements`) fusionnent leur quantité ; des suppléments différents créent une ligne distincte.

### `POST /api/v1/commandes`
**Headers obligatoires :** `Idempotency-Key: <uuid-v4-généré-par-clic>` (+ `Authorization` ou `X-Visitor-Token`)
**Body JSON :**
```json
{
  "modeRemise": "LIVRAISON",
  "idCreneau": "uuid-creneau",
  "idZone": "uuid-zone",
  "nomVisiteur": "Kamga Aline",
  "telVisiteur": "+237699112233",
  "canalVente": "EN_LIGNE"
}
```
* **Calcul serveur autoritaire** : `montant_produits`, `montant_remise` (promos actives), `frais_livraison` (lu depuis `ZoneLivraison` côté Livraison) et `montant_total` sont calculés **exclusivement côté serveur**. Ne jamais se fier au sous-total calculé côté navigateur pour payer.
* **TTL 15 minutes** : la réponse contient `expire_reservation_a`. Si le client ne paie pas avant cette échéance, la commande expire (`EXPIREE`) et libère stock + créneau.
* **Tâches planifiées** : le conteneur `boutique-scheduler` (`python manage.py run_scheduler`) passe toutes les 30 s. Il expire les commandes non payées et relance les appels inter-services ratés, enregistrés dans l'outbox (`CRENEAU_A_CONFIRMER`, `LIVRAISON_A_CREER`, `REMBOURSEMENT_A_RELANCER`). Les relances suivent un délai qui double à chaque essai, plafonné à 1 h. Après 10 essais, la ligne passe en `ECHEC` et une erreur est journalisée. Pour un seul passage manuel : `run_scheduler --once`.

### `PATCH /api/v1/produits/{id}` (Optimistic Locking)
Toujours renvoyer le champ `"version"` reçu lors du dernier `GET` afin de détecter les éditions concurrentes (`409 Conflict`).

### `POST /api/v1/commandes/{id}/annuler` & `PATCH .../preparation`
* **`annuler`** : `{"motifAnnulation": "Changement d'horaire"}`. Un client est bloqué (`409`) dès que la commande passe en `EN_PREPARATION`.
* **`preparation`** : `{"statut": "EN_PREPARATION" | "PRETE"}`. Le passage à `PRETE` déclenche automatiquement la mise en disponibilité de la course dans le microservice `livraison`.

---

## 3. Indications Frontend Angular
1. **Menu & Personnalisation du plat** : lire `accompagnements` et `supplements` directement dans `GET /api/v1/menus` (ou `/menus/options` pour l'admin). Pour `categorie === "PLAT_CUISINE"`, rendre le choix d'un accompagnement **obligatoire** dans le modal produit.
2. **Idempotence commande** : générer un UUID v4 par tentative de validation du checkout et le réutiliser si la requête timeout et doit être rejouée.
3. **Compteur 15 minutes** : dès `201 Created` sur `/commandes`, démarrer un compte à rebours jusqu'à `expire_reservation_a` sur l'écran de paiement.
4. **Canal Vente Directe** : réserver `canalVente: "VENTE_DIRECTE"` uniquement à l'écran caisse Fournisseur/Admin (`403` si envoyé par un client).

### Lien de suivi visiteur (R32)

* Chaque commande reçoit un jeton aléatoire `jeton_suivi` (`secrets.token_urlsafe(24)`, 192 bits). Il n'est renvoyé que dans la réponse de `POST /commandes`.
* Le visiteur non connecté présente ce jeton dans l'en-tête `X-Suivi-Token` pour lire sa commande, sa livraison et son paiement. La référence `OKK-…` (32 bits) et le téléphone ne donnent plus accès.
* Paiement et Livraison font vérifier le jeton par `POST /internal/commandes/{id}/verifier-suivi` (`{"jeton": "..."}` → `{"valide": true|false}`) ; si Boutique ne répond pas, l'accès est refusé.
* Si `FRONTEND_BASE_URL` est défini (ex. `https://okoktinent.cm`), le message `COMMANDE_CREEE` contient le lien `<FRONTEND_BASE_URL>/suivi/<id>#<jeton>`. Le jeton est dans le fragment : le navigateur ne l'envoie jamais au serveur, il n'apparaît donc pas dans les journaux. Sans cette variable, le lien n'est donné que sur la page de confirmation.

### Journal d'audit (R21)

* Toute écriture réussie (POST, PUT, PATCH, DELETE) faite par un membre du personnel (ADMIN, SUPERVISEUR, FOURNISSEUR, LIVREUR) est tracée dans `journal_audit` : auteur (identifiant du jeton), rôle, adresse IP, action, cible, données envoyées (mots de passe, codes et jetons masqués) et, pour les prix, la valeur précédente.
* Le journal est en ajout seul : l'application refuse toute modification ou suppression d'une ligne (`okok_common/audit.py`). La durée de conservation (12 mois) et la protection côté base relèvent de l'exploitation.
* Lecture : `GET /api/v1/admin/audit` (ADMIN), filtres `auteur`, `action`, `depuis`.
