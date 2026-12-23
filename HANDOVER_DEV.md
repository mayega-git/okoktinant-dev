# Passation développeurs OkokTinent (backend, tests, intégration, frontend)

Ce document permet à un développeur qui découvre le projet de continuer le travail sans le propriétaire. Il ne contient aucun secret. Les identifiants sont transmis séparément (voir section 2).

Public visé : la partie 4 s'adresse au développeur **frontend**, les parties 5 à 8 au développeur **backend / tests / intégration**. Les parties 1, 2, 3, 9 et 10 concernent tout le monde.

Dernière mise à jour de l'état décrit : 20/12/2026.

---

## 1. Les adresses du projet

| Élément | Valeur |
|---|---|
| Application déployée (IP fixe, Elastic IP) | `https://13.61.200.36` |
| Swagger unifié (5 microservices) | `https://13.61.200.36/docs` |
| Santé de la passerelle | `https://13.61.200.36/healthz` |
| Application web (frontend Angular servi par la passerelle) | `https://13.61.200.36/` |
| Frontend hébergé sur Vercel (transitoire, appelle l'API à travers une fonction proxy) | `https://okoktinent.vercel.app` |
| Préfixe de l'API | `/api/v1` |
| Nom DNS Elastic Beanstalk (équivalent) | `okoktinent-prod.eba-95vbhifd.eu-north-1.elasticbeanstalk.com` |
| Jenkins | `http://16.192.16.233:8080` |
| Webhook GitHub vers Jenkins | `http://16.192.16.233:8080/github-webhook/` |
| Dépôt GitHub (public) | `https://github.com/mayega-git/okoktinant-dev` |
| Région AWS / environnement Elastic Beanstalk | `eu-north-1` / `okoktinent-prod` |

Points d'attention sur ces adresses :

* Le certificat HTTPS est **auto-signé** (pas de nom de domaine pour l'instant). Le navigateur affiche « Non sécurisé » : c'est attendu. Il faut accepter l'exception une fois (ouvrir `https://13.61.200.36/docs` et continuer). Sans cela, les appels `fetch` / `HttpClient` d'Angular échouent avec une erreur réseau.
* Seuls les ports **80** (redirigé vers 443) et **443** sont à utiliser. Ne jamais appeler les ports internes des services ni les chemins `/internal/*` (bloqués en 403 par Nginx).
* L'ancienne adresse Jenkins `13.61.142.165` qui figure dans d'anciennes notes est **périmée** : utiliser `16.192.16.233`.
* Jenkins est en HTTP simple : ne saisir son mot de passe que depuis un réseau de confiance.

---

## 2. Identifiants : ce qui est transmis hors dépôt

Rien de secret n'est dans Git. Le propriétaire du projet transmet par un canal privé :

| Pour qui | Quoi |
|---|---|
| Frontend | Une clé d'application `X-App-Key` (voir 4.2). Elle ne s'affiche qu'une seule fois à la création, puis elle est stockée hachée. |
| Backend | Compte Jenkins `dev-backend` et son mot de passe. |
| Backend (optionnel) | Un compte administrateur applicatif (téléphone + mot de passe) pour tester les routes ADMIN en production. |

Règles :

* Ne jamais copier une clé, un mot de passe ou un jeton dans un fichier versionné, un ticket, un message de commit ou une PR.
* Le hook `.githooks/pre-commit` bloque les motifs de secrets connus. Ne pas le contourner (`--no-verify` interdit).
* Si un secret est exposé par erreur : prévenir le propriétaire immédiatement. Une clé d'application se révoque ou se fait tourner depuis Swagger (`/api/v1/admin/app-keys`).

L'accès AWS (console, CLI) n'est **pas** donné aux développeurs. Pour consulter des journaux de production, demander au propriétaire.

---

## 3. Architecture en deux minutes

* 5 microservices Django 5 / DRF : `auth`, `boutique`, `paiement`, `livraison`, `notification` (+ un worker Celery pour les notifications).
* Une passerelle **Nginx** (HTTPS, CORS, limitation de débit, contrôle de la clé `X-App-Key`) devant tous les services.
* **PostgreSQL 16** (un schéma et un rôle par service) et **Redis 7** (broker et cache).
* Authentification : JWT RS256 émis par `auth`, vérifié par chaque service avec la clé publique.
* Déploiement : AWS Elastic Beanstalk (Docker, instance unique). Le bundle contient `docker-compose.yml`, les templates Nginx, le code de chaque service et les hooks `.platform/` qui génèrent les secrets de l'environnement au déploiement.
* Routes sans clé d'application : `/docs`, `/docs/schemas/*`, `/healthz`, l'administration des clés (`/api/v1/admin/app-keys*`) et les webhooks de paiement.

Documentation détaillée : `docs/DEPLOIEMENT.md` (déploiement AWS et Jenkins refaisable de zéro), `dossier_architecture_infra.pdf` (architecture, 86 endpoints documentés), `okoktinent/README.md`, `okoktinent/services/<service>/README.md`, `okoktinent/FRONTEND_GUIDE.md`, `DEPLOY_ELASTIC_BEANSTALK.md`, `CONTRIBUTING_GIT.md`.

---

## 4. Partie FRONTEND

### 4.1 Ce qu'il faut savoir

* L'application web est servie par la passerelle à la racine (`https://13.61.200.36/`), sur la même origine que l'API : la base d'API de production est donc le chemin relatif `/api/v1`, sans CORS. Le certificat est auto-signé : l'accepter une fois dans le navigateur.
* Une seule URL de base pour l'API : `https://13.61.200.36/api/v1` (ou `https://localhost:8443/api/v1` si le backend tourne en local, voir `okoktinent/FRONTEND_GUIDE.md`).
* **Chaque requête** vers `/api/v1/*` doit porter l'en-tête `X-App-Key: <clé>`, y compris le login et l'inscription. Sans clé : réponse `401`.
* Les routes protégées demandent en plus `Authorization: Bearer <accessToken>`.
* Les erreurs suivent le format RFC 7807 (`application/problem+json` : `type`, `title`, `status`, `detail`).
* Pagination par curseur : `?limit=20`, puis `?cursor=<next_cursor>&limit=20` (voir `okoktinent/FRONTEND_GUIDE.md`).
* CORS : ouvert à toutes les origines pour le moment. Il sera restreint à l'origine du frontend une fois le domaine connu.
* Limites de débit par IP : 10 requêtes par minute sur les routes d'authentification, 120 par minute sur le reste. Un `429` pendant les tests est normal, il faut espacer les appels.

### 4.2 Utiliser Swagger pour tester

1. Ouvrir `https://13.61.200.36/docs`, accepter le certificat, choisir un service dans la liste en haut à droite.
2. Bouton **Authorize** : renseigner `AppKeyAuth` avec la clé d'application.
3. Pour une route protégée : appeler `POST /api/v1/auth/login`, copier l'`accessToken`, le coller dans `BearerAuth`.
4. Les champs de chaque requête sont décrits dans le schéma (bouton « Try it out »).
5. Un administrateur crée les clés applicatives avec `POST /api/v1/admin/app-keys` (la clé en clair n'est affichée qu'une fois).

### 4.3 Comportements propres à l'environnement actuel

* **Codes OTP** : `SMS_PROVIDER=CONSOLE`. Aucun SMS n'est envoyé. Les codes sont écrits dans les journaux du service. Pour un test d'inscription, demander le code au développeur backend ou au propriétaire.
* **Paiements** : `PAYMENT_MODE=SANDBOX`. Aucun argent réel ne circule, les opérateurs Mobile Money sont simulés.
* Les données de production sont des données de test. Elles peuvent être réinitialisées sans préavis.
* Le frontend ne déclenche pas lui-même de déploiement : il pousse sa branche, ouvre une PR vers `develop`, puis le propriétaire fusionne `develop` dans `master`. Un changement limité à `frontend/` ne redéploie que le frontend (voir `docs/DEPLOIEMENT.md`, section 10.6). Une correction backend se demande au développeur backend.

### 4.4 À ne pas faire (frontend)

* Ne jamais mettre la clé `X-App-Key` en dur dans le dépôt Git. Le build de production utilise le marqueur `APP_KEY=__OKOK_APP_KEY__`, remplacé sur le serveur par la vraie clé au déploiement. L'injecter via la configuration d'environnement Angular propre à chaque environnement, hors dépôt.
* Ne pas appeler `/internal/*` ni les ports internes.
* Ne pas désactiver la vérification TLS globalement dans le code de l'application. Exception connue : la fonction proxy `frontend/api/_proxy.js` (Vercel) accepte le certificat auto-signé du serveur (`rejectUnauthorized: false`) ; à retirer dès qu'un certificat de confiance existe. L'exception de certificat se fait dans le navigateur, uniquement en développement.
* Ne pas analyser les messages d'erreur comme du texte libre : se baser sur `status` et `detail`.

---

## 5. Partie BACKEND : démarrer en local

### 5.1 Récupérer le projet et activer les garde-fous

```bash
git clone https://github.com/mayega-git/okoktinant-dev.git
cd okoktinant-dev
git config commit.template .gitmessage
git config core.hooksPath .githooks
git checkout develop
```

### 5.2 Lancer les tests des 5 services (sans Docker, base SQLite)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r okoktinent/services/auth/requirements.txt \
            -r okoktinent/services/boutique/requirements.txt \
            -r okoktinent/services/paiement/requirements.txt \
            -r okoktinent/services/livraison/requirements.txt \
            -r okoktinent/services/notification/requirements.txt
cd okoktinent
make test-all          # 5 services, 23 tests au total
make openapi-check     # contrat OpenAPI : résumé, corps de requête, clé d'application, pas de code interne
```

Pour un seul service :

```bash
cd okoktinent/services/boutique
PYTHONPATH=../../shared:. USE_SQLITE_FOR_TESTS=1 DJANGO_ENV=test python3 manage.py test --noinput
```

### 5.3 Lancer l'ensemble avec Docker (comme en production)

```bash
cd okoktinent
cp .env.example .env     # puis remplacer toutes les valeurs CHANGE_ME (le fichier .env n'est jamais versionné)
make up                  # génère les clés RSA et démarre Nginx, les 5 services, Postgres, Redis
make migrate && make views
```

Pour reconstruire **un seul** service pendant le développement : `docker compose up -d --build auth` (remplacer `auth` par le service voulu).

### 5.4 Tests : état et travail restant

État vérifié : les 5 suites passent (auth 11, boutique 4, paiement 3, livraison 2, notification 3). Elles ont aussi révélé trois vrais défauts, corrigés : un import manquant dans `boutique` (erreur 500 à l'ajout au panier) et deux doublons non protégés par une transaction (avis dans `boutique`, zone dans `livraison`).

Priorités de tests à écrire (peu ou pas couvert) :

1. Le parcours complet commande : panier, commande, paiement sandbox, livraison, notification.
2. Les webhooks de paiement (signature HMAC valide et invalide, rejeu, idempotence).
3. Les rôles : chaque route testée avec un rôle autorisé et un rôle refusé (403).
4. Les appels de service à service (`/internal/*`) et le jeton interne.
5. Les tâches Celery du worker de notification.
6. Les migrations : application de toutes les migrations sur une base vide pour chaque service.

Test de bout en bout sur l'environnement déployé : `okoktinent/infra/scripts/smoke_admin_flow.sh` (login admin avec la clé bootstrap, création d'une clé, un appel par service, refus sans clé). Il se lance sur l'instance ; pour le lancer depuis un poste, adapter l'URL de base et fournir les identifiants reçus du propriétaire.

---

## 6. Partie BACKEND : Git, branches par microservice, alignement avec master

Modèle : GitFlow léger. `master` = production, `develop` = intégration, **une branche de travail par module**. Les règles complètes sont dans `CONTRIBUTING_GIT.md`.

### 6.1 Branches en place

`feature/auth-lot2-security`, `feature/boutique-openapi-fixes`, `feature/paiement-openapi-fixes`, `feature/livraison-openapi-fixes`, `feature/notif-openapi-fixes`, `feature/infra-lot2-eb-deploy` (shared, infra, Nginx, hooks de déploiement, Jenkinsfile, documents). Les branches de squads `feature/auth`, `feature/boutique`, etc. existent aussi et ne sont pas supprimées.

### 6.2 Corriger un seul microservice

Une correction de `paiement` ne doit toucher que `okoktinent/services/paiement/**`.

```bash
git fetch origin
git checkout -b fix/paiement-<sujet> origin/develop        # toujours partir de develop à jour
# ... modifications dans okoktinent/services/paiement uniquement ...
cd okoktinent/services/paiement
PYTHONPATH=../../shared:. USE_SQLITE_FOR_TESTS=1 DJANGO_ENV=test python3 manage.py test --noinput
cd ../.. && make openapi-check
git add okoktinent/services/paiement
git commit -m "fix(paiement): <résumé impératif, 72 caractères maximum>"
git push -u origin fix/paiement-<sujet>
```

Puis ouvrir une Pull Request **vers `develop`** (modèle `.github/pull_request_template.md`). Une modification de `okoktinent/shared/` ou `okoktinent/infra/` demande en plus la revue du mainteneur (règle 6.2 de `CONTRIBUTING_GIT.md`), car elle touche tous les services.

Après fusion dans `develop` puis `master`, le pipeline ne déploie que `paiement` (plan `paiement`). Un correctif qui touche aussi `shared/` déclenche à la place un déploiement complet.

### 6.3 Aligner une branche avec master / develop

```bash
git fetch origin
git rebase origin/develop          # branche locale non partagée : rebase
# ou, si la branche est déjà partagée :
git merge origin/develop           # merge, jamais de réécriture d'historique publié
```

* `master` n'avance que par une PR `develop` vers `master` (release). Depuis le 21/12/2026 la protection de `master` est activée : PR obligatoire, CI verte, fusion directe refusée (voir `CONTRIBUTING_GIT.md`, section 7). Ne jamais fusionner une branche feature directement dans `master`.
* Si `develop` a avancé après votre branche : refaire le rebase ou le merge, relancer `make test-all`, puis pousser.
* Conflit de numéro de migration Django sur un même service après un merge : `python manage.py makemigrations --merge` (voir `CONTRIBUTING_GIT.md`, règle 6.3).
* Après la fusion d'une release, recaler la copie locale : `git checkout master && git pull --ff-only origin master`.

### 6.4 Release vers la production

1. Toutes les PR du lot sont fusionnées dans `develop`, les tests passent.
2. PR `develop` vers `master`, puis tag SemVer (`git tag -a v0.x.0 -m "..." && git push origin v0.x.0`).
3. Le push sur `master` déclenche Jenkins (section 7).

---

## 7. Partie BACKEND : Jenkins et déploiement

### 7.1 Ce que fait le pipeline

Le job Jenkins `okoktinent` est un pipeline « depuis le dépôt » : branche `master`, fichier `okoktinent/Jenkinsfile`. À chaque push sur `master`, l'étape **Decide** compare le commit au dernier build réussi (`infra/scripts/classify_changes.sh`) et choisit un plan :

| Ce qui a changé | Plan | Effet sur la production |
|---|---|---|
| Uniquement `okoktinent/services/<nom>/` (un ou plusieurs services) | liste de services | **Seuls ces conteneurs** sont reconstruits et recréés (`infra/scripts/deploy_service.sh`). Les autres services, Postgres, Redis et Nginx ne redémarrent pas. |
| `shared/`, `infra/` (hors `infra/scripts/`), `docker-compose.yml`, `.platform/`, `.ebextensions/` | `full` | Déploiement Elastic Beanstalk complet : tous les conteneurs redémarrent. |
| Documentation, `Jenkinsfile`, `Makefile`, `infra/scripts/` | `none` | Rien n'est déployé. |

Déploiement ciblé : Jenkins envoie une commande SSM à l'instance, qui télécharge l'archive du commit sur GitHub (dépôt public), remplace **seulement** `services/<nom>/`, fait `docker compose build <nom>` puis `up -d --no-deps --force-recreate <nom>`, attend l'état `healthy` et lance les migrations de ce service. Il n'y a pas de retour arrière automatique : en cas d'échec, l'ancien conteneur a été remplacé, il faut corriger et repousser (voir 9).

Validé en réel le 20/12/2026 (build 5, push sur `master` ne touchant que `services/notification/`) : plan `notification`, seuls `notification-1` et `notif-worker-1` ont été recréés ; les autres conteneurs et la version Elastic Beanstalk n'ont pas bougé.

Paramètre **`SERVICE`** (Build with Parameters) : `auto` (par défaut) = détection ; `full` = tout le projet ; un nom de service = redéployer ce seul service, même sans changement.

### 7.2 Si le déclenchement automatique ne part pas

Le webhook GitHub peut être en échec (adresse changée, port fermé, délai dépassé). Lancer à la main :

1. Ouvrir `http://16.192.16.233:8080` et se connecter avec le compte `dev-backend`.
2. Cliquer sur le job `okoktinent`.
3. **Build with Parameters**, puis choisir `SERVICE` : `auto` pour rejouer la détection, un nom de service pour ne redéployer que lui, `full` pour tout le projet. Après la toute première exécution d'un nouveau `Jenkinsfile`, le paramètre n'existe pas encore : lancer d'abord un **Build Now** simple, il apparaît ensuite.
4. Suivre l'exécution dans **Console Output**.

Droits du compte `dev-backend` : voir le job `okoktinent`, le lancer, l'annuler, consulter son workspace. Il ne peut pas modifier la configuration du job, les identifiants, l'administration de Jenkins, et il ne voit pas les autres jobs.

### 7.3 Limites à connaître

* **Le déploiement est toujours complet** : le bundle contient les 5 services. Il n'existe pas de déploiement « un seul service » côté Elastic Beanstalk. Docker réutilise ses couches en cache, donc une correction localisée se reconstruit vite, mais l'environnement est redéployé en entier (interruption de quelques dizaines de secondes à environ deux minutes, déploiement « All at Once »).
* En pratique, une correction sur un seul microservice suit le chemin normal (6.2 puis release), mais se **teste** seule et localement (5.2), ce qui évite tout rebuild global pendant le développement.
* Jenkins ne lance pas encore les tests. Rien n'empêche aujourd'hui de déployer une version dont les tests échouent : lancer `make test-all` et `make openapi-check` **avant** chaque fusion vers `master`. Ajouter une étape de tests au `Jenkinsfile` est la première amélioration recommandée.
* Un build Jenkins « vert » signifie que la commande de déploiement a été acceptée, pas que l'application est saine. Vérifier ensuite `https://13.61.200.36/healthz` et `/docs`. Si l'environnement passe en rouge, demander au propriétaire de lire les journaux Elastic Beanstalk.
* Un déploiement en échec laisse l'environnement en état dégradé : corriger puis redéployer. Ne pas lancer plusieurs déploiements à la suite : attendre l'état « Ready ».

---

## 8. Actions à ne SURTOUT PAS faire

Chaque point correspond à un incident réel rencontré sur ce projet.

Git et secrets :

* Ne pas pousser directement sur `master` ni sur `develop`. Passer par une branche et une PR.
* Ne pas committer de `.env`, de clés `.pem` / `.key`, de `okoktinent/infra/keys/`, de fichiers `.zip`, ni de document contenant des identifiants.
* Ne pas utiliser `--no-verify`, `git push --force` sur une branche partagée, ni `git commit --amend` / `git rebase` sur un historique déjà poussé.
* Ne pas supprimer les branches `feature/*` existantes.

Configuration (chacun de ces points a déjà cassé le service) :

* Ne pas mettre `DJANGO_ALLOWED_HOSTS=*` : les services refusent de démarrer. Nginx envoie volontairement `Host: nginx` aux services (`proxy_set_header Host nginx;`), ne pas le remplacer par `$host`.
* Ne pas retirer l'appel `reload_drf_settings(SPECTACULAR_SETTINGS)` en fin de chaque `config/settings.py` : sans lui, DRF ignore la configuration et tout le Swagger retourne une erreur 500.
* Ne pas retirer le post-traitement `require_app_key_everywhere` (dans `okoktinent/shared/okok_common/openapi.py`) : sans lui, Swagger n'envoie pas `X-App-Key` et plus aucun appel ne passe.
* Ne pas monter `redis` à 6 ou plus, ni `kombu` à 5.6 ou plus, dans `services/notification/requirements.txt` : Celery 5.4 impose `redis<6`, d'où le plafond `kombu<5.6`.
* Ne pas modifier les règles Nginx de `/docs` sans les retester : `/docs/` a déjà renvoyé 500 à cause d'un `alias`.
* Ne pas écrire un `*` devant une valeur unique dans un décorateur OpenAPI (`*` n'est valide que devant une liste) : le conteneur plante au démarrage.

Déploiement et AWS :

* Ne pas modifier l'environnement Elastic Beanstalk par `update-environment --option-settings` ou depuis la console : cela a déjà corrompu le répertoire applicatif (`/var/app/current`). Un changement de configuration passe par le code (`.platform/`, `.ebextensions/`) puis par un déploiement.
* Ne pas supprimer ni recréer l'environnement ou le volume PostgreSQL (`pgdata`) : la base et les mots de passe des rôles y sont conservés. Le hook `postdeploy` réaligne les mots de passe des rôles `svc_*` à chaque déploiement, ne pas le retirer.
* Ne pas ouvrir d'autres ports dans les groupes de sécurité, ni élargir le port 8080 de Jenkins.
* Ne pas désactiver `APP_KEY_REQUIRED_ON_LOGIN` : la clé d'application doit rester obligatoire.
* Ne pas rejouer en production une migration non réversible en redéployant une ancienne version.

Jenkins :

* Ne pas modifier le `Jenkinsfile` pour déployer depuis une autre branche que `master` sans en parler au propriétaire.
* Ne pas lancer `SERVICE=full` « pour voir » : c'est un déploiement réel en production qui redémarre tous les conteneurs. Pour un seul service, choisir son nom.
* Ne jamais modifier à la main `/var/app/current` sur l'instance : le déploiement ciblé et le déploiement complet l'écrasent.
* Ne pas partager le compte `dev-backend`.

---

## 9. Dépannage rapide

| Symptôme | Cause connue | Remède |
|---|---|---|
| Navigateur : « Non sécurisé » | Certificat auto-signé | Accepter l'exception (normal sans nom de domaine) |
| `401` sur tous les appels | `X-App-Key` absente ou révoquée | Renseigner `AppKeyAuth` / demander une nouvelle clé |
| `429` | Limitation de débit Nginx | Espacer les requêtes (10 par minute sur l'authentification) |
| Swagger : écriture sans champ de saisie | Route sans schéma | Ajouter `@safe_extend_schema` avec `request=` ; `make openapi-check` le détecte |
| `/docs/schemas/<service>.json` en 500 | Erreur de décorateur ou de réglage DRF | Lancer `make openapi-check` en local : l'erreur y apparaît |
| Environnement EB rouge après déploiement | Un conteneur ne démarre pas (souvent une erreur d'import) | Reproduire en local (`make up` ou génération de schéma) ; demander les journaux au propriétaire |
| `password authentication failed for user "svc_..."` | Mot de passe de rôle désaligné avec `.env` | Déjà géré par le hook `postdeploy` : ne pas le supprimer |
| Build Jenkins en échec à l'étape « Deploy microservices » | Conteneur non `healthy` après remplacement (le journal du build affiche les 30 dernières lignes) | Corriger le code, repousser sur `master` ; en urgence, relancer le build avec `SERVICE=<nom>` sur un commit précédent sain (`git revert` puis push) |
| `chdir /var/app/staging: no such file` | Deux déploiements enchaînés trop vite | Attendre l'état « Ready » puis redéployer une fois |

---

## 10. Reste à faire (état au 21/12/2026)

* Étape de tests (et idéalement de smoke) dans le `Jenkinsfile`.
* Écrire les tests listés en 5.4 (couverture faible : 23 tests pour 5 services).
* Nom de domaine et vrai certificat TLS, puis restriction de CORS à l'origine du frontend.
* Fournisseur SMS réel (aujourd'hui `CONSOLE`) et opérateurs de paiement réels (aujourd'hui `SANDBOX`).
* Fermer au public le port 22 de l'instance applicative (aujourd'hui ouvert à tous).
* Remplacer la clé d'amorçage `BOOTSTRAP_APP_KEY` du serveur, tronquée à 38 caractères et inutilisable (401) ; utiliser en attendant la clé du frontend ou créer des clés avec `POST /api/v1/admin/app-keys`.
* Sauvegardes PostgreSQL : aucune n'est en place.
* Vérifier Node 22 et le premier déroulement réel des étapes frontend du pipeline Jenkins.
* Tester un envoi de mail OTP de bout en bout depuis le frontend (le compte doit être inscrit avec le champ `email`).
* Revoir les droits du compte Jenkins frontend existant (il peut modifier le job et gérer des identifiants).
* Les vues de `boutique`, `livraison` et `paiement` lisent encore `request.data` à la main : les serializers d'entrée servent aujourd'hui à la documentation Swagger, pas à la validation. Les contrôles de contrat vérifient la présence d'un corps de requête et d'un résumé, pas la justesse des exemples.

---

## 11. Fichiers à transmettre au développeur

Dans le dépôt (il suffit de cloner) : ce fichier `HANDOVER_DEV.md`, `CONTRIBUTING_GIT.md`, `DEPLOY_ELASTIC_BEANSTALK.md`, `okoktinent/README.md`, `okoktinent/FRONTEND_GUIDE.md`, les `README.md` des services, `okoktinent/Jenkinsfile`, `okoktinent/Makefile`, `okoktinent/infra/scripts/`.

Hors dépôt, par canal privé, selon le rôle : la clé d'application frontend, les identifiants du compte Jenkins `dev-backend`, et si besoin un compte administrateur applicatif. Ne jamais envoyer le fichier `IDENTIFIANTS_LOCAL.txt` du propriétaire.
