# API Microservice `paiement` — Initiation Mobile Money / Espèces, Webhooks & Remboursements

- **Base URL via Nginx Gateway** : `/api/v1` (`http://localhost:8080/api/v1`)
- **Format d'erreur standard** : RFC 7807 (`Content-Type: application/problem+json`)
- **Devise unique** : `FCFA` (`XAF`)

---

## 1. Tableau récapitulatif des endpoints

| Méthode | Chemin | Accès / Rôles | Description | Codes HTTP |
|---|---|---|---|---|
| `GET` | `/api/v1/paiements` | `ADMIN` | Lister tous les paiements (`?statut=&operateur=&cursor=&limit=20`) | `200`, `403` |
| `POST` | `/api/v1/paiements` | Public (`Visiteur` / `CLIENT`) | Initier paiement (`Idempotency-Key` UUID requis) | `201` (Espèces), `202` (MoMo/OM/Sandbox), `403`, `404`, `409`, `422`, `503` |
| `GET` | `/api/v1/paiements/{id}` | `CLIENT` (owner), `ADMIN`, ou `Visiteur` (en-tête `X-Suivi-Token`, jeton du lien de suivi de la commande, vérifié par Boutique) | Consulter le statut exact d'une transaction | `200`, `403`, `404` |
| `POST` | `/api/v1/paiements/{id}/encaisser-especes` | `LIVREUR`, `ADMIN` | Confirmer l'encaissement espèces à la remise (la commande est déjà confirmée depuis le choix des espèces) | `200`, `403`, `404`, `409` |
| `POST` | `/api/v1/paiements/{id}/rembourser` | `ADMIN` | Déclencher un remboursement total ou partiel | `200` (effectué), `202` (manuel), `403`, `404`, `409`, `422` |
| `POST` | `/api/v1/webhooks/momo` | Passrelle MTN MoMo (HMAC) | Callback asynchrone MTN Mobile Money | `200`, `401`, `404`, `409`, `422` |
| `POST` | `/api/v1/webhooks/om` | Passerelle Orange Money (HMAC) | Callback asynchrone Orange Money | `200`, `401`, `404`, `409`, `422` |
| `GET` | `/api/v1/paiements/mode` | Public | Mode de paiement (`SANDBOX` = démonstration, aucun argent débité ; le site affiche alors un bandeau) | `200` |

> La route `/internal/paiements/refund` est bloquée côté Nginx (`403`) et appelée uniquement en interne par Boutique/Livraison lors d'annulations ou incidents chaîne du chaud.

---

## 2. Contrats détaillés

### `POST /api/v1/paiements`
**Headers obligatoires :** `Idempotency-Key: <uuid-v4>`
**Body JSON :**
```json
{
  "idCommande": "uuid-commande-recue-de-boutique",
  "montantFcfa": 3200,
  "operateur": "MTN_MOMO",
  "telPayeur": "+237670000111"
}
```
> Valeurs autorisées pour `operateur` : `"MTN_MOMO"`, `"ORANGE_MONEY"`, `"SANDBOX"`, `"ESPECES"`.
> Le serveur vérifie automatiquement auprès de `boutique` que la commande est bien `EN_ATTENTE_PAIEMENT`, non expirée (< 15 min) et que `montantFcfa === commande.montant_total`.

**Réponse :**
* `202 Accepted` pour `MTN_MOMO` / `ORANGE_MONEY` / `SANDBOX` (`statut_paiement: "EN_ATTENTE"`, `reference_operateur` fournie).
* `201 Created` pour `ESPECES` (`mode_paiement: "ESPECES_LIVRAISON"`, `statut_paiement: "EN_ATTENTE"` jusqu'à encaissement par le livreur). La commande passe aussitôt `CONFIRMEE` : le client reçoit son code de remise, le fournisseur peut préparer et la commande n'expire plus. Si la commande est annulée avant l'encaissement, le paiement passe `ECHOUE` et ne peut plus être encaissé. `503` si Boutique est injoignable (rien n'est enregistré, réessayer).

```json
{
  "id_paiement": "uuid",
  "id_commande_ref": "uuid",
  "reference_transaction": "TX-A1B2C3D4E5",
  "montant_fcfa": "3200",
  "devise": "FCFA",
  "mode_paiement": "MOBILE_MONEY",
  "operateur": "MTN_MOMO",
  "statut_paiement": "EN_ATTENTE",
  "reference_operateur": "SBX-9F1A2B3C",
  "motif_echec": "",
  "date_paiement": "2026-12-19T06:05:00Z"
}
```

### `POST /api/v1/paiements/{id}/encaisser-especes`
* **Rôles** : `LIVREUR` ou `ADMIN` (pas de corps JSON requis).
* **Effet** : passe `statut_paiement` à `"PAYE"`, enregistre l'écriture comptable et notifie le client. Le PIN de remise a déjà été envoyé au choix des espèces.

### `POST /api/v1/paiements/{id}/rembourser`
**Body JSON :**
```json
{
  "motif": "Incident chaîne du chaud",
  "montantFcfa": 3200
}
```
* `montantFcfa` est optionnel (par défaut : montant total payé ; `0` ou `> montant_fcfa` → `422`).
* Retourne `200` si effectué immédiatement (Sandbox) ou `202` avec `statut_remboursement: "A_TRAITER_MANUELLEMENT"` en mode opérateur réel.

### Webhooks Opérateurs (`/api/v1/webhooks/momo` et `/webhooks/om`) — Référence Sandbox/Tests
* **En-têtes requis** : `X-Webhook-Timestamp` (epoch UNIX ±300 s) et `X-Signature-HMAC` (`HMAC-SHA256(secret, "{timestamp}." + raw_body)` en hexadécimal).
* **Anti-rejeu** : `idEvenementOperateur` unique ; un second envoi renvoie `409 Conflict`.
* **Montant et devise** : un webhook `statut: SUCCES` doit porter `montantFcfa`, égal au montant initié (`422` s'il manque, `409` s'il diffère). Une `devise` fournie doit valoir `XAF` (`409` sinon).
* **Initiation** : le montant, le statut et le propriétaire de la commande sont toujours vérifiés auprès de Boutique ; si Boutique ne répond pas, aucun paiement n'est créé (`503`, le client réessaie).

### Encaissement des espèces (`POST /api/v1/paiements/{id}/encaisser-especes`)
* Un `LIVREUR` n'encaisse que les commandes dont la livraison lui est assignée (vérifié auprès de Livraison) : `403` pour un autre livreur ou sans livraison, `409` si la livraison est annulée, `503` si Livraison ne répond pas. L'`ADMIN` n'est pas soumis à cette vérification.

---

## 3. Indications Frontend Angular
1. **Ne jamais appeler `/webhooks/*` depuis Angular** : ces endpoints sont exclusivement serveur-à-serveur.
2. **Polling de confirmation Mobile Money** : après un `202` sur `POST /api/v1/paiements`, afficher une vue d'attente (« Validez le débit USSD sur votre téléphone ») et interroger `GET /api/v1/paiements/{id}` (ou `GET /api/v1/commandes/{id}` qui passera à `CONFIRMEE`) toutes les **3 à 5 secondes** jusqu'à `PAYE` ou `ECHOUE` (avec arrêt au bout de 15 min).
3. **Mode `ESPECES`** : après `201`, rediriger directement vers l'écran de suivi de commande ; ne pas attendre un passage immédiat à `PAYE` avant l'arrivée du livreur.
4. **Règle d'échec** : si `statut_paiement === "ECHOUE"`, afficher `motif_echec` et proposer un nouvel essai avec une nouvelle `Idempotency-Key` (sans recréer de panier tant que les 15 min ne sont pas écoulées).

### Journal d'audit (R21)

* Toute écriture réussie (POST, PUT, PATCH, DELETE) faite par un membre du personnel (ADMIN, SUPERVISEUR, FOURNISSEUR, LIVREUR) est tracée dans `journal_audit` : auteur (identifiant du jeton), rôle, adresse IP, action, cible, données envoyées (mots de passe, codes et jetons masqués) et, pour les prix, la valeur précédente.
* Le journal est en ajout seul : l'application refuse toute modification ou suppression d'une ligne (`okok_common/audit.py`). La durée de conservation (12 mois) et la protection côté base relèvent de l'exploitation.
* Lecture : `GET /api/v1/paiements/audit` (ADMIN), filtres `auteur`, `action`, `depuis`. Les remboursements demandés par un autre service (`/internal/paiements/refund`) sont aussi tracés, avec le rôle `SERVICE`.
