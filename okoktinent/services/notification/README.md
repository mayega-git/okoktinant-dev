# API Microservice `notification` — Boîte In-App, Templates FR/EN & File Redis/Celery

- **Base URL via Nginx Gateway** : `/api/v1` (`http://localhost:8080/api/v1`)
- **Format d'erreur standard** : RFC 7807 (`Content-Type: application/problem+json`)
- **Pagination** : `?cursor=<opaque>&limit=20` (max `100`)

---

## 1. Tableau récapitulatif des endpoints

| Méthode | Chemin | Accès / Rôles | Description | Codes HTTP |
|---|---|---|---|---|
| `GET` | `/api/v1/notifications` | `Authentifié` | Lister **ses notifications IN_APP** (`?nonLues=true`) | `200`, `401` |
| `PATCH` | `/api/v1/notifications/{id}/lire` | `Authentifié` (propriétaire) | Marquer une notification comme lue (`est_lue: true`) | `200`, `401`, `403`, `404` |
| `GET` | `/api/v1/notifications/templates/{code}` | `ADMIN` | Consulter les variantes (FR/EN, SMS/IN_APP) d'un modèle | `200`, `401`, `403`, `422` |
| `PUT` | `/api/v1/notifications/templates/{code}` | `ADMIN` | Créer/mettre à jour un template bilingue | `200`, `401`, `403`, `422` |

---

## 2. Contrats détaillés

### `GET /api/v1/notifications?nonLues=true&cursor=...&limit=20`
> Par sécurité, les notifications de canal `SMS` (OTP d'inscription, identifiants provisoires, code PIN de remise) ne sont **jamais** retournées sur cet endpoint ; seules les notifications `IN_APP` destinées à l'utilisateur connecté s'affichent.

```json
{
  "data": [
    {
      "id_notification": "uuid",
      "code_evenement": "PAIEMENT_RECU",
      "canal": "IN_APP",
      "langue_utilisee": "fr",
      "contenu_rendu": "Paiement TX-A1B2C3 de 3200 FCFA confirmé.",
      "statut_envoi": "ENVOYEE",
      "est_lue": false,
      "date_creation": "2026-12-19T06:10:00Z"
    }
  ],
  "pagination": {"next_cursor": null, "has_more": false}
}
```

### `PATCH /api/v1/notifications/{id}/lire`
* Sans corps JSON requis. Retourne la notification avec `est_lue: true`.

### `PUT /api/v1/notifications/templates/{code}`
**Body JSON (`ADMIN`) :**
```json
{
  "langue": "fr",
  "canal": "IN_APP",
  "sujet": "Paiement confirmé",
  "corpsTemplate": "Paiement {ref_tx} de {montant} FCFA confirmé.",
  "actif": true
}
```
* Validation syntaxique automatique des accolades `{variable}` (`422` si invalide).
* Passer `actif: false` désactive l'envoi des événements pour ce `(code, langue, canal)`.

---

## 2 bis. Canal e-mail (`EMAIL`)
Tant qu'aucun fournisseur SMS réel n'est branché (`SMS_PROVIDER=CONSOLE`), l'e-mail est le seul canal qui atteint vraiment l'utilisateur. Avec `EMAIL_AVANT_SMS=true` (défaut), **un message prévu en SMS part par e-mail quand le compte du destinataire a une adresse**, et par SMS sinon :

* **Auth** (code OTP, identifiants provisoires) : l'adresse du compte est connue, l'événement part directement sur le canal `EMAIL`.
* **Boutique et Livraison** (commande enregistrée, code de remise, livreur assigné, livraison terminée ou annulée) : Notification lit l'adresse du compte (`id_utilisateur_ref`) sur la route interne `GET {AUTH_INTERNAL_URL}/users/{id}`. Un visiteur sans compte, un compte sans e-mail ou un service Auth injoignable gardent le SMS.

`EMAIL_AVANT_SMS=false` (une fois un fournisseur SMS payé) remet le SMS en canal principal ; Auth envoie alors le SMS et une copie par e-mail, comme avant. La variable est lue par `auth` et par `notif-worker` ; elle n'est pas encore passée par `docker-compose.yml` (valeur par défaut `true`) : pour la régler, l'ajouter au bloc `x-django-env`.

| Variable | Valeur | Rôle |
|---|---|---|
| `EMAIL_PROVIDER` | `CONSOLE` (défaut) ou `SMTP` | `CONSOLE` : rien n'est envoyé, seul le domaine du destinataire est journalisé |
| `EMAIL_HOST` / `EMAIL_PORT` | `smtp.gmail.com` / `587` (défauts) | Serveur SMTP (STARTTLS) |
| `EMAIL_HOST_USER` | adresse Gmail d'envoi | Compte expéditeur |
| `EMAIL_HOST_PASSWORD` | **mot de passe d'application** Gmail, sans espaces | Jamais le mot de passe du compte, jamais dans le dépôt |

Ces variables se règlent dans la console Elastic Beanstalk (Configuration > Updates, monitoring and logging > Environment properties). Elles sont lues par `notif-worker`, le conteneur qui envoie réellement.

* **Échec SMTP :** la notification passe en `ECHEC_REPRISE`. Elle est relancée comme un SMS, 5 essais au plus, avec un délai qui double à chaque essai.
* **Adresse invalide :** la notification passe directement en `ECHEC_DEFINITIF`.
* **Sans modèle `EMAIL` propre :** le texte du modèle `SMS` (ou `IN_APP`) du même événement est réutilisé.
* Les e-mails ne sont jamais renvoyés par `GET /api/v1/notifications`, qui ne liste que les notifications `IN_APP`.
* Limite Gmail : environ 500 e-mails par jour, ce qui suffit pour la preuve de concept.

## 3. Catalogue des codes d'événements gérés (FR & EN)
* **Auth** : `OTP_INSCRIPTION` (`EMAIL` ou `SMS`), `OTP_CHANGEMENT_NUMERO` (`EMAIL` ou `SMS`), `COMPTE_ACTIVE` (`IN_APP`), `IDENTIFIANTS_STAFF` (`EMAIL` ou `SMS`), `STATUT_COMPTE` (`IN_APP`).
* Tout événement `SMS` ci-dessous part par `EMAIL` si le compte a une adresse (voir 2 bis).
* **Boutique** : `COMMANDE_CREEE` (`SMS`), `COMMANDE_CONFIRMEE` (`SMS` avec `{pin}`), `ALERTE_STOCK_BAS` (`IN_APP`).
* **Paiement** : `PAIEMENT_RECU` (`IN_APP`), `PAIEMENT_ECHOUE` (`IN_APP`), `REMBOURSEMENT_EFFECTUE` (`IN_APP`), `REMBOURSEMENT_MANUEL` (`IN_APP`).
* **Livraison** : `COURSE_ASSIGNEE` (`SMS`), `LIVRAISON_TERMINEE` (`SMS`), `INCIDENT_LIVRAISON` (`IN_APP`), `LIVRAISON_ANNULEE` (`SMS`).

---

## 4. Indications Frontend Angular
1. **Cloche de notifications (Navbar)** : pour tout utilisateur authentifié (`CLIENT`, `FOURNISSEUR`, `LIVREUR`, `ADMIN`), poller `GET /api/v1/notifications?nonLues=true&limit=20` toutes les **30 à 60 secondes** pour mettre à jour le compteur non lu.
2. **Mise à jour optimiste** : au clic sur une alerte, décrémenter le badge immédiatement dans le store Angular puis appeler `PATCH /api/v1/notifications/{id}/lire`.
3. **Console Admin Templates** : afficher un éditeur avec aperçu de variables (`{nom}`, `{reference}`, `{montant}`, `{pin}`) et onglets `fr` / `en`.
