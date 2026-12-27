# Guide d'Intégration Frontend Angular — Projet OkokTinent

Ce document rassemble toutes les règles techniques, conventions HTTP et schémas TypeScript nécessaires pour que l'équipe Frontend Angular travaille en totale autonomie contre les 5 microservices backend via la passerelle Nginx.

---

## 1. Démarrer le backend en local

Depuis `/home/mayega/Documents/ecommerce/okoktinent` :

```bash
cp .env.example .env
make up        # Génère les clés RSA 2048 et démarre Nginx + 5 services + Postgres + Redis
make migrate   # Exécute les migrations des 5 schémas isolés
make views     # Crée les 4 vues PostgreSQL lecture seule pour le module IA
```

* **URL d'accès unique côté Frontend** : `https://localhost:8443/api/v1` (HTTPS Nginx local auto-signé, redirection depuis `http://localhost:8080`) ou `https://<VOTRE_DOMAINE_OU_EB>/api/v1` en production/AWS.
* **Swagger UI unifié** : `/docs` (boutons **Authorize** pour `AppKeyAuth` + `BearerAuth`).
* **En-tête applicatif obligatoire (`X-App-Key`)** : pour communiquer avec l'API depuis n'importe quelle IP ou domaine Frontend, toute requête `/api/v1/*` (hors `/api/v1/admin/app-keys*` et webhooks) doit inclure l'en-tête HTTP **`X-App-Key: <cle_application>`** générée par un administrateur.
* **Ne jamais appeler directement** les ports internes ni les chemins `/internal/*` (bloqués `403` par Nginx).
* **Documentation détaillée par service** :
  * [services/auth/README.md](services/auth/README.md) — Inscription, OTP, JWT RS256, Profils, Staff
  * [services/boutique/README.md](services/boutique/README.md) — Menus, Produits, Promotions, Panier, Commandes, Avis
  * [services/paiement/README.md](services/paiement/README.md) — Mobile Money (MoMo/OM/Sandbox), Espèces, Remboursements
  * [services/livraison/README.md](services/livraison/README.md) — Créneaux, Zones, Courses ENF-03, Suivi GPS 30 s, PIN & Chaîne du chaud
  * [services/notification/README.md](services/notification/README.md) — Notifications `IN_APP`, Marquage lu, Templates FR/EN

---

## 2. Configuration Angular (`proxy.conf.json`) & CORS HTTPS

### En développement (`ng serve`)
Pour éviter les problèmes de certificat auto-signé en local, pointer le proxy Angular vers Nginx `:8443` avec `"secure": false` :

```json
{
  "/api/v1": {
    "target": "https://localhost:8443",
    "secure": false,
    "changeOrigin": true
  }
}
```
Lancer ensuite : `ng serve --proxy-config proxy.conf.json`.

### En production / intégration multi-IP (HTTPS + CORS)
* Nginx gère centralement CORS (`CORS_ALLOW_ORIGIN`) et accepte les requêtes preflight `OPTIONS` (`204`) depuis toute IP ou origine autorisée pour les en-têtes `Authorization`, `Content-Type`, `X-App-Key`, `Idempotency-Key`, `X-Correlation-ID` et `X-Visitor-Token`.
* Configurer `environment.prod.ts` avec l'URL HTTPS publique (`https://api.okoktinent.cm/api/v1` ou URL Elastic Beanstalk HTTPS) et injecter l'`appKey` générée par l'administrateur.
* *Note sécurité SPA vs BFF* : dans une SPA Angular pure navigateur, `X-App-Key` est visible dans le trafic réseau/JS (filtrage applicatif & révocation rapide) et ne remplace pas le JWT RS256 utilisateur ; en mode Angular SSR / BFF, conserver `X-App-Key` exclusivement côté serveur Node.

---

## 3. Intercepteurs HTTP obligatoires (`HttpInterceptorFn`)

### A. `authInterceptor` (Bearer JWT RS256 + Rotation Atomique Refresh)
1. Injecter `Authorization: Bearer <accessToken>` sur toutes les requêtes si un token est présent.
2. Si le serveur renvoie **`401 Unauthorized`** (et que la requête n'est pas `/auth/login` ou `/auth/refresh`) :
   * Utiliser un verrou (`BehaviorSubject<string | null>` / flag `isRefreshing`) pour n'envoyer **qu'un seul** `POST /api/v1/auth/refresh`.
   * **Important** : l'API effectue une **rotation** du `refreshToken` à chaque appel réussi. Il faut impérativement sauvegarder le **nouvel `accessToken` ET le nouveau `refreshToken`** renvoyés.
   * Si `/auth/refresh` échoue (`401` après 30 min d'inactivité ou `403`), vider la session locale et rediriger vers `/login`.
3. Si `/auth/login` retourne **`doitChangerMdp: true`** (nouveau `LIVREUR` ou `FOURNISSEUR`), forcer la redirection vers l'écran `/changer-mot-de-passe` (`POST /api/v1/auth/change-password`).

### B. `visitorTokenInterceptor` (Panier Visiteur sans compte)
1. Lire `okok_visitor_token` depuis `localStorage` et l'envoyer dans `X-Visitor-Token: <uuid>` sur `/api/v1/panier/*` et `/api/v1/commandes` lorsque l'utilisateur n'est pas connecté.
2. Lors de tout retour `GET/POST /api/v1/panier/lignes`, stocker `response.jeton_visiteur` dans `localStorage`.

### C. `Idempotency-Key` sur Commandes & Paiements
* Avant d'appeler `POST /api/v1/commandes` ou `POST /api/v1/paiements`, générer un `crypto.randomUUID()` côté client et le placer dans l'en-tête HTTP **`Idempotency-Key`**.
* Conserver cette même clé tant que l'utilisateur clique sur « Réessayer » pour la même opération afin d'éviter toute double commande ou double débit (`409`).

### D. `appKeyInterceptor` (En-tête obligatoire `X-App-Key`)
1. Injecter **`X-App-Key: environment.appKey`** sur toutes les requêtes vers `/api/v1/*` (sauf appels admin `/api/v1/admin/app-keys*` si l'administrateur opère sans clé bootstrap).
2. Si Nginx répond **`401 Unauthorized`** avec `detail` mentionnant `X-App-Key`, vérifier que la clé d'application n'a pas été révoquée ou tournée par l'administrateur (`POST /api/v1/admin/app-keys/{id}/rotate`).

### Obtention de la première clé applicative (Admin)
1. Récupérer le mot de passe du compte `ADMIN` seedé au démarrage (`SEED_ADMIN_TELEPHONE=+237600000000`) et la clé initiale `BOOTSTRAP_APP_KEY` dans les logs de premier déploiement Elastic Beanstalk.
2. Se connecter sur `POST /api/v1/auth/login` avec `X-App-Key: <BOOTSTRAP_APP_KEY>` pour obtenir le `Bearer` JWT `ADMIN`.
3. Appeler `POST /api/v1/admin/app-keys` avec `{"nom": "front-angular"}` et copier la clé retournée **une seule fois** dans `environment.ts` / `environment.prod.ts`.
4. Révoquer la clé `bootstrap` via `DELETE /api/v1/admin/app-keys/{id_bootstrap}`.

### Comptes de test et données de démonstration
Pour tester sans passer par l'inscription et l'OTP, le propriétaire du serveur crée **un compte actif par rôle** et un jeu de données de démonstration. Il lance, sur l'instance :
```bash
docker compose exec -T livraison python manage.py seed_demo          # 1. 2 zones de Yaoundé + créneaux mardi et jeudi 12h-14h
docker compose exec -T auth python manage.py seed_test_accounts      # 2. 3 comptes (CLIENT, FOURNISSEUR, LIVREUR), mots de passe affichés une seule fois
docker compose exec -T boutique python manage.py seed_demo           # 3. 5 menus et produits de démonstration (prix fictifs)
```
L'ordre compte : sans zone existante, la création du livreur ajoute une « Zone Défaut Yaoundé » ; le catalogue a besoin du compte fournisseur.
En local, `make seed-demo` lance les trois. Les commandes sont idempotentes : les relancer ne duplique rien.

| Rôle | Téléphone de connexion |
|---|---|
| `CLIENT` | `+237699000001` |
| `FOURNISSEUR` | `+237699000002` (propriétaire du catalogue de démo) |
| `LIVREUR` | `+237699000003` |

* Les mots de passe sont transmis **par canal privé**. Ils ne figurent jamais dans le dépôt.
* `seed_test_accounts --reset-passwords` en génère de nouveaux.
* Pour des comptes jetables supplémentaires : `seed_random_test_accounts --count N [--role CLIENT] [--purge]` (téléphones `+2376991XXXXXX`, supprimables sans toucher aux 3 comptes fixes). Détails dans `docs/DEPLOIEMENT.md`, section 11.9.
* Ces comptes n'ont pas d'e-mail : pour tester l'OTP par e-mail, créer le compte par l'inscription en renseignant `email`.
* `--email CLIENT=adresse@exemple.com` associe une adresse e-mail à un compte. Utile pour recevoir l'OTP par e-mail une fois le canal `EMAIL` activé.

---

## 4. Gestion standardisée des erreurs RFC 7807

Toutes les erreurs (4xx/5xx et 429 Nginx) respectent le format **`application/problem+json`** :

```ts
export interface ProblemDetails {
  type: string;
  title: string;
  status: number;
  detail: string;
  instance: string;
  correlation_id?: string;
  errors?: Array<{ field: string; code: string; message: string }>;
}
```

| Code HTTP | Signification métier | Comportement UI Angular recommandé |
|---|---|---|
| `401` | Token absent, expiré, révoqué ou identifiants invalides | Tenter `/auth/refresh` une fois, sinon rediriger `/login` |
| `403` | Rôle insuffisant ou compte `NON_ACTIVE`/`SUSPENDU` | Afficher message d'accès refusé (ou rediriger OTP si `NON_ACTIVE`) |
| `404` | Ressource introuvable | Afficher état vide / page 404 |
| `409` | Doublon, stock insuffisant, créneau plein, `version` produit périmée | Recharger les données fraîches et afficher `detail` |
| `422` | Erreur de validation champ par champ ou règle métier (`< 60°C`, PIN invalide) | Mapper `errors[].field` sur les `FormControl.setErrors(...)` et afficher `detail` |
| `429` | Limite de débit ou verrouillage (OTP 60s, login progressif 15 min puis 30 min, 1 h..., PIN 5 essais) | Lire le header HTTP `Retry-After` et afficher un compte à rebours |

---

## 4 bis. Photos (produits et profils)
| Action | Route | Qui | Réponse |
|---|---|---|---|
| Envoyer une photo de produit ou de menu | `POST /api/v1/medias` (multipart, champ `file`) | `FOURNISSEUR`, `ADMIN` | `201 {"imageUrl": "/media/produits/<nom>.jpg"}` |
| Changer sa photo de profil | `POST /api/v1/users/me/photo` (multipart, champ `file`) | tout compte connecté | `200` profil à jour, avec `photo_url` |
| Supprimer sa photo de profil | `DELETE /api/v1/users/me/photo` | tout compte connecté | `200` profil avec `photo_url: ""` |

* **Formats :** JPEG, PNG ou WebP, 4 Mo au plus. Le type est vérifié sur le contenu du fichier : un fichier renommé en `.jpg` est refusé (`422`).
* **Photo de produit :** après l'envoi, mettre l'URL reçue dans `imageUrl` du produit (`PATCH /api/v1/produits/{id}`) ou du menu.
* **Affichage :** les images sont servies **sans clé d'application**, directement par Nginx, avec un cache de 7 jours. On affiche `https://<hôte>` + l'URL, par exemple `<img [src]="apiBase + produit.image_url">`.
* **Envoi depuis Angular :** utiliser `FormData` (`fd.append('file', fichier)`) **sans** fixer `Content-Type`. Le navigateur ajoute lui-même la frontière du multipart.

## 5. Pagination par curseur opaque

Toutes les listes (`GET /menus`, `/produits`, `/promotions`, `/commandes`, `/creneaux`, `/zones`, `/livraisons/disponibles`, `/notifications`, `/users/staff`) renvoient :

```ts
export interface CursorPage<T> {
  data: T[];
  pagination: {
    next_cursor: string | null;
    has_more: boolean;
  };
}
```
Appeler `?limit=20`, puis pour charger la page suivante : `?cursor=${encodeURIComponent(next_cursor)}&limit=20`.

---

## 6. Interfaces TypeScript essentielles

```ts
export type UserRole = 'CLIENT' | 'FOURNISSEUR' | 'LIVREUR' | 'ADMIN' | 'SUPERVISEUR';

export interface AuthTokens {
  accessToken: string;
  refreshToken: string;
  expiresIn: number;
  role: UserRole;
  doitChangerMdp: boolean;
}

export interface UserProfile {
  id_utilisateur: string;
  role: UserRole;
  nom: string;
  prenom: string;
  telephone: string;
  email: string | null;
  adresse: string;
  statut_compte: 'NON_ACTIVE' | 'ACTIF' | 'SUSPENDU' | 'SUPPRIME';
  langue_preferee: 'fr' | 'en';
  doit_changer_mdp: boolean;
  date_inscription: string;
}

export interface Produit {
  id_produit: string;
  menu: string;
  menu_nom: string;
  categorie: string;
  fournisseur: string;
  id_fournisseur: string;
  nom: string;
  prix_fcfa: string;
  poids_net_g: number;
  unite_vente: string;
  composition: string;
  allergenes: string;
  image_url: string;
  stock_disponible: number;
  stock_reserve: number;
  stock_seuil_critique: number;
  statut_publication: 'BROUILLON' | 'PUBLIE' | 'INDISPONIBLE' | 'RETIRE';
  version: number;
}

export interface Commande {
  id_commande: string;
  reference: string;
  id_creneau_ref: string;
  id_zone_ref: string | null;
  nom_destinataire: string;
  tel_destinataire: string;
  adresse_livraison: string;
  repere_livraison: string;
  nb_articles: number;
  mode_remise: 'LIVRAISON' | 'RETRAIT';
  canal_vente: 'EN_LIGNE' | 'VENTE_DIRECTE';
  montant_produits: string;
  frais_livraison: string;
  montant_remise: string;
  montant_total: string;
  statut_commande:
    | 'EN_ATTENTE_PAIEMENT'
    | 'CONFIRMEE'
    | 'EN_PREPARATION'
    | 'PRETE'
    | 'EN_LIVRAISON'
    | 'LIVREE'
    | 'ANNULEE'
    | 'EXPIREE'
    | 'ECHEC_LIVRAISON';
  expire_reservation_a: string;
  date_commande: string;
}

export interface SuiviLivraison {
  id_livraison: string;
  id_commande_ref: string;
  reference_commande: string;
  statut_livraison: 'DISPONIBLE' | 'ASSIGNEE' | 'EN_COURS' | 'LIVREE' | 'INCIDENT' | 'ANNULEE';
  frais_livraison: string;
  heure_prise_en_charge: string | null;
  heure_remise: string | null;
  position: { lat: string; lon: string } | null;
  carteDisponible: boolean;
}
```

---

## 7. Matrice des écrans Angular recommandés par rôle

1. **Espace Public / Client (`/catalogue`, `/produit/:id`, `/panier`, `/checkout`, `/commandes`, `/suivi`, `/profil`)** :
   * Catalogue menus + produits (`GET /menus`, `/produits`, `/produits/{id}`, `/produits/{id}/avis`, `/promotions`).
   * Panier visiteur (`X-Visitor-Token`) ou client (`Authorization`) avec `PATCH /panier/lignes/{id}`.
   * Checkout : sélection zone (`GET /zones`), créneau (`GET /creneaux?dateCible=...`), adresse & destinataire (`POST /commandes` + `Idempotency-Key`), puis paiement (`POST /paiements`) avec compte à rebours **15 minutes** et polling `GET /paiements/{id}` (visiteur : en-tête `X-Suivi-Token`, voir plus bas).
   * Suivi temps réel : `GET /commandes/{id}/livraison` toutes les **30 s**.
   * Visiteur non connecté (R32) : conserver `jeton_suivi` de la réponse `POST /commandes` (localStorage, par commande) et l'envoyer dans l'en-tête `X-Suivi-Token` sur `GET /commandes/{id}`, `/commandes/{id}/livraison`, `/paiements/{id}` et `GET /commandes/suivi`. Le lien à partager est `/suivi/<id>#<jeton>` (fragment, jamais envoyé au serveur).
   * Dépôt d'avis (`POST /produits/{id}/avis`) uniquement sur commandes `LIVREE`.
2. **Espace Fournisseur (`/fournisseur`, `/fournisseur/produits`, `/fournisseur/commandes`, `/fournisseur/avis`)** :
   * Tableau de bord (`GET /fournisseur/tableau-de-bord`).
   * Changement de mot de passe obligatoire au premier login (`doitChangerMdp`).
   * CRUD produits (`GET /produits?mine=true`, `GET/PATCH/DELETE /produits/{id}` avec `version` et `imageUrl`).
   * Préparation commandes (`GET /commandes` filtré automatiquement + `PATCH /commandes/{id}/preparation`) et lecture avis (`GET /avis`).
   * Alertes stock bas dans `GET /notifications?nonLues=true`.
3. **Espace Livreur (`/livreur/courses`, `/livreur/course-active`, `/livreur/historique`)** :
   * Toggle disponibilité (`GET/PATCH /livreurs/me`), courses disponibles (`GET /livraisons/disponibles`), reprise course en cours (`GET /livraisons/active`), historique (`GET /livraisons/historique`) et tournée (`GET /livraisons/tournee`).
   * Envoi GPS toutes les **30 s** (`POST /position`).
   * Encaissement espèces via `GET /commandes/{id}/paiement` → `POST /paiements/{id}/encaisser-especes`, puis remise (`POST /livraisons/{id}/terminer` avec `codeRemise`, `tempArriveeC >= 60`, `integriteScelle`) ou incident (`POST /incidents`).
4. **Back-office Admin (`/admin`, `/admin/users`, `/admin/menus`, `/admin/promos`, `/admin/creneaux-zones`, `/admin/livraisons`)** :
   * Tableau de bord (`GET /admin/tableau-de-bord`), gestion clients & staff (`GET /users`, `GET /users/{id}`, `/users/staff`, `/users/{id}/statut`), menus/options (`GET ?inclureInactifs=true`, `PATCH/DELETE /menus/{id}`), promotions, créneaux/zones (`PATCH /zones/{id}`, `?inclureInactifs=true`, `?inclureInactives=true`), suivi livraisons & incidents (`GET /livraisons`, `GET /incidents`, `PATCH /incidents/{id}`), modération avis (`GET /avis`), paiements & remboursements (`GET /paiements`, `POST /paiements/{id}/rembourser`) et templates.
   * Compléments d'administration (tous réservés au rôle `ADMIN`) :

     | Écran | Routes |
     |---|---|
     | Fournisseurs | `GET /fournisseurs?statut=`, `PATCH /fournisseurs/{id}` (`SUSPENDU` dépublie ses produits) |
     | Livreurs | `GET /livreurs?idZone=&disponible=&statut=`, `PATCH /livreurs/{id}` (zone, véhicule, plaque, `ACTIF`/`INACTIF`) |
     | Accompagnements et suppléments | `PATCH/DELETE /menus/options/accompagnements/{id}`, `PATCH/DELETE /menus/options/supplements/{id}` (409 si déjà commandé) |
     | Promotions | `PATCH /promotions/{id}` (nom, valeur, dates) |
     | Remboursements | `GET /paiements/remboursements?statut=A_TRAITER_MANUELLEMENT`, `POST /paiements/remboursements/{id}/traiter` (`decision` : `EFFECTUE` ou `REFUSE`) |
     | Notifications | `GET /notifications/templates`, `PUT /notifications/templates/{code}`, `GET /notifications/envois?statut=ECHEC_DEFINITIF` (texte masqué) |
     | Sécurité | `GET /admin/journal?typeAction=LOGIN_FAILED&depuis=2026-12-01`, `GET/POST/DELETE /admin/app-keys` |
