# API Microservice `auth` — Authentification, OTP, JWT RS256 & Profils

- **Base URL via Nginx Gateway** : `/api/v1` (HTTPS local `https://localhost:8443/api/v1`, HTTP redirigé `301` hors `/healthz`)
- **Clé d'application (`X-App-Key`)** : exigée par Nginx sur `/api/v1/auth/*` (si `APP_KEY_REQUIRED_ON_LOGIN=true`) et `/api/v1/users*` ; routes `/api/v1/admin/app-keys*` exemptées pour gestion par JWT `ADMIN`.
- **Format d'erreur standard** : RFC 7807 (`Content-Type: application/problem+json`)
- **Pagination des listes** : Curseur opaque (`?cursor=<opaque>&limit=20`, max `100`)
- **Rate Limiting Nginx** : `10 req/min` (`burst=10`) sur `/api/v1/auth/*` ; `30 req/s` (`burst=30`) sur `/api/v1/users/*`

---

## 1. Tableau récapitulatif des endpoints

| Méthode | Chemin | Accès / Rôles | Description | Codes HTTP |
|---|---|---|---|---|
| `POST` | `/api/v1/auth/register` | Public (`Visiteur`) | Créer un compte client (`NON_ACTIVE`) + envoi OTP (e-mail ou SMS) ; même réponse si le numéro ou l'e-mail est pris | `201`, `422` |
| `POST` | `/api/v1/auth/resend-otp` | Public (`Visiteur`) | Renvoyer un OTP (délai min 60 s, réponse toujours identique) | `200`, `422` |
| `POST` | `/api/v1/auth/verify-otp` | Public (`Visiteur` / `Authentifié`) | Valider OTP inscription ou changement numéro (max 3 essais) | `200`, `403`, `409`, `422`, `429` |
| `POST` | `/api/v1/auth/login` | Public | Connexion téléphone + mot de passe → JWT RS256 | `200`, `401`, `403`, `422`, `429` |
| `POST` | `/api/v1/auth/login/totp` | Public (jeton de 1re étape) | Admin : code du second facteur → JWT | `200`, `401`, `429` |
| `POST` | `/api/v1/auth/change-password` | `Authentifié` | Changer mot de passe (active un staff provisoire) | `200`, `400`, `401`, `422`, `429` |
| `POST` | `/api/v1/auth/password-reset/request` | Public | Mot de passe oublié : code par e-mail (réponse toujours identique) | `200`, `422` |
| `POST` | `/api/v1/auth/password-reset/confirm` | Public | Mot de passe oublié : code + nouveau mot de passe | `200`, `422`, `429` |
| `POST` | `/api/v1/auth/refresh` | Public (via `refreshToken`) | Rotation refresh token + nouvel `accessToken` | `200`, `401`, `403` |
| `POST` | `/api/v1/auth/logout` | `Authentifié` | Révocation JWT access + refresh (Redis + BDD) | `200`, `401` |
| `GET` | `/api/v1/users` | `ADMIN` | Lister et rechercher tous les comptes (`?role=CLIENT&q=...&statut=...`) | `200`, `401`, `403` |
| `GET` | `/api/v1/users/{id}` | `ADMIN` | Fiche détaillée d'un compte (client ou staff, sans mot de passe) | `200`, `401`, `403`, `404` |
| `GET` | `/api/v1/users/me` | `Authentifié` (`ACTIF`) | Consulter son profil courant | `200`, `401`, `403`, `404` |
| `PATCH` | `/api/v1/users/me` | `Authentifié` (`ACTIF`) | Modifier profil (`adresse`, `nom`, `languePreferee` ; OTP si `telephone`) | `200`, `202`, `409`, `422`, `429` |
| `DELETE` | `/api/v1/users/me` | `CLIENT` (`ACTIF`) | Auto-suppression RGPD (vérifie commandes actives via Boutique) | `200`, `401`, `403`, `409`, `429` |
| `GET` | `/api/v1/users/me/export` | `Authentifié` (`ACTIF`) | Export JSON de ses données (profil, consentement, 500 dernières actions du journal) | `200`, `401`, `403` |
| `GET` | `/api/v1/users/staff` | `ADMIN` | Lister livreurs / fournisseurs (`?role=LIVREUR\|FOURNISSEUR`) | `200`, `401`, `403` |
| `POST` | `/api/v1/users/staff` | `ADMIN` | Créer un compte `LIVREUR` ou `FOURNISSEUR` (mot de passe 72 h par SMS) | `201`, `403`, `409`, `422` |
| `PATCH` | `/api/v1/users/staff/{id}` | `ADMIN` | Mettre à jour un compte staff | `200`, `403`, `404`, `409`, `422` |
| `POST` | `/api/v1/users/{id}/statut` | `ADMIN` | Suspendre (`SUSPENDRE`) ou réactiver (`REACTIVER`) | `200`, `403`, `404`, `409`, `422` |
| `GET` | `/api/v1/admin/app-keys` | `ADMIN` | Lister les clés d'application (préfixe, statut, jamais le secret) | `200`, `401`, `403` |
| `POST` | `/api/v1/admin/app-keys` | `ADMIN` | Générer une clé `X-App-Key` (affichée en clair une seule fois) | `201`, `401`, `403`, `409`, `422` |
| `POST` | `/api/v1/admin/app-keys/{id}/rotate` | `ADMIN` | Rotation immédiate d'une clé active (invalide l'ancienne dans Redis) | `200`, `401`, `403`, `404`, `409` |
| `DELETE` | `/api/v1/admin/app-keys/{id}` | `ADMIN` | Révoquer immédiatement une clé d'application (purge cache Redis) | `204`, `401`, `403`, `404` |

---

## 2. Contrats détaillés (Requête / Réponse)

### `POST /api/v1/auth/register`
**Body JSON :**
```json
{
  "nom": "Mbarga",
  "prenom": "Jean",
  "telephone": "+237690000111",
  "email": "jean@example.cm",
  "adresse": "Ngoa-Ekelle, Yaoundé",
  "motDePasse": "SecretOkok123!",
  "confirmationMotDePasse": "SecretOkok123!",
  "acceptePolitique": true,
  "languePreferee": "fr"
}
```
> Champs optionnels : `prenom`, `email`, `adresse`, `confirmationMotDePasse` (si présent doit être égal à `motDePasse`), `languePreferee` (`fr` ou `en`, défaut `fr`).
> `acceptePolitique` est **obligatoire et doit valoir `true`** (case non pré-cochée côté site). La date et la version du texte accepté (`POLITIQUE_CONFIDENTIALITE_VERSION`) sont enregistrées sur le compte (`date_consentement`, `version_politique`, renvoyées par `GET /users/me`).

**Réponse `201 Created` (`ProfileOut`) :**
```json
{
  "id_utilisateur": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "role": "CLIENT",
  "nom": "Mbarga",
  "prenom": "Jean",
  "telephone": "+237690000111",
  "email": "jean@example.cm",
  "adresse": "Ngoa-Ekelle, Yaoundé",
  "statut_compte": "NON_ACTIVE",
  "langue_preferee": "fr",
  "doit_changer_mdp": false,
  "date_inscription": "2026-12-19T06:00:00Z"
}
```

### `POST /api/v1/auth/resend-otp` & `POST /api/v1/auth/verify-otp`
* **`resend-otp` body** : `{"telephone": "+237690000111"}` → `200 {"ok": true, "message": "Nouveau code OTP envoyé."}` (`429` avec en-tête `Retry-After: 60` si < 60 s).
* **`verify-otp` body** : `{"telephone": "+237690000111", "codeOtp": "123456"}` → `200 ProfileOut` (`statut_compte: "ACTIF"`). Après **3 erreurs**, retourne `429` et exige un nouveau code via `resend-otp`.

### `POST /api/v1/auth/login`
**Body JSON :** `{"telephone": "+237690000111", "motDePasse": "SecretOkok123!"}`
**Réponse `200 OK` :**
```json
{
  "accessToken": "<JWT_RS256_15_MIN>",
  "refreshToken": "<JWT_RS256_7_JOURS>",
  "expiresIn": 900,
  "role": "CLIENT",
  "doitChangerMdp": false
}
```
> **UX Frontend critique** : si `doitChangerMdp === true` (première connexion d'un `LIVREUR` ou `FOURNISSEUR`), rediriger immédiatement vers l'écran de changement de mot de passe (`POST /api/v1/auth/change-password`). Après **5 échecs** sur un numéro, ou **20 échecs** depuis une même adresse IP, blocage temporaire (`429`, en-tête `Retry-After`) : 15 min, puis 30 min, 1 h... (la durée double à chaque nouveau blocage, plafond 24 h). Un numéro inconnu est traité comme un mot de passe faux : même message `401 Identifiants invalides.`, même blocage.

> **Pas de fuite sur l'existence d'un compte (R31)** : `POST /auth/register` répond toujours `201` avec le même corps (`telephone`, `statut_compte`, `message`), même si le numéro ou l'e-mail a déjà un compte (rien n'est alors créé, le titulaire reçoit le message `INSCRIPTION_COMPTE_EXISTANT`). `POST /auth/resend-otp` répond toujours `200` ; `POST /auth/verify-otp` répond `422 Code incorrect ou expiré.` que le numéro existe ou non (`429` après 10 codes faux). Mots de passe refusés (`422`) : moins de 8 caractères, courants, uniquement numériques, ou reprenant nom, numéro ou e-mail. Jusqu'à 128 caractères acceptés. Changement de mot de passe : `429` après 5 mots de passe actuels faux.

### Second facteur des administrateurs (TOTP, R29) : `POST /api/v1/auth/login/totp`
Un `ADMIN` ne reçoit **aucun jeton** avec son seul mot de passe. `POST /auth/login` lui répond `200 {"totpRequis": true, "totpAConfigurer": bool, "jetonTotp": "...", "role": "ADMIN"}` ; à la première connexion, s'y ajoutent `secretTotp` (clé à saisir dans Google Authenticator, Aegis, FreeOTP...) et `otpauthUri`.
Ensuite `POST /auth/login/totp` `{"jetonTotp": "...", "code": "123456"}` → les jetons habituels. Le premier code valide active le second facteur ; ensuite le secret n'est plus jamais renvoyé. `jetonTotp` vaut 5 minutes ; un code ne sert qu'une fois ; `429` après 5 codes faux.
* Secret stocké chiffré (clé dérivée de `DJANGO_SECRET_KEY_AUTH`). Si cette clé change, réinitialiser le second facteur des admins.
* Téléphone perdu : un autre admin appelle `POST /api/v1/users/{id}/totp/reset` (bouton « Réinitialiser le second facteur » dans Utilisateurs) ; s'il n'y a qu'un admin, sur le serveur : `docker compose exec -T auth python manage.py reset_totp +2376XXXXXXXX`.
* Swagger : se connecter avec `/auth/login`, puis `/auth/login/totp`, puis coller `accessToken` dans Authorize.
* Script `infra/scripts/smoke_admin_flow.sh` : fournir `TOTP_CODE` (ou `ADMIN_TOTP_SECRET`).

### `POST /api/v1/auth/change-password`
**Headers** : `Authorization: Bearer <accessToken>`
**Body JSON :**
```json
{
  "ancienMotDePasse": "PassTemp123",
  "nouveauMotDePasse": "MonNouveauPass!2026",
  "confirmationMotDePasse": "MonNouveauPass!2026"
}
```
**Réponse `200 OK` :** `ProfileOut` avec `doit_changer_mdp: false` et `statut_compte: "ACTIF"`.

### `POST /api/v1/auth/password-reset/request` & `POST /api/v1/auth/password-reset/confirm` (mot de passe oublié)
1. `request` body `{"identifiant": "+2376..." | "vous@exemple.com"}` → toujours `200 {"ok": true, "message": ...}`, que le compte existe ou non. Si le compte (actif, ou personnel provisoire) existe, un code à 6 chiffres part **par e-mail** (par SMS si le compte n'a pas d'adresse) : aléatoire, à usage unique, valable **15 minutes**, stocké haché. Au plus un code par minute.
2. `confirm` body `{"identifiant": "...", "code": "123456", "nouveauMotDePasse": "..."}` → `200`. Toutes les sessions sont fermées, le blocage de connexion du numéro est levé et le titulaire reçoit `MOT_DE_PASSE_MODIFIE`. Erreurs : `422` code incorrect ou expiré (même message que le compte existe ou non) ou mot de passe trop simple (le code n'est alors pas consommé) ; `429` après 10 codes faux.

Un code de réinitialisation n'est pas accepté par `verify-otp`, et inversement.

### `POST /api/v1/auth/refresh`
**Body JSON :** `{"refreshToken": "<refresh_actuel>"}`
**Réponse `200 OK` :**
```json
{
  "accessToken": "<nouveau_access_token>",
  "refreshToken": "<nouveau_refresh_token_rotate>",
  "expiresIn": 900,
  "role": "CLIENT",
  "doitChangerMdp": false
}
```
> **Rotation obligatoire** : l'ancien `refreshToken` est immédiatement révoqué ; le frontend DOIT remplacer les deux jetons stockés à chaque appel `/refresh`. Si l'inactivité dépasse **30 minutes**, le serveur répond `401` → rediriger vers la page de connexion.

### `POST /api/v1/auth/logout`
**Headers** : `Authorization: Bearer <accessToken>`
**Body JSON :** `{"refreshToken": "<refreshToken>"}` → `200 {"ok": true}` (révoque l'`accessToken` dans Redis et le `refreshToken` en BDD).

### `GET / PATCH / DELETE /api/v1/users/me`
* **`GET`** → `200 ProfileOut`
* **`PATCH`** body partiel (`nom`, `prenom`, `adresse`, `languePreferee`, `telephone`) :
  * Sans changement de téléphone → `200 ProfileOut`.
  * Avec nouveau `telephone` → `202 {"statut": "EN_ATTENTE_OTP", "message": "Code OTP envoyé au nouveau numéro."}` ; le frontend doit afficher la saisie OTP puis appeler `POST /api/v1/auth/verify-otp` avec le **nouveau numéro**.
* **`DELETE`** (`CLIENT` uniquement) body `{"motDePasse": "...", "motif": "..."}` → `200 {"ok": true}` (`409` si commande active dans Boutique, `429` 15 min après 3 mauvais mots de passe).

### Administration Staff : `/api/v1/users/staff` & `/api/v1/users/{id}/statut`
* **`GET /api/v1/users/staff?role=LIVREUR&cursor=...&limit=20`** → `{"data": [ProfileOut...], "pagination": {"next_cursor": ..., "has_more": ...}}`
* **`POST /api/v1/users/staff`** body :
```json
{
  "role": "LIVREUR",
  "nom": "Tchoupo",
  "prenom": "Paul",
  "telephone": "+237691111222",
  "email": "paul@okoktinent.cm",
  "adresse": "Melen, Yaoundé",
  "infosMetier": {
    "idZone": "<uuid_zone>",
    "vehicule": "Mototaxi",
    "plaque": "CE-902-AB"
  }
}
```
  > Pour `FOURNISSEUR`, `infosMetier` accepte `nomEtablissement`, `adresse`, `nomResponsable`. Le microservice `auth` provisionne automatiquement le profil métier dans `boutique` ou `livraison`.
* **`PATCH /api/v1/users/staff/{id}`** : mise à jour `nom`, `prenom`, `telephone`, `email`, `adresse`.
* **`POST /api/v1/users/{id}/statut`** body `{"action": "SUSPENDRE" | "REACTIVER"}` → révoque instantanément toutes les sessions actives de l'utilisateur en cas de suspension.

### Seed Administrateur & Gestion des Clés d'Application (`/api/v1/admin/app-keys*`)
* **Commandes de démarrage idempotentes** :
  * `python manage.py seed_admin` : crée le compte `ADMIN` initial (`SEED_ADMIN_TELEPHONE`, `SEED_ADMIN_PASSWORD`, `doit_changer_mdp=true`) si aucun `ADMIN` n'existe.
  * `python manage.py seed_bootstrap_app_key` : crée l'entrée `ApplicationClient(nom="bootstrap")` à partir de `BOOTSTRAP_APP_KEY` (hash HMAC-SHA256 + `APP_KEY_PEPPER`) si absente.
* **Flux d'initialisation** :
  1. Se connecter via `POST /api/v1/auth/login` en passant `X-App-Key: <BOOTSTRAP_APP_KEY>` (`APP_KEY_REQUIRED_ON_LOGIN=true`).
  2. Appeler `POST /api/v1/admin/app-keys` (`Authorization: Bearer <admin_jwt>`) avec `{"nom": "front-angular", "description": "Application Angular publique"}` → retourne `201` avec `cle: "ok_app_..."` (affichée une seule fois).
  3. Transmettre cette clé à l'équipe Frontend puis révoquer `bootstrap` via `DELETE /api/v1/admin/app-keys/{id_bootstrap}`.
* **`POST /api/v1/admin/app-keys/{id}/rotate`** : remplace la clé en clair et invalide l'ancien hash dans Redis immédiatement.

---

## 3. Indications spécifiques pour l'équipe Frontend Angular
1. **Ne jamais décoder/valider les mots de passe côté backend seulement** : implémenter `minLength(8)` + regex téléphone `^\+?[0-9]{8,15}$` dans les `FormControl` Angular pour éviter des allers-retours `422`.
2. **Stockage tokens** : conserver `accessToken` en mémoire (ou session) et gérer le refresh atomiquement via un `BehaviorSubject` / verrou dans l'`HttpInterceptor` pour ne pas déclencher deux appels parallèles à `/auth/refresh` (le 2e échouerait en `401` à cause de la rotation).
3. **Gestion `401` vs `403`** : `401` = session expirée/invalide (tenter `refresh` puis logout) ; `403` = rôle insuffisant ou compte `NON_ACTIVE`/`SUSPENDU` (afficher un écran explicatif, ne pas réessayer en boucle).
