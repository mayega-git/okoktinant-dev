# OkokTinent — Plateforme Backend Microservices (`okoktinent/`)

Implémentation backend conforme au dossier d'architecture et MLD **`v4.2`** (`dossier_architecture_infra.pdf` / `.tex` : 86 endpoints avec diagrammes de séquence et d'activité, et chapitre Déploiement). Guide de déploiement pas à pas : [`docs/DEPLOIEMENT.md`](../docs/DEPLOIEMENT.md).

> **Périmètre actuel :** socle Docker + PostgreSQL 16 (5 schémas isolés + 4 vues RO `ia_readonly` sans PII) + Redis 7 (broker `AOF`/`noeviction` + cache `allkeys-lru`) + Nginx API Gateway + **5 microservices Django/DRF** (`auth`, `boutique`, `paiement`, `livraison`, `notification`) + suites de tests unitaires/intégration locales.
> **Déploiement :** l'application tourne sur AWS Elastic Beanstalk (instance unique, Docker Compose) avec un CI/CD Jenkins. Le frontend Angular (dossier `frontend/` à la racine du dépôt) est construit par Jenkins et servi par la passerelle Nginx à la racine du site, sur la même origine que l'API. Le module IA est un service externe qui lit uniquement les 4 vues RO. Voir [`docs/DEPLOIEMENT.md`](../docs/DEPLOIEMENT.md).

> **Nouveau sur le projet (backend, tests, intégration ou frontend) ?** Lire d'abord [`HANDOVER_DEV.md`](../HANDOVER_DEV.md) : adresses du projet et de Jenkins, accès, procédure Git par microservice, déploiement, tests à écrire et actions à ne pas faire. Il ne contient aucun secret.

## Arborescence

```text
okoktinent/
├── docker-compose.yml               # Postgres 16, Redis Broker/Cache, 5 DRF, Celery worker, Nginx (sert aussi le frontend)
├── Jenkinsfile                      # Pipeline : plans auto, full, frontend, ou un microservice
├── .platform/                       # Hooks Elastic Beanstalk (hooks, confighooks) : secrets, clés JWT, migrations
├── Makefile                         # Cibles keys, up, migrate, views, test-all, down
├── .env.example                     # Gabarit des variables locales (ne jamais commiter .env)
├── infra/
│   ├── nginx/nginx.conf             # Routage /api/v1/*, blocage 403 /internal/*, rate limit, X-Correlation-ID
│   ├── postgres/init.sql            # 5 schémas + 5 rôles exclusifs + rôle ia_readonly + schema_ia_ro
│   ├── postgres/create_ia_views.sql # 4 vues PostgreSQL lecture seule sans PII pour ia_readonly
│   └── scripts/                     # gen_keys.sh, classify_changes.sh (plan Jenkins), deploy_service.sh, deploy_frontend.sh
├── shared/okok_common/              # RFC 7807 problem+json, RS256JWTAuthentication, ADR-003 fail-closed/open, curseur, bus Redis, client /internal/*
└── services/
    ├── auth/                        # schema_auth · Voir services/auth/README.md
    ├── boutique/                    # schema_boutique · Voir services/boutique/README.md
    ├── paiement/                    # schema_paiement · Voir services/paiement/README.md
    ├── livraison/                   # schema_livraison · Voir services/livraison/README.md
    └── notification/                # schema_notification · Voir services/notification/README.md
```

## Stockage des fichiers (images)
Pour une preuve de concept à 10 000 utilisateurs, sur une seule instance t3.small, le choix retenu est le suivant.

**Comment ça marche :**
* `auth` (photos de profil) et `boutique` (photos de produits) ont **chacun leur volume Docker** : `media_profils` et `media_produits`. Chaque service n'écrit que dans le sien.
* **Nginx sert les images directement** depuis ces volumes, en lecture seule, sous `/media/profils/` et `/media/produits/`. Ni Django ni la base n'interviennent dans l'affichage.
* Le code passe par l'API de stockage de Django (`okok_common/media.py`). Passer à S3 plus tard ne demandera qu'une configuration (`django-storages`), sans toucher aux vues.

**Pourquoi pas MinIO ni S3 tout de suite :**
* MinIO ajouterait environ 200 Mo de mémoire à une instance qui fait déjà tourner 12 conteneurs.
* S3 a un coût, et demanderait des droits IAM en plus.

**Volume à prévoir :** environ 10 000 photos de profil de 300 Ko et quelques centaines de photos de produits, soit environ 3 Go. Cela tient largement dans le disque de 30 Go.

**Sauvegarde :** les volumes vivent sur le disque de l'instance, comme `pgdata`. Ils sont à inclure dans la sauvegarde vers S3, au même titre que la base.

## Appels internes entre services (R43, R44)

* **Un jeton par service** : auth, boutique, paiement, livraison, notification et la passerelle nginx ont chacun leur `INTERNAL_TOKEN`, généré au déploiement (`.platform/hooks/predeploy/01_prepare_env_and_keys.sh`). Chaque conteneur ne reçoit que le sien. Il reçoit aussi `INTERNAL_TOKENS_ACCEPTES`, la liste des empreintes SHA-256 de tous les jetons, qui permet de reconnaître l'appelant sans connaître les jetons des autres (`okok_common/internes.py`).
* **Moindre privilège** : les routes internes sensibles n'acceptent que leurs appelants légitimes (`internal_from(...)`).
  * `payment-confirmed` et `payment-info` : paiement seulement.
  * `verify-pin` et `status` : livraison seulement.
  * `paiements/refund` : boutique et livraison.
  * `users/{id}` : boutique et notification.
  * `app-keys/verify` : nginx seulement.
* **Retour arrière** : `INTERNAL_TOKENS_SEPARES=false` dans la console Elastic Beanstalk remet le seul jeton commun `INTERNAL_SERVICE_TOKEN`, sans restriction par appelant. C'est aussi le mode local par défaut (`docker compose` sans ces variables).
* **Chiffrement (R44), écart justifié** : les appels internes passent en HTTP clair sur le réseau Docker `backend_net` (`internal: true`), qui est interne à une seule machine.
  * Aucun de ces ports n'est publié ; seul nginx expose 80/443.
  * Le trafic ne quitte donc jamais l'hôte, et l'intercepter suppose d'avoir déjà la main sur l'instance (où les jetons et les clés sont de toute façon lisibles).
  * Ajouter du TLS entre conteneurs (certificats internes, rotation) coûterait plus que le risque réduit.
  * À revoir si les services sont répartis sur plusieurs machines (ECS, plusieurs instances) : il faudra alors TLS mutuel ou un réseau maillé chiffré.

## Documentation Frontend Angular
* **Guide d'intégration transverse Angular** : [FRONTEND_GUIDE.md](FRONTEND_GUIDE.md) (Nginx `:8080`, `proxy.conf.json`, intercepteurs JWT/Refresh/Visiteur/`Idempotency-Key`, RFC 7807, types TypeScript, matrice des écrans par rôle).
* **Contrats d'API par microservice** : `services/<service>/README.md`.

## Démarrage et vérification en local (hors EC2)

1. Générer `.env` et la paire RSA 2048 JWT :
   ```bash
   cp .env.example .env
   make keys
   ```
2. Lancer les tests unitaires Python/Django (base SQLite isolée en mémoire/fichier) :
   ```bash
   make test-all
   ```
3. Démarrer la pile Docker complète, exécuter les migrations par schéma puis exposer les 4 vues RO `ia_readonly` :
   ```bash
   make up
   make migrate
   make views
   ```
