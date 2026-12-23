# Guide de collaboration Git & GitHub — Projet Okoktinent

Ce guide définit l'organisation du travail multi-développeurs sur le dépôt `https://github.com/mayega-git/okoktinant-dev.git`, selon un modèle **GitFlow léger** (`master` + `develop` + branches par squad).

> Passation complète (adresses, Jenkins, tests, actions interdites) : [`HANDOVER_DEV.md`](HANDOVER_DEV.md).

---

## 1. Architecture des branches (GitFlow léger)

Deux branches permanentes protégées + des branches de travail par squad :

* **`master`** : branche de **référence stable / production** (jalons prêts pour déploiement EC2).
  * Ne reçoit des merges **que** depuis `develop` (ou `release/*`) lors des jalons validés, ou depuis `hotfix/*` en cas d'urgence.
* **`develop`** : branche d'**intégration continue** de toute l'équipe.
  * C'est la branche cible de toutes les Pull Requests des squads (`feature/*`, `fix/*`, `docs/*`).
* **Branches initiales par squad** (pré-créées depuis `develop`) :
  * `feature/auth` — Microservice Authentification & Profils
  * `feature/boutique` — Microservice Catalogue, Promotions, Horaires & Commandes
  * `feature/paiement` — Microservice Paiement & Remboursements
  * `feature/livraison` — Microservice Livraison, Créneaux & GPS
  * `feature/notification` — Microservice Notifications Celery (Push/SMS/Email)
  * `feature/frontend` — Application Frontend Angular (à développer)
  * `feature/infra` — `okok_common`, Docker Compose, Nginx, PostgreSQL & Redis

```text
master   ──●─────────────────────────────●─── (v0.1.0-backend -> v0.2.0)
            \                           /
develop      ●───●───────●─────────●───●───── (intégration continue)
                  \     /         /
feature/auth       ●───●         /
feature/boutique    \───●───────●
feature/frontend     \───●───●──┘
```

---

## 2. Répartition par Squads & Convention de nommage

Chaque équipe travaille sur sa branche dédiée (ou des sous-branches par ticket issues de `develop`) :

| Squad / Périmètre | Dossiers propriétaires | Branche squad initiale | Sous-branches par ticket |
|---|---|---|---|
| **Auth** | `okoktinent/services/auth/` | `feature/auth` | `feature/auth-*`, `fix/auth-*` |
| **Boutique** | `okoktinent/services/boutique/` | `feature/boutique` | `feature/boutique-*`, `fix/boutique-*` |
| **Paiement** | `okoktinent/services/paiement/` | `feature/paiement` | `feature/paiement-*`, `fix/paiement-*` |
| **Livraison** | `okoktinent/services/livraison/` | `feature/livraison` | `feature/livraison-*`, `fix/livraison-*` |
| **Notification** | `okoktinent/services/notification/` | `feature/notification` | `feature/notif-*`, `fix/notif-*` |
| **Noyau & Infra** | `okoktinent/shared/`, `okoktinent/infra/` | `feature/infra` | `feature/infra-*`, `fix/shared-*` |
| **Frontend Angular** | futur répertoire `frontend/` | `feature/frontend` | `feature/frontend-*`, `fix/frontend-*` |
| **IA / Vues RO** | requêtes/vues `ia_readonly` | — | `feature/ia-*` |
| **Documentation & PlantUML** | `dossier_architecture_infra.tex`, `plantuml/`, `diagrams/` | — | `docs/*` |
| **Livraison EC2 / Hotfix** | tout périmètre | — | `release/vX.Y.Z`, `hotfix/*` |

---

## 3. Configuration initiale pour chaque développeur

Après `git clone`, chaque développeur récupère toutes les branches et active le modèle de commit + hooks locaux :

```bash
git clone https://github.com/mayega-git/okoktinant-dev.git
cd okoktinant-dev
git config commit.template .gitmessage
git config core.hooksPath .githooks
git checkout develop
```

Pour travailler sur la branche de sa squad :
```bash
git checkout feature/boutique
git pull origin feature/boutique
```

Ou pour isoler un ticket précis depuis `develop` :
```bash
git checkout develop
git pull origin develop
git checkout -b feature/boutique-filtres-horaires
```

---

## 4. Convention de commits (Conventional Commits)

Format obligatoire :
```text
<type>(<scope>): <résumé impératif court <= 72 caractères>
```

* **Types** : `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`, `perf`, `ci`, `revert`.
* **Scopes** : `auth`, `boutique`, `paiement`, `livraison`, `notification`, `shared`, `infra`, `frontend`, `ia`, `docs`, `plantuml`, `git`.

Exemples :
* `feat(auth): ajouter rotation refresh token Redis`
* `fix(livraison): valider transitions statut GPS`
* `feat(frontend): initialiser workspace Angular 19`

---

## 5. Cycle quotidien & Pull Requests

### a) Développer et pousser sa branche
* Travailler par commits atomiques sur `feature/<squad>` (ou `feature/<squad>-<ticket>`).
* Le hook `.githooks/pre-commit` bloque tout `.env`, clé `.pem`/`.key` ou motif de secret, et exécute `python3 -m py_compile` sur les `.py` modifiés.
* Pousser sur GitHub déclenche automatiquement la CI (`.github/workflows/backend-ci.yml`) :
```bash
git push -u origin feature/boutique-filtres-horaires
```

### b) Synchroniser avec `develop` avant la PR
```bash
git fetch origin
git rebase origin/develop
git push --force-with-lease origin feature/boutique-filtres-horaires
```
> **Règle d'or** : On ne rebase **jamais** `master` ni `develop` (branches partagées). On ne rebase que sa propre branche `feature/*` locale avant fusion.

### c) Ouvrir la PR vers `develop`
1. Cible de la PR : **`develop`** (`base: develop <- compare: feature/<squad>`).
2. Remplir [`.github/pull_request_template.md`](.github/pull_request_template.md) (`Closes #numero-issue`).
3. Les **Code Owners** (`.github/CODEOWNERS`) assignent automatiquement les reviewers selon le microservice modifié.
4. Attendre que `infra-and-security-guard` et `backend-service-tests` passent au vert, puis merger (**Squash and merge** pour une branche ticket, **Merge commit `--no-ff`** pour intégrer une branche squad de longue durée sans réécrire l'historique).

### d) Publier un jalon de `develop` vers `master` (EC2)
1. Créer une branche `release/vX.Y.Z` depuis `develop` (ou ouvrir une PR `develop -> master`).
2. Vérifier `make test-all` et le build Docker complet.
3. Merger dans `master`, puis créer un tag SemVer :
```bash
git checkout master
git pull origin master
git tag -a v0.2.0 -m "Jalon intégré prêt pour validation EC2"
git push origin v0.2.0
```
4. En cas de bug critique sur `master`, créer `hotfix/<nom>` depuis `master`, puis ouvrir deux PR : une vers `master` et une vers `develop`.

---

## 6. Règles d'isolation & fichiers sensibles

1. **Isolation des schémas PostgreSQL** : aucune requête SQL cross-schéma ; toute communication inter-services passe par Nginx interne ou Redis/Celery.
2. **Modifications sur `okoktinent/shared/` ou `infra/`** : revue obligatoire par le mainteneur principal avant merge dans `develop`.
3. **Migrations Django** : en cas de conflit de numérotation sur un même service après merge sur `develop`, rebaser/fusionner `develop` et exécuter `python manage.py makemigrations --merge`.
4. **Secrets** : ne jamais commiter `.env` ou `*.pem` ; utiliser `okoktinent/.env.example` et `./infra/scripts/gen_keys.sh`.

---

## 7. Protection des branches sur GitHub

Dans **GitHub → Settings → Branches** (règle de branche ou *Ruleset*), protéger **`master`** et **`develop`** :

| Réglage | Valeur |
|---|---|
| Exiger une pull request avant fusion | Oui. Approbations requises : **0** tant que le propriétaire est seul à fusionner (avec 1, nul ne pourrait approuver sa propre PR) |
| Exiger que les contrôles de statut réussissent | Oui, avec la branche à jour avant fusion |
| Contrôles obligatoires | `Garde secrets, Docker Compose et cohérence PlantUML`, `Django Tests (auth)`, `(boutique)`, `(paiement)`, `(livraison)`, `(notification)`, `Build frontend (Angular)` |
| Ne pas rendre obligatoire | `mirror` (dépend d'un secret GitLab, peut échouer sans rapport avec le code) |
| Poussées forcées et suppression de la branche | Interdites |
| S'applique aussi aux administrateurs | Oui : c'est ce qui empêche les fusions directes dans `master` |

Conséquences à connaître :

* **Plus aucune fusion ni poussée directe dans `master`.** Toute livraison passe par une PR `develop` vers `master`, avec la CI verte.
* Un jeton d'accès personnel GitHub ne peut pas modifier `.github/workflows/` sans la permission *Workflows* : un changement de CI se pousse avec ses propres identifiants.
* Un contrôle ne peut être rendu obligatoire qu'après avoir tourné au moins une fois.

Le 21/12/2026, avant cette protection, `feature/frontend` a été fusionnée trois fois directement dans `master` (une PR vers `master`, puis deux fusions sans PR). Rien n'a été cassé, mais la règle ci-dessus existe pour que cela ne se reproduise pas.

## 8. Branches du frontend

Le dossier `frontend/` est dans le même dépôt que le backend et suit les mêmes règles :

1. Partir de `develop` à jour : `git fetch origin` puis `git checkout -b feature/frontend-<sujet> origin/develop`. La branche longue `feature/frontend` reste utilisable à condition de la remettre à jour avant chaque série de modifications (`git merge origin/develop`) ; un sujet = une branche est plus lisible.
2. PR vers **`develop`** uniquement. Les contrôles `Build frontend (Angular)` et les tests Django doivent être verts.
3. Un changement limité à `frontend/` ne redéploie que le frontend (plan Jenkins `frontend`). Voir `docs/DEPLOIEMENT.md`, section 10.6.
4. Aucune clé d'application, aucun mot de passe ni jeton dans le dépôt. Le build utilise le marqueur `APP_KEY=__OKOK_APP_KEY__`, remplacé par le serveur. `API_BASE` reste `/api/v1` (chemin relatif).
5. Si `package.json` change, committer aussi `package-lock.json` (npm 11.6.2, voir `packageManager`).
