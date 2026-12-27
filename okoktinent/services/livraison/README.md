# API Microservice `livraison` — Créneaux, Zones, Courses ENF-03, GPS & Chaîne du Chaud

- **Base URL via Nginx Gateway** : `/api/v1` (`http://localhost:8080/api/v1`)
- **Format d'erreur standard** : RFC 7807 (`Content-Type: application/problem+json`)
- **Rate Limiting Nginx dédié** : `20 req/min` (`burst=10`) sur `.../suivi` et `.../terminer`

---

## 1. Tableau récapitulatif des endpoints

### Créneaux & Zones
| Méthode | Chemin | Accès / Rôles | Description | Codes HTTP |
|---|---|---|---|---|
| `GET` | `/api/v1/creneaux` | Public / `ADMIN` | Lister créneaux (`?dateCible=YYYY-MM-DD`, `?inclureInactifs=true` réservé `ADMIN`) | `200`, `403`, `422` |
| `POST` | `/api/v1/creneaux` | `ADMIN` | Créer un créneau (anti-chevauchement récurrent + daté) | `201`, `403`, `409`, `422` |
| `PATCH` | `/api/v1/creneaux/{id}` | `ADMIN` | Modifier horaires/capacité/statut (bloqué si réservations actives) | `200`, `403`, `404`, `409`, `422` |
| `GET` | `/api/v1/zones` | Public / `ADMIN` | Lister zones (`?inclureInactives=true` réservé `ADMIN`) | `200`, `403` |
| `POST` | `/api/v1/zones` | `ADMIN` | Créer une zone de livraison | `201`, `403`, `409`, `422` |
| `PATCH` | `/api/v1/zones/{id}` | `ADMIN` | Modifier nom, tarif, durée, arrêts max ou état `active` | `200`, `403`, `404`, `409`, `422` |
| `GET` | `/api/v1/livreurs/me` | `LIVREUR` | Lire son profil livreur et sa disponibilité | `200`, `403`, `404` |
| `PATCH` | `/api/v1/livreurs/me` | `LIVREUR` | Basculer `disponibilite` (`409` si course active en cours) | `200`, `403`, `409`, `422` |

### Courses, GPS, Remise PIN (`UC-26`) & Incidents (`UC-27`)
| Méthode | Chemin | Accès / Rôles | Description | Codes HTTP |
|---|---|---|---|---|
| `GET` | `/api/v1/livraisons` | `ADMIN`, `SUPERVISEUR` | Lister toutes les livraisons (`?statut=&zone=&date=`) + position GPS si active | `200`, `403`, `422` |
| `GET` | `/api/v1/livraisons/{id}` | `ADMIN`, `SUPERVISEUR` | Détail complet livraison + incidents + GPS | `200`, `403`, `404` |
| `GET` | `/api/v1/livraisons/disponibles` | `LIVREUR` (`ACTIF` & disponible) | Courses `DISPONIBLE` (sans téléphone client avant acceptation) | `200`, `403` |
| `GET` | `/api/v1/livraisons/active` | `LIVREUR` | Course active courante (`{ "data": null }` si aucune) | `200`, `403` |
| `GET` | `/api/v1/livraisons/historique` | `LIVREUR` | Historique paginé des courses `LIVREE` / `ANNULEE` / `INCIDENT` | `200`, `403` |
| `GET` | `/api/v1/livraisons/tournee` | `LIVREUR` | Tournée du jour (`?date=YYYY-MM-DD&creneau=...`) | `200`, `403`, `422` |
| `GET` | `/api/v1/livraisons/suivi` | Public (`Visiteur`) | Suivi par `?idCommande=<uuid>` + en-tête `X-Suivi-Token` (jeton du lien de suivi, vérifié par Boutique) | `200`, `404` |
| `POST` | `/api/v1/livraisons/{id}/accepter` | `LIVREUR` | Accepter atomiquement (`ENF-03`, renvoie coordonnées client) | `200`, `403`, `404`, `409` |
| `POST` | `/api/v1/livraisons/{id}/position` | `LIVREUR` (assigné) | Envoyer position GPS (`ASSIGNEE` → `EN_COURS`, cache Redis 30 s) | `200`, `403`, `404`, `409`, `422` |
| `GET` | `/api/v1/livraisons/{id}/suivi` | `CLIENT` (owner), `ADMIN`/`SUPERVISEUR`, ou `Visiteur` (en-tête `X-Suivi-Token`) | Suivre statut + position GPS (masquée si non active) | `200`, `403`, `404` |
| `POST` | `/api/v1/livraisons/{id}/terminer` | `LIVREUR` (assigné) | Clôturer par PIN (max 5 essais) + `tempArriveeC >= 60` + scellé | `200`, `403`, `404`, `409`, `422`, `429` |
| `POST` | `/api/v1/livraisons/{id}/incidents` | `LIVREUR` (sa course), `ADMIN`, `SUPERVISEUR` | Signaler incident (et remboursement si `repasIsole=true`) | `201`, `403`, `404`, `422` |
| `GET` | `/api/v1/incidents` | `ADMIN`, `SUPERVISEUR` | Lister tous les incidents (`?statut=EN_ANALYSE\|...`) | `200`, `403` |
| `PATCH` | `/api/v1/incidents/{id}` | `ADMIN`, `SUPERVISEUR` | Enregistrer `decisionAdmin` + `commentaireAdmin` | `200`, `403`, `404`, `422` |
| `POST` | `/api/v1/livraisons/{id}/annuler` | `LIVREUR` (sa course), `ADMIN` | Annuler course avec `motifAnnulation`, libère créneau & rembourse | `200`, `403`, `404`, `409`, `422` |

---

## 2. Contrats détaillés clés

### `GET /api/v1/creneaux?dateCible=2026-12-22`
Retourne :
```json
{
  "data": [
    {
      "id_creneau": "uuid",
      "jour_semaine": 1,
      "date_specifique": null,
      "heure_debut": "12:00:00",
      "heure_fin": "14:00:00",
      "capacite_max": 20,
      "reservations_actuelles": 3,
      "places_restantes": 17,
      "statut_creneau": "ACTIF"
    }
  ],
  "pagination": {"next_cursor": null, "has_more": false}
}
```
> **Convention `jourSemaine`** : `0 = Lundi`, `1 = Mardi`, ..., `6 = Dimanche` (conforme `date.weekday()` Python ; ex. Mardi = `1`, Jeudi = `3` pour le pilote 12h–14h).

### Heure limite de commande (R39)

* Vérifiée avec l'heure du serveur (`Africa/Douala`) lors de la réservation (`/internal/creneaux/{id}/reserve`, `409` si dépassée) et de la vérification de disponibilité.
* Créneau récurrent : fermé pour le jour même dès `heure_debut - CRENEAU_DELAI_COMMANDE_MIN` (les autres jours, la prochaine occurrence reste ouverte). Créneau à date précise : fermé si la date est passée, ou le jour même après l'heure limite.
* `CRENEAU_DELAI_COMMANDE_MIN` vaut `0` par défaut (commande possible jusqu'au début du créneau) ; la valeur métier reste à fixer.
* `GET /api/v1/creneaux` renvoie `ouvert_a_la_commande` ; le site masque les créneaux fermés.

### `POST /api/v1/livraisons/{id}/position`
```json
{"latitude": 3.866667, "longitude": 11.516667}
```
* Bornes validées : `latitude ∈ [-90, 90]`, `longitude ∈ [-180, 180]`.
* Le **premier envoi GPS** bascule automatiquement la course de `ASSIGNEE` → `EN_COURS` et la commande Boutique vers `EN_LIVRAISON`.

### `GET /api/v1/livraisons/{id}/suivi`
* Pour un **visiteur non authentifié**, envoyer obligatoirement l'en-tête `X-Suivi-Token` (jeton du lien de suivi de la commande). La référence et le téléphone ne suffisent plus (R32).
* `carteDisponible` vaut `true` **uniquement** lorsque `statut_livraison` est `"ASSIGNEE"` ou `"EN_COURS"` et qu'une coordonnée existe. Dès `LIVREE` ou `ANNULEE`, `position: null` et `carteDisponible: false` (confidentialité client/livreur).

### `POST /api/v1/livraisons/{id}/terminer`
```json
{
  "codeRemise": "4821",
  "integriteScelle": true,
  "tempArriveeC": 64.5
}
```
* **Tous les champs sont requis** (`tempArriveeC` n'a plus de valeur par défaut).
* **Contrôle sécurité PIN** : maximum **5 essais** par livraison (`429` au-delà).
* **Contrôle OMS chaîne du chaud** : si `integriteScelle === false` ou `tempArriveeC < 60.0`, le serveur répond `422`, enregistre automatiquement un `IncidentLivraison` (`repasIsole=true`), passe la livraison en `INCIDENT` et déclenche le remboursement.

### `POST /api/v1/livraisons/{id}/incidents`
* `typeIncident` autorisé : `RETARD`, `CLIENT_ABSENT`, `COLIS_ENDOMMAGE`, `NON_CONFORMITE_CHAINE_CHAUD`, `AUTRE`.
* `description` obligatoire, `repasIsole` booléen strict (`true` / `false`).

---

## 3. Indications Frontend Angular
1. **Écran Checkout (Client/Visiteur)** : charger en parallèle `GET /api/v1/zones` et `GET /api/v1/creneaux?dateCible=...` ; désactiver tout créneau dont `places_restantes === 0`.
2. **Écran Suivi Carte (Client/Visiteur)** : effectuer un polling toutes les **30 secondes** sur `GET /api/v1/livraisons/{id}/suivi`. Afficher la carte Leaflet/Map uniquement si `carteDisponible === true` ; arrêter immédiatement le polling sur `LIVREE`, `ANNULEE` ou `INCIDENT`.
3. **App Livreur (PWA mobile)** :
   * Tant que le livreur a une course `ASSIGNEE`/`EN_COURS`, bloquer le bouton d'acceptation sur les autres courses (`409 ENF-03`).
   * Envoyer `POST .../position` toutes les **30 secondes** via `navigator.geolocation.watchPosition` / intervalle.
   * Sur l'écran de remise, imposer la saisie numérique de la température (`>= 60 °C`) et la case à cocher d'intégrité du scellé avant d'appeler `/terminer`.

### Journal d'audit (R21)

* Toute écriture réussie (POST, PUT, PATCH, DELETE) faite par un membre du personnel (ADMIN, SUPERVISEUR, FOURNISSEUR, LIVREUR) est tracée dans `journal_audit` : auteur (identifiant du jeton), rôle, adresse IP, action, cible, données envoyées (mots de passe, codes et jetons masqués) et, pour les prix, la valeur précédente.
* Le journal est en ajout seul : l'application refuse toute modification ou suppression d'une ligne (`okok_common/audit.py`). La durée de conservation (12 mois) et la protection côté base relèvent de l'exploitation.
* Lecture : `GET /api/v1/livraisons/audit` (ADMIN), filtres `auteur`, `action`, `depuis`.
