# Cahier de Développement Backend : OkokTinent (`v4.3`, 27 décembre 2026)

Ce document accompagne [dossier_architecture_infra.pdf](./dossier_architecture_infra.pdf) et le [cahier de déploiement](./cahier_deploiement.pdf). Il décrit le code présent dans le dépôt.

## 1. Périmètre implémenté

| Composant | Emplacement | Rôle |
|-----------|-------------|------|
| Socle partagé | `okoktinent/shared/okok_common/` | Erreurs RFC 7807, authentification JWT RS256, RBAC, pagination par curseur, appels internes, stockage des images, journaux sans données personnelles |
| Auth | `okoktinent/services/auth/` | Comptes, OTP, sessions, rôles, clés d'application, mot de passe oublié, journal d'audit |
| Boutique | `okoktinent/services/boutique/` | Catalogue, menus, panier, commandes, avis, tableaux de bord, intégration avec le module IA (voir la section 3) |
| Paiement | `okoktinent/services/paiement/` | Paiements, webhooks signés HMAC, adaptateurs MTN MoMo, Orange Money et bac à sable (simulés) |
| Livraison | `okoktinent/services/livraison/` | Zones, créneaux, courses, chaîne du chaud |
| Notification | `okoktinent/services/notification/` | Consommation des événements (Celery), e-mail par SMTP, SMS en mode console |
| Frontend | `frontend/` | Application Angular 21, publiée par Jenkins et servie par Nginx sur la même instance que l'API |
| Infrastructure | `okoktinent/infra/`, `okoktinent/.platform/`, `okoktinent/.ebextensions/` | Passerelle Nginx, PostgreSQL, TLS, sauvegardes, hooks Elastic Beanstalk |

Le moteur d'IA est développé par une autre équipe et hébergé à part (Render) ; le contrat est décrit dans `okoktinent/INTEGRATION_IA.md`.

## 2. Tâches de fond

* `boutique-scheduler` (toutes les 30 s) : expire les commandes non payées après 15 minutes (libère stock et créneau), rejoue les appels entre services échoués (table `evenement_outbox`) et envoie les événements à l'IA.
* `notif-worker` : lit le flux d'événements Redis.

## 3. Intégration du module IA

| Échange | Sens | Comportement |
|---------|------|--------------|
| `POST /api/v1/ia/recommendations` | Frontend vers Boutique, puis vers l'IA | Délai 1,5 s, cache 120 s, liste vide si l'IA est lente ou en panne |
| `POST /api/v1/ia/evenements` | Boutique vers l'IA | Par lots via `evenement_outbox` et `boutique-scheduler`, si `AI_SERVICE_TOKEN` est défini |
| `GET /api/v1/ia/catalogue` | L'IA vers Boutique | Sans donnée personnelle, jeton `IA_CATALOGUE_TOKEN` |

Le frontend n'appelle que la première route, depuis l'assistant. Aucun appel à `okok-rag` n'existe dans le code. La base n'est pas exposée : les vues `ia_readonly` existent mais ce moteur ne les utilise pas.

## 4. Sécurité applicative

* Jetons internes distincts par service, vérifiés par empreinte SHA-256.
* Limitation des tentatives de connexion, de saisie de code et de réinitialisation, avec blocage progressif (15 minutes à 24 heures).
* Mot de passe oublié par code à usage unique (15 minutes, stocké haché).
* Images validées puis réécrites avec Pillow (4 Mo et 25 mégapixels au plus), copiées sur S3 et restaurées à la demande.
* Content-Security-Policy, journal d'accès Nginx sans données personnelles.
* Versions de dépendances figées : Django 5.2.20, Django REST Framework 3.18.3, Pillow 13.0.0.

## 5. Exécution et tests en local

1. Copier `.env.example` vers `.env`, puis générer les clés JWT : `make keys` (dans `okoktinent/`).
2. Lancer les tests : `make test-all`. Contrôler le contrat d'API : `make openapi-check`.
3. Démarrer la pile : `make up`, puis `make migrate` et `make views`.

L'intégration continue (`.github/workflows/backend-ci.yml`) contrôle les secrets suivis par Git, le fichier Compose, la cohérence des diagrammes PlantUML et les tests Django de chaque service.

## 6. Contribution et livraison

Les branches `master` et `develop` sont protégées (pull request obligatoire, ni suppression ni force push). Aucun contrôle d'intégration continue n'est encore exigé pour fusionner. Jenkins déploie depuis `master` ; la procédure est dans le cahier de déploiement.

## 7. Limites connues et suites

| Sujet | État au 27 décembre 2026 |
|-------|--------------------------|
| Paiements mobiles | Adaptateurs simulés, aucun appel à un opérateur réel |
| SMS | Mode console uniquement |
| Journaux | Sur l'instance seulement (rotation Docker de 5 fichiers de 10 Mo), sans centralisation ni interface de visualisation |
| Alertes par e-mail | En cours de développement |
| Surveillance externe, chiffrement du disque | Non réalisés |
