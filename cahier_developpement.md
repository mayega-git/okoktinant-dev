# Cahier de Développement Backend : OkokTinent (`v4.3`, 27 décembre 2026)

Nous décrivons ici le code tel qu'il est dans le dépôt. La conception est dans [dossier_architecture_infra.pdf](./dossier_architecture_infra.pdf), la mise en production dans le [cahier de déploiement](./cahier_deploiement.pdf).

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
| Infrastructure | `okoktinent/infra/`, `okoktinent/.platform/`, `okoktinent/.ebextensions/` | Passerelle Nginx, PostgreSQL, TLS, sauvegardes, alertes par e-mail, journaux (Loki, Grafana, Alloy), hooks Elastic Beanstalk |

Le moteur d'IA est développé par une autre équipe et hébergé à part (Render) ; le contrat est décrit dans `okoktinent/INTEGRATION_IA.md`.

## 2. Tâches de fond

Deux conteneurs travaillent hors des requêtes HTTP. Toutes les 30 secondes, `boutique-scheduler` expire les commandes restées impayées depuis 15 minutes, ce qui libère le stock et le créneau. Il rejoue aussi les appels entre services qui ont échoué (table `evenement_outbox`) et envoie à l'IA les événements en attente. De son côté, `notif-worker` lit le flux d'événements Redis.

## 3. Intégration du module IA

| Échange | Sens | Comportement |
|---------|------|--------------|
| `POST /api/v1/ia/recommendations` | Frontend vers Boutique, puis vers l'IA | Délai 1,5 s, cache 120 s, liste vide si l'IA est lente ou en panne |
| `POST /api/v1/ia/evenements` | Boutique vers l'IA | Par lots via `evenement_outbox` et `boutique-scheduler`, si `AI_SERVICE_TOKEN` est défini |
| `GET /api/v1/ia/catalogue` | L'IA vers Boutique | Sans donnée personnelle, jeton `IA_CATALOGUE_TOKEN` |

Côté navigateur, seul l'assistant appelle l'IA, par la première route. Nous n'avons trouvé aucun appel à `okok-rag` dans le code. La base reste fermée de l'extérieur, et le moteur ne se sert pas des vues `ia_readonly` que nous avons créées.

## 4. Sécurité applicative

Chaque service a son propre jeton interne, que le destinataire vérifie par empreinte SHA-256. Les essais répétés de connexion, de code ou de réinitialisation finissent par bloquer le compte visé, de 15 minutes à 24 heures selon les récidives. Un mot de passe oublié se réinitialise avec un code à usage unique, valable 15 minutes et stocké haché.

Les images envoyées sont contrôlées (4 Mo et 25 mégapixels au plus), réécrites avec Pillow, copiées sur S3 puis restaurées à la demande si le disque les a perdues. Nginx pose une Content-Security-Policy et écrit un journal d'accès sans données personnelles. Les dépendances sont figées, entre autres Django 5.2.20, Django REST Framework 3.18.3 et Pillow 13.0.0.

## 5. Commandes, suivi et données personnelles

Un visiteur sans compte suit sa commande par un lien secret, de la forme `/suivi/<id_commande>#<jeton>`, ajouté à la notification quand `FRONTEND_BASE_URL` est défini. Le navigateur renvoie le jeton dans l'en-tête `X-Suivi-Token`. Boutique le compare elle-même ; Paiement et Livraison le lui font vérifier par une route interne, et refusent si elle ne répond pas.

Quatre variables bornent les commandes :

| Variable | Défaut | Limite |
|----------|--------|--------|
| `QUANTITE_MAX_PAR_ARTICLE` | 20 | Quantité d'un même article |
| `PANIER_LIGNES_MAX` | 30 | Lignes dans un panier |
| `COMMANDES_EN_ATTENTE_MAX` | 3 | Commandes impayées par téléphone ou par compte |
| `COMMANDES_PAR_IP_MAX_15MIN` | 10 | Commandes par adresse IP sur 15 minutes |

La dernière s'appuie sur le cache Redis : s'il est indisponible, seule la limite par téléphone ou compte reste.

Boutique, Paiement et Livraison tiennent chacun un journal d'audit des écritures faites par le personnel (auteur, rôle, adresse IP, action, données envoyées avec les secrets masqués). L'application interdit de modifier ou de supprimer ses lignes. Seul un administrateur le lit, par `/api/v1/admin/audit`, `/api/v1/paiements/audit` et `/api/v1/livraisons/audit`. La conservation sur douze mois et la protection côté base restent à organiser. Auth garde son propre journal d'activité.

À l'inscription, la case de consentement n'est pas cochée d'avance et `acceptePolitique` doit valoir `true`. La date et la version de la politique sont enregistrées. Un utilisateur connecté exporte ses données d'Auth par `GET /api/v1/users/me/export` ; ses commandes, paiements et avis se consultent dans leurs pages. La page `/confidentialite` affiche le contact réglé par `CONTACT_DONNEES_EMAIL`, ou aucun si la variable est vide.

Côté interface, la carte est limitée à l'okok sucré ou salé, avec bâton ou manioc (`frontend/src/app/core/offre.ts`). Cette restriction est dans le frontend, pas dans l'API.

## 6. Exécution et tests en local

1. Copier `.env.example` vers `.env`, puis générer les clés JWT : `make keys` (dans `okoktinent/`).
2. Lancer les tests : `make test-all`. Contrôler le contrat d'API : `make openapi-check`.
3. Démarrer la pile : `make up`, puis `make migrate` et `make views`.

L'intégration continue (`.github/workflows/backend-ci.yml`) contrôle les secrets suivis par Git, le fichier Compose, la cohérence des diagrammes PlantUML et les tests Django de chaque service.

## 7. Contribution et livraison

On passe par une pull request pour toute modification de `master` ou `develop` ; la suppression et le force push y sont interdits. GitHub n'exige pas encore que l'intégration continue passe avant la fusion : regardez son résultat vous-même. Jenkins déploie depuis `master`, comme l'explique le cahier de déploiement.

## 8. Limites connues et suites

| Sujet | État au 27 décembre 2026 |
|-------|--------------------------|
| Paiements mobiles | Adaptateurs simulés, aucun appel à un opérateur réel |
| SMS | Mode console uniquement |
| Journaux | Journaux Docker (rotation de 5 fichiers de 10 Mo), rassemblés dans Loki et consultés avec Grafana, conservés 14 jours |
| Alertes par e-mail | Installées ; elles n'envoient rien tant que `ALERT_EMAIL` est vide. Si toute l'instance s'arrête, aucun message ne part |
| Second facteur (TOTP) pour les administrateurs | Non livré |
| Surveillance externe, chiffrement du disque | Non réalisés |
