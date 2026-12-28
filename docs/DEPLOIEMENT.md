# Guide de déploiement d'OkokTinent sur AWS

Voici comment nous avons déployé OkokTinent sur Amazon Web Services (AWS) et comment nous livrons chaque changement avec Jenkins. Une personne qui sait utiliser un terminal et la console AWS doit pouvoir refaire l'ensemble sans outil d'intelligence artificielle.

Il ne contient aucun secret. Toutes les valeurs propres à un compte (numéro de compte, adresses IP, identifiants de ressources, mots de passe, clés) sont écrites entre chevrons, par exemple `<ID_COMPTE_AWS>`. La table de correspondance avec les valeurs réelles est conservée par le propriétaire du projet, hors du dépôt (voir la section 13.4).

## Sommaire

1. Vue d'ensemble et vocabulaire
2. Prérequis
3. Compte AWS, utilisateur et rôles IAM
4. Réseau : groupes de sécurité et adresses IP fixes
5. Stockage des livrables : le bucket S3
6. Le paquet applicatif et ses scripts d'installation
7. Créer l'environnement Elastic Beanstalk
8. Premier démarrage et vérification
9. Jenkins : serveur, droits, pipeline et webhook
10. Livraison continue au quotidien
11. Exploitation : journaux, reprise, retour arrière, sauvegarde, secrets
12. Incidents rencontrés et remèdes
13. Annexes

---

## 1. Vue d'ensemble et vocabulaire

### 1.1 Ce qui est déployé

Une seule machine virtuelle AWS (instance EC2) héberge toute la plateforme sous forme de conteneurs Docker, pilotés par Docker Compose :

| Conteneur | Rôle |
|-----------|------|
| `nginx` | Passerelle : HTTPS sur le port 443, redirection du port 80, vérification de la clé d'application, routage vers les services |
| `auth`, `boutique`, `paiement`, `livraison`, `notification` | Les cinq microservices Django |
| `notif-worker` | Tâches de fond de la notification (Celery) |
| `boutique-scheduler` | Tâches périodiques de la boutique (expiration des commandes non payées, reprise des appels échoués) |
| `postgres` | Base PostgreSQL 16, un schéma par service |
| `redis-broker`, `redis-cache` | Deux instances Redis 7 (messages et cache) |

La machine est gérée par AWS Elastic Beanstalk (EB), en mode « instance unique » (pas de répartiteur de charge), sur la plateforme « Docker sur Amazon Linux 2023 ». La même instance sert le site (application Angular) et l'API : il n'y a pas d'hébergeur de frontend séparé. En production, on y accède par `https://okoktinent.duckdns.org`, avec un certificat Let's Encrypt (`TLS_MODE=certbot`, section 11.11) et un CORS limité à ce domaine. Sur une installation neuve, avant cette étape, l'accès se fait par adresse IP avec un certificat auto-signé.

Le schéma ci-dessous montre l'ensemble. La machine qui sert le site n'est pas seule : une seconde machine EC2, partagée avec un autre projet, héberge Jenkins, Loki et Grafana. Un bucket S3 garde les sauvegardes de la base, la copie des photos et les paquets de déploiement.

![Infrastructure en production](../diagrams/01_architecture_infrastructure.png)

### 1.2 Chaîne de livraison

![Du code à la production](../diagrams/03_livraison_exploitation.png)

```
Développeur --git push--> GitHub (branche master)
                              |  webhook (HTTP POST sur le port 8080)
                              v
                    Jenkins (EC2 distincte)
                      1. Decide : quels fichiers ont changé ?
                      2a. plan "full"  : zip -> S3 -> Elastic Beanstalk (tout le projet)
                      2b. plan "<service>" : commande SSM -> l'instance remplace
                          uniquement services/<service>/ et recrée uniquement ce conteneur
                      2c. plan "none"  : rien à déployer (documentation, scripts)
                              |
                              v
                    Instance Elastic Beanstalk (Docker Compose)
```

### 1.3 Vocabulaire

* EB : Elastic Beanstalk, service AWS qui crée l'instance, installe le paquet applicatif et suit sa santé.
* Version d'application : un paquet zip stocké sur S3 et enregistré dans EB sous une étiquette (`v-<numéro de build>-<commit>`).
* SSM : AWS Systems Manager. Sert ici à exécuter une commande sur l'instance sans ouvrir de connexion SSH.
* Rôle IAM (ou profil d'instance) : identité donnée à une machine pour qu'elle appelle AWS sans clé secrète stockée dessus.
* **Plan de déploiement** : résultat de l'étape « Decide » : `none`, `full` ou une liste de microservices.

---

## 2. Prérequis

### 2.1 Comptes et accès

* Un compte AWS dont vous êtes administrateur, avec un moyen de paiement valide.
* Un compte GitHub avec les droits d'administration sur le dépôt (pour créer le webhook et pousser les commits).
* Le dépôt GitHub du projet (public) : `https://github.com/<ORGANISATION_GITHUB>/<DEPOT>.git`. Le dépôt étant public, ni Jenkins ni l'instance n'ont besoin d'identifiants GitHub pour le lire. Si vous le rendez privé, il faudra ajouter des identifiants à Jenkins et modifier `deploy_service.sh` (voir la section 13.3).

### 2.2 Outils sur votre poste

| Outil | Usage | Vérification |
|-------|-------|--------------|
| AWS CLI v2 | Toutes les opérations AWS ci-dessous | `aws --version` |
| `git` | Récupérer et pousser le code | `git --version` |
| `python3` | Fabriquer le paquet zip | `python3 --version` |
| `ssh` | Accès à la machine Jenkins | `ssh -V` |
| `curl` | Tests HTTP | `curl --version` |

Installez l'AWS CLI en suivant la documentation officielle d'AWS (« Installing or updating to the latest version of the AWS CLI »).

### 2.3 Configurer l'AWS CLI

Créez une clé d'accès pour un utilisateur IAM d'administration (section 3.1), puis :

```bash
aws configure
# Saisir : clé d'accès, clé secrète, région eu-north-1, format de sortie json
aws sts get-caller-identity
```

Résultat attendu : un JSON contenant `Account` (votre numéro de compte, noté ici `<ID_COMPTE_AWS>`) et l'identité de l'utilisateur. Si la commande échoue avec `InvalidClientTokenId`, la clé est fausse ou désactivée.

Toutes les commandes de ce guide utilisent la région `eu-north-1` (Stockholm). Pour la changer, remplacez-la partout, y compris dans le `Jenkinsfile`.

Ne laissez jamais une clé d'accès dans un fichier du dépôt, dans un message ou dans un journal. Une clé qui a été partagée doit être désactivée et remplacée.

---

## 3. Compte AWS, utilisateur et rôles IAM

### 3.1 Utilisateur d'administration

Dans la console AWS : IAM, Utilisateurs, Créer un utilisateur. Donnez-lui les droits nécessaires à ce guide (Elastic Beanstalk, EC2, S3, IAM, SSM). Activez l'authentification multifacteur. Créez une clé d'accès pour l'AWS CLI.

### 3.2 Rôles utilisés par Elastic Beanstalk

Elastic Beanstalk a besoin de deux rôles.

Le rôle de service (utilisé par EB lui-même), nom conseillé `aws-elasticbeanstalk-service-role`, de confiance `elasticbeanstalk.amazonaws.com`, avec les politiques gérées `AWSElasticBeanstalkEnhancedHealth` et `AWSElasticBeanstalkManagedUpdatesCustomerRolePolicy`.

Le rôle d'instance (utilisé par la machine), nom `aws-elasticbeanstalk-ec2-role`, de confiance `ec2.amazonaws.com`, avec les politiques gérées `AWSElasticBeanstalkWebTier`, `AWSElasticBeanstalkMulticontainerDocker`, `AWSElasticBeanstalkWorkerTier` et `AmazonSSMManagedInstanceCore`. Sans cette dernière, le déploiement ciblé (section 10) ne peut pas atteindre l'instance.

Fichier `trust-ec2.json` :

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"Service": "ec2.amazonaws.com"},
    "Action": "sts:AssumeRole"
  }]
}
```

Création du rôle d'instance et de son profil :

```bash
aws iam create-role --role-name aws-elasticbeanstalk-ec2-role \
  --assume-role-policy-document file://trust-ec2.json
for p in AWSElasticBeanstalkWebTier AWSElasticBeanstalkMulticontainerDocker AWSElasticBeanstalkWorkerTier; do
  aws iam attach-role-policy --role-name aws-elasticbeanstalk-ec2-role \
    --policy-arn arn:aws:iam::aws:policy/$p
done
aws iam attach-role-policy --role-name aws-elasticbeanstalk-ec2-role \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name aws-elasticbeanstalk-ec2-role
aws iam add-role-to-instance-profile --instance-profile-name aws-elasticbeanstalk-ec2-role \
  --role-name aws-elasticbeanstalk-ec2-role
```

Le rôle de service se crée de la même façon avec une relation de confiance `elasticbeanstalk.amazonaws.com`. Si ces rôles existent déjà dans le compte (créés par la console EB lors d'un projet précédent), réutilisez-les.

État actuel à connaître : dans l'environnement de production décrit ici, les deux rôles existaient avant le projet et portent la politique large `PowerUserAccess`. Cela fonctionne mais dépasse le besoin. Remplacer cette politique par la liste ci-dessus est une amélioration de sécurité recommandée.

### 3.3 Rôle de la machine Jenkins

La machine Jenkins reçoit un rôle `jenkins-ec2-deploy-role` (profil d'instance `jenkins-ec2-deploy-profile`), de confiance `ec2.amazonaws.com`, avec :

* `AmazonS3FullAccess` : déposer les paquets. Pour restreindre, limitez à votre bucket.
* `AdministratorAccess-AWSElasticBeanstalk` : créer des versions et mettre à jour l'environnement.
* Une politique en ligne `okoktinent-ssm-deploy-service` qui n'autorise l'exécution de commandes SSM que sur les instances de l'environnement de production :

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Sid": "RunShellDocument", "Effect": "Allow", "Action": "ssm:SendCommand",
     "Resource": "arn:aws:ssm:<REGION>::document/AWS-RunShellScript"},
    {"Sid": "OnlyProdEnvInstances", "Effect": "Allow", "Action": "ssm:SendCommand",
     "Resource": "arn:aws:ec2:<REGION>:<ID_COMPTE_AWS>:instance/*",
     "Condition": {"StringEquals": {"ssm:resourceTag/elasticbeanstalk:environment-name": "okoktinent-prod"}}},
    {"Sid": "ReadCommandResults", "Effect": "Allow",
     "Action": ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations", "ssm:ListCommands"],
     "Resource": "*"}
  ]
}
```

Création :

```bash
aws iam create-role --role-name jenkins-ec2-deploy-role --assume-role-policy-document file://trust-ec2.json
aws iam attach-role-policy --role-name jenkins-ec2-deploy-role --policy-arn arn:aws:iam::aws:policy/AmazonS3FullAccess
aws iam attach-role-policy --role-name jenkins-ec2-deploy-role --policy-arn arn:aws:iam::aws:policy/AdministratorAccess-AWSElasticBeanstalk
aws iam put-role-policy --role-name jenkins-ec2-deploy-role \
  --policy-name okoktinent-ssm-deploy-service --policy-document file://ssm-deploy-service.json
aws iam create-instance-profile --instance-profile-name jenkins-ec2-deploy-profile
aws iam add-role-to-instance-profile --instance-profile-name jenkins-ec2-deploy-profile --role-name jenkins-ec2-deploy-role
```

Avantage de ce montage : aucune clé AWS n'est enregistrée dans Jenkins. La machine obtient des droits temporaires par son profil.

Contrôle : depuis la machine Jenkins, une commande SSM visant la machine Jenkins elle-même doit être refusée (`AccessDeniedException`), car elle n'a pas l'étiquette de l'environnement de production.

---

## 4. Réseau : groupes de sécurité et adresses IP fixes

### 4.1 Ports à ouvrir

| Machine | Port | Ouvert à | Raison |
|---------|------|----------|--------|
| Application | 80 | Internet (`0.0.0.0/0`) | Redirection vers HTTPS |
| Application | 443 | Internet | API, documentation Swagger |
| Application | 22 | Votre adresse IP uniquement (recommandé) | Administration SSH. Par défaut EB l'ouvre à tous ; restreignez-le. |
| Jenkins | 22 | Votre adresse IP | Administration |
| Jenkins | 8080 | Plages d'adresses des webhooks GitHub, plus votre IP | Interface Jenkins et réception du webhook |

Le groupe de sécurité de l'application est créé par Elastic Beanstalk. La règle du port 443 est ajoutée par le fichier `okoktinent/.ebextensions/03_https_security_group.config` du dépôt : ne la créez pas à la main.

### 4.2 Ouvrir le port 8080 de Jenkins aux webhooks GitHub

GitHub publie la liste de ses adresses d'envoi de webhooks :

```bash
curl -s https://api.github.com/meta | python3 -c "import json,sys; print('\n'.join(x for x in json.load(sys.stdin)['hooks'] if ':' not in x))"
```

La commande affiche les plages IPv4. Pour chacune, ajoutez une règle d'entrée sur le groupe de sécurité de Jenkins :

```bash
aws ec2 authorize-security-group-ingress --group-id <SG_JENKINS> \
  --protocol tcp --port 8080 --cidr <PLAGE_GITHUB>
```

Ajoutez aussi votre propre adresse pour utiliser l'interface : `--cidr <VOTRE_IP>/32`. GitHub peut changer ses plages : si les livraisons automatiques cessent de partir, relancez cette étape.

### 4.3 Adresse IP fixe pour Jenkins

Sans adresse fixe, l'IP de Jenkins change à chaque redémarrage et le webhook casse.

```bash
aws ec2 allocate-address --domain vpc \
  --tag-specifications 'ResourceType=elastic-ip,Tags=[{Key=Name,Value=okoktinent-jenkins}]'
aws ec2 associate-address --instance-id <ID_INSTANCE_JENKINS> --allocation-id <ID_ALLOCATION>
```

Notez l'adresse obtenue : `<IP_JENKINS>`.

L'adresse de l'application est créée automatiquement par Elastic Beanstalk en mode instance unique. Elle reste la même tant que l'environnement n'est pas recréé : si vous supprimez puis recréez l'environnement, l'adresse change et il faut prévenir l'équipe frontend. Pour la figer, allouez vous-même une adresse élastique et associez-la à l'instance après chaque recréation.

---

## 5. Stockage des livrables : le bucket S3

Les paquets zip transitent par un bucket S3. Choisissez un nom unique au monde, par exemple `okoktinent-eb-artifacts-<ID_COMPTE_AWS>`.

```bash
aws s3api create-bucket --bucket <BUCKET_ARTEFACTS> --region eu-north-1 \
  --create-bucket-configuration LocationConstraint=eu-north-1
aws s3api put-bucket-versioning --bucket <BUCKET_ARTEFACTS> --versioning-configuration Status=Enabled
aws s3api put-bucket-encryption --bucket <BUCKET_ARTEFACTS> \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-public-access-block --bucket <BUCKET_ARTEFACTS> \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

Contrôle : `aws s3api get-bucket-versioning --bucket <BUCKET_ARTEFACTS>` renvoie `Enabled`. Reportez le nom du bucket dans la variable `S3_BUCKET` du fichier `okoktinent/Jenkinsfile`.

---

## 6. Le paquet applicatif et ses scripts d'installation

### 6.1 Contenu du dépôt utile au déploiement

Tout se trouve dans le dossier `okoktinent/` du dépôt :

| Élément | Rôle |
|---------|------|
| `docker-compose.yml` | Définit les conteneurs. EB le lance sur l'instance |
| `.ebextensions/01_swap_and_system.config` | Crée 2 Go de mémoire d'échange (swap) : l'instance n'a que 2 Go de RAM |
| `.ebextensions/02_beanstalk_settings.config` | Adresse de contrôle de santé `/healthz`, disque 30 Go gp3, variables d'environnement par défaut |
| `.ebextensions/03_https_security_group.config` | Ouvre le port 443 |
| `.platform/hooks/predeploy/01_prepare_env_and_keys.sh` | Génère les clés JWT et le fichier `.env` des secrets (section 6.3) |
| `.platform/hooks/postdeploy/01_migrate_and_views.sh` | Migrations, comptes de départ, vues de la base (section 6.4) |
| `infra/scripts/package_eb.sh` | Fabrique le zip |
| `infra/backup/*.sh`, `.platform/hooks/postdeploy/02_install_backup.sh` | Sauvegarde quotidienne de la base et test de restauration (section 11.5) |
| `infra/nginx/` | Image de la passerelle, certificat auto-signé de premier démarrage |
| `Jenkinsfile`, `infra/scripts/*.sh` | Pipeline de livraison |

### 6.2 Fabriquer le paquet

```bash
cd okoktinent
./infra/scripts/package_eb.sh
```

Le script produit `okoktinent-eb-bundle.zip` en excluant les dossiers `.git`, `keys`, `certs`, les fichiers `.env` et les caches. Il conserve les droits d'exécution des fichiers `.sh` : un zip fabriqué autrement (par exemple en cliquant droit dans un explorateur de fichiers) perd ces droits et les scripts d'installation échouent.

### 6.3 Ce que fait le script `predeploy`

Il s'exécute sur l'instance avant chaque démarrage de l'application :

1. Il conserve la paire de clés RSA 2048 qui signe les jetons JWT si elle existe déjà dans `/var/app/current/infra/keys/`, sinon il en génère une. Ainsi un redéploiement ne déconnecte pas tous les utilisateurs.
2. Il construit le fichier `.env` en repartant de l'ancien, puis applique par-dessus les variables saisies dans la configuration d'Elastic Beanstalk.
3. Il génère tout secret manquant : mots de passe de la base et des cinq rôles de service, mots de passe Redis, clés secrètes Django, jeton inter-services, secrets des webhooks de paiement, mot de passe de l'administrateur de départ, clé d'application de départ (`BOOTSTRAP_APP_KEY`, de la forme `ok_app_...`).
4. À la toute première exécution, il écrit les identifiants de départ une seule fois dans `/var/log/eb-engine.log`.

Aucun secret n'est donc dans le dépôt : ils naissent sur l'instance.

### 6.4 Ce que fait le script `postdeploy`

Il s'exécute après le démarrage des conteneurs :

1. Il attend que PostgreSQL réponde.
2. Il réaligne les mots de passe des rôles `svc_auth`, `svc_boutique`, `svc_paiement`, `svc_livraison`, `svc_notification` et `ia_readonly` sur ceux du `.env` (le disque de la base survit aux redéploiements et pourrait avoir d'anciens mots de passe).
3. Il applique les migrations de chaque service.
4. Il crée le compte administrateur et la clé d'application de départ (`seed_admin`, `seed_bootstrap_app_key`).
5. Il crée les vues de lecture seule `ia_readonly` (`infra/postgres/create_ia_views.sql`), que le moteur d'IA externe n'utilise pas (section 11.15).

---

## 7. Créer l'environnement Elastic Beanstalk

À faire une seule fois.

### 7.1 Application

```bash
aws elasticbeanstalk create-application --application-name okoktinent --region eu-north-1
```

### 7.2 Première version

```bash
cd okoktinent && ./infra/scripts/package_eb.sh && cd ..
aws s3 cp okoktinent/okoktinent-eb-bundle.zip s3://<BUCKET_ARTEFACTS>/v-0-initial.zip --region eu-north-1
aws elasticbeanstalk create-application-version --application-name okoktinent \
  --version-label v-0-initial \
  --source-bundle S3Bucket=<BUCKET_ARTEFACTS>,S3Key=v-0-initial.zip --region eu-north-1
```

### 7.3 Paire de clés SSH

Si vous n'en avez pas :

```bash
aws ec2 create-key-pair --key-name <NOM_CLE_EC2> --query KeyMaterial --output text > <NOM_CLE_EC2>.pem
chmod 400 <NOM_CLE_EC2>.pem
```

Rangez le fichier `.pem` hors du dépôt. Il ouvre la machine Jenkins et l'instance applicative.

### 7.4 Environnement

Cherchez d'abord le nom exact de la plateforme disponible. Au moment de la rédaction : `64bit Amazon Linux 2023 v4.15.2 running Docker`.

```bash
aws elasticbeanstalk list-available-solution-stacks --region eu-north-1 \
  --query "SolutionStacks[?contains(@,'Amazon Linux 2023') && contains(@,'Docker')]" --output text
```

Puis :

```bash
aws elasticbeanstalk create-environment --region eu-north-1 \
  --application-name okoktinent --environment-name okoktinent-prod \
  --solution-stack-name "<NOM_PLATEFORME>" --version-label v-0-initial \
  --option-settings \
    Namespace=aws:elasticbeanstalk:environment,OptionName=EnvironmentType,Value=SingleInstance \
    Namespace=aws:elasticbeanstalk:environment,OptionName=ServiceRole,Value=aws-elasticbeanstalk-service-role \
    Namespace=aws:autoscaling:launchconfiguration,OptionName=IamInstanceProfile,Value=aws-elasticbeanstalk-ec2-role \
    Namespace=aws:autoscaling:launchconfiguration,OptionName=InstanceType,Value=t3.small \
    Namespace=aws:autoscaling:launchconfiguration,OptionName=EC2KeyName,Value=<NOM_CLE_EC2>
```

Valeurs retenues et pourquoi :

* `SingleInstance` : une seule machine, coût minimal, convient à une démonstration. Pas de haute disponibilité.
* `t3.small` : 2 vCPU, 2 Go de RAM. C'est juste pour dix conteneurs (environ 600 Mo restent libres) ; le swap de 2 Go créé par `.ebextensions` sert de filet. Pour une charge réelle, passez à `t3.medium` (changer `InstanceType` puis redéployer).

La création dure environ 5 minutes. Suivi :

```bash
aws elasticbeanstalk describe-environments --environment-names okoktinent-prod --region eu-north-1 \
  --query 'Environments[0].[Status,Health,CNAME]' --output text
```

On attend `Ready` et `Green`. Si l'état reste `Red` ou `Severe`, voir la section 12 et lisez les événements : `aws elasticbeanstalk describe-events --environment-name okoktinent-prod --max-items 20`.

---

## 8. Premier démarrage et vérification

### 8.1 Adresse de l'application

```bash
aws elasticbeanstalk describe-environment-resources --environment-name okoktinent-prod --region eu-north-1 \
  --query 'EnvironmentResources.Instances[0].Id' --output text      # identifiant de l'instance
aws ec2 describe-instances --instance-ids <ID_INSTANCE_APP> \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text   # adresse <IP_APP>
```

### 8.2 Tests depuis l'extérieur

```bash
curl -k https://<IP_APP>/healthz
```

Réponse attendue : un code 200. L'option `-k` est nécessaire car le certificat est auto-signé : un navigateur affichera un avertissement qu'il faut accepter en connaissance de cause. La documentation interactive est à `https://<IP_APP>/docs/`.

Si votre réseau local bloque ces appels (portail captif d'entreprise ou d'hôtel), passez par SSM, qui ne dépend pas de l'accès direct :

```bash
aws ssm send-command --region eu-north-1 --instance-ids <ID_INSTANCE_APP> \
  --document-name AWS-RunShellScript \
  --parameters 'commands=["curl -sk -o /dev/null -w %{http_code} https://localhost/healthz"]' \
  --query Command.CommandId --output text
aws ssm get-command-invocation --region eu-north-1 --command-id <ID_COMMANDE> \
  --instance-id <ID_INSTANCE_APP> --query '[Status,StandardOutputContent]' --output text
```

### 8.3 Récupérer les identifiants de départ

Ils sont dans le fichier `.env` de l'instance. Lisez-les par SSM ou par SSH et rangez-les dans un gestionnaire de mots de passe, jamais dans le dépôt :

```bash
sudo grep -E '^(SEED_ADMIN_TELEPHONE|SEED_ADMIN_PASSWORD|BOOTSTRAP_APP_KEY)=' /var/app/current/.env
```

* `SEED_ADMIN_TELEPHONE` et `SEED_ADMIN_PASSWORD` : compte administrateur.
* `BOOTSTRAP_APP_KEY` : clé d'application de départ, à envoyer dans l'en-tête `X-App-Key` pour se connecter la première fois.

### 8.4 Parcours de contrôle complet

Le script `smoke_admin_flow.sh` rejoue le parcours : connexion de l'administrateur avec la clé de départ, création d'une nouvelle clé d'application, appel d'un point de chaque service, et refus (401 ou 403) sans clé. Sur l'instance :

```bash
cd /var/app/current && BASE=https://localhost ./infra/scripts/smoke_admin_flow.sh /var/app/current/.env
```

Toutes les lignes doivent commencer par `OK`. Une ligne `FAIL` indique le point précis en erreur.

### 8.5 Donner l'accès à l'équipe frontend

1. Se connecter comme administrateur avec la clé de départ (`POST /api/v1/auth/login`).
2. Créer une clé dédiée au frontend (`POST /api/v1/admin/app-keys`) et la transmettre par un canal sûr. La valeur n'est affichée qu'à la création.
3. Ne jamais donner la clé de départ à l'équipe frontend.

---

## 9. Jenkins : serveur, droits, pipeline et webhook

### 9.1 Machine

Une instance EC2 distincte de l'application : Amazon Linux 2023, type `m7i-flex.large` (une taille plus petite suffit pour ce pipeline), même paire de clés, le profil d'instance `jenkins-ec2-deploy-profile`.

```bash
AMI=$(aws ssm get-parameter --region eu-north-1 \
  --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --query Parameter.Value --output text)
aws ec2 run-instances --region eu-north-1 --image-id "$AMI" --instance-type <TYPE_INSTANCE> \
  --key-name <NOM_CLE_EC2> --security-group-ids <SG_JENKINS> \
  --iam-instance-profile Name=jenkins-ec2-deploy-profile \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30,VolumeType=gp3}' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=okoktinent-jenkins}]'
```

Le groupe de sécurité `<SG_JENKINS>` (créé avant avec `aws ec2 create-security-group`) doit suivre la section 4. Associez l'adresse fixe (4.3).

### 9.2 Installation de Jenkins

Connexion : `ssh -i <NOM_CLE_EC2>.pem ec2-user@<IP_JENKINS>`. Installez Java 21, Git, puis Jenkins en suivant la documentation officielle (jenkins.io, page « Installing Jenkins », section Red Hat/Fedora : ajout du dépôt et de la clé de signature). En résumé :

```bash
sudo dnf install -y java-21-amazon-corretto-headless git
sudo wget -O /etc/yum.repos.d/jenkins.repo https://pkg.jenkins.io/redhat-stable/jenkins.repo
sudo rpm --import https://pkg.jenkins.io/redhat-stable/jenkins.io-2023.key   # clé : vérifier sur jenkins.io
sudo dnf install -y jenkins
sudo systemctl enable --now jenkins
```

Version en service : Jenkins 2.580.3, Java 21, Git 2.50, AWS CLI v2 préinstallé sur Amazon Linux 2023. Vérifiez que `aws sts get-caller-identity` répond depuis la machine sans configuration : c'est le profil d'instance qui répond.

Si l'adresse `http://<IP_JENKINS>:8080` ne répond pas : `sudo systemctl status jenkins` et `sudo journalctl -u jenkins -n 50`, puis revérifiez le groupe de sécurité.

### 9.3 Configuration initiale

1. Ouvrir `http://<IP_JENKINS>:8080`. Mot de passe initial : `sudo cat /var/lib/jenkins/secrets/initialAdminPassword`.
2. Installer les modules suggérés, plus : `GitHub`, `Pipeline` (`workflow-aggregator`) et `Matrix Authorization Strategy`.
3. Créer votre compte administrateur.
4. Gérer Jenkins, Sécurité, Autorisation : choisir « Project-based Matrix Authorization Strategy ». Donner tous les droits à votre compte administrateur et uniquement `Overall/Read` aux autres.

### 9.4 Le job

Nouvel élément, type Pipeline, nom `okoktinent`.

* Section Pipeline : « Pipeline script from SCM », SCM `Git`, URL du dépôt, branche `*/master`, chemin du script `okoktinent/Jenkinsfile`.
* **Décocher « Lightweight checkout »**. Sinon le build échoue avec « Unable to find okoktinent/Jenkinsfile », car le script est dans un sous-dossier et le pipeline a besoin de tout le dépôt (le script `classify_changes.sh` appelle `git diff`).
* Déclencheur : « GitHub hook trigger for GITScm polling ».
* Paramètre `SERVICE` : déclaré par le `Jenkinsfile`, il apparaît après la première exécution.

### 9.5 Webhook GitHub

Dépôt GitHub, Settings, Webhooks, Add webhook :

* Payload URL : `http://<IP_JENKINS>:8080/github-webhook/`
* Content type : `application/json`
* Événement : « Just the push event »

Après l'enregistrement, GitHub envoie un test : l'onglet « Recent Deliveries » doit montrer un code 200. Un délai d'attente ou un échec de connexion signale presque toujours un port 8080 fermé pour les adresses de GitHub (section 4.2).

### 9.6 Compte restreint pour un développeur

Pour qu'un développeur lance et suive des builds sans pouvoir modifier la configuration :

1. Gérer Jenkins, Utilisateurs, créer l'utilisateur (par exemple `dev-backend`).
2. Droits globaux : `Overall/Read` seulement.
3. Dans le job `okoktinent`, Configurer, « Enable project-based security » : ajouter l'utilisateur avec `Read`, `Build`, `Cancel`, `Workspace`.

Contrôle à faire : avec ce compte, `/manage`, `/script`, `/credentials` et `/job/okoktinent/configure` doivent répondre 403.

### 9.7 Premier build

1. Lancer le job (il s'exécute en mode `auto`). Ce premier build n'a pas de commit précédent : l'étape `Decide` compare avec `HEAD~1` et peut conclure `none`, ce qui est normal.
2. Relancer avec `Build with Parameters`, `SERVICE=full`. Le déploiement complet se déroule (environ 5 à 8 minutes).

---

## 10. Livraison continue au quotidien

### 10.1 Règles de décision

Le script `okoktinent/infra/scripts/classify_changes.sh <commit_base> <commit_cible>` lit la liste des fichiers modifiés et affiche une ligne :

| Fichiers modifiés | Plan | Effet |
|-------------------|------|-------|
| Uniquement dans `okoktinent/services/<nom>/` | `<nom>` (ou plusieurs noms) | Seul ce microservice est reconstruit et recréé |
| `okoktinent/shared/`, `docker-compose.yml`, `infra/` (hors `infra/scripts/`), `.platform/`, `.ebextensions/`, ou tout autre fichier du dossier `okoktinent/` | `full` | Déploiement Elastic Beanstalk complet : tous les conteneurs sont recréés |
| Uniquement dans `frontend/` | `frontend` | Application Angular reconstruite et publiée, sans toucher aux conteneurs |
| Seulement `Jenkinsfile`, `Makefile`, `README.md`, `FRONTEND_GUIDE.md`, `infra/scripts/`, documentation hors du dossier `okoktinent/` | `none` | Aucun déploiement |

Les plans se combinent : une modification de `okoktinent/services/auth/` et de `frontend/` donne `auth frontend`, un changement d'infrastructure et de `frontend/` donne `full frontend`. Dans ce dernier cas le frontend est publié après la fin de la mise à jour Elastic Beanstalk.

Le commit de base est le dernier build réussi. On peut aussi forcer le plan à la main avec le paramètre `SERVICE` (`full` ou le nom d'un service).

### 10.2 Plan `full`

1. `package_eb.sh` fabrique le zip.
2. Envoi sur S3 sous le nom `v-<numéro de build>-<commit court>.zip`.
3. `create-application-version` enregistre cette version, puis `update-environment` la déploie.

Pendant ce déploiement, EB rejoue le `predeploy`, recrée les conteneurs et rejoue le `postdeploy`.

### 10.3 Plan ciblé

`infra/scripts/deploy_service.sh <service>` agit, par SSM, sur l'unique instance de l'environnement :

1. Télécharge l'archive du commit sur GitHub (dépôt public) et en extrait uniquement `services/<service>/`.
2. Remplace uniquement ce dossier dans `/var/app/current` (`rsync --delete`).
3. `docker compose build <service>` puis `docker compose up -d --no-deps --force-recreate <service>` : les autres conteneurs ne sont pas touchés. Pour `notification`, le conteneur `notif-worker`, qui partage la même image, est recréé avec lui.
4. Attend jusqu'à deux minutes que le conteneur soit `healthy`, puis lance les migrations de ce service.
5. Affiche les journaux de la commande en masquant les valeurs `PASSWORD`, `KEY`, `SECRET`.

Limite connue à retenir : le déploiement ciblé modifie le dossier `/var/app/current` de l'instance sans passer par Elastic Beanstalk. Un déploiement complet ultérieur repart du paquet, donc du dépôt : il n'y a pas de dérive tant que tout passe par git.

### 10.4 Procédure d'un développeur

1. Créer une branche depuis `develop` : `feature/<module>-<sujet>` (frontend : `feature/frontend-<sujet>`).
2. Coder, lancer les tests (`make test-all`) et le contrôle du contrat d'API (`make openapi-check`).
3. Ouvrir une demande de fusion vers `develop`.
4. Une fois validée, `develop` est fusionnée dans `master` par une PR `develop` vers `master` (la protection de `master` interdit toute fusion directe) : c'est cette fusion qui déclenche le webhook. Les règles de branches sont décrites dans `CONTRIBUTING_GIT.md`.
5. Suivre le build dans Jenkins : la ligne « Plan de déploiement » indique ce qui sera fait.

### 10.5 Vérifier après un déploiement

```bash
aws elasticbeanstalk describe-environments --environment-names okoktinent-prod --region eu-north-1 \
  --query 'Environments[0].[VersionLabel,Health]' --output text
```

Puis le test `/healthz` et, si l'API a changé, `smoke_admin_flow.sh` (section 8.4).

### 10.6 Le frontend (application Angular)

L'application Angular est servie par le Nginx de la passerelle, sur la même adresse et le même certificat que l'API (`https://okoktinent.duckdns.org/`). Elle n'ajoute aucun conteneur ni processus : ce sont des fichiers statiques, environ 5 Mo sur le disque.

Chaîne de publication, pilotée par Jenkins quand `frontend/` change :

1. Étape « Build frontend » : `npm ci` (npm 11.6.2, version figée dans `package.json`) puis `npm run build` avec `APP_KEY=__OKOK_APP_KEY__` et `API_BASE=/api/v1`. La clé d'application n'est donc jamais dans Jenkins ni dans le dépôt.
2. Étape « Deploy frontend » : `infra/scripts/deploy_frontend.sh` envoie l'archive sur S3, l'instance la télécharge par SSM, remplace le marqueur `__OKOK_APP_KEY__` par la clé de `/opt/okoktinent-secrets/front_key.txt`, puis synchronise `/opt/okoktinent-frontend/site` (`rsync --delete`). Le script contrôle ensuite que `GET /` répond 200.
3. Nginx lit ce dossier en lecture seule (`/usr/share/nginx/html/app`). Les fichiers à empreinte (`main-XXXXXXXX.js`) sont mis en cache un an, `index.html` n'est jamais mis en cache, et toute URL inconnue hors `/api` renvoie l'application (routage côté navigateur).

Points à retenir :

| Sujet | Règle |
|-------|-------|
| Prérequis Jenkins | Node 22 (Angular 21 exige `^20.19.0`, `^22.12.0` ou plus ; une 20 plus ancienne échoue) installé sur l'EC2 Jenkins. Sur Amazon Linux 2023 : `sudo dnf search nodejs` puis `sudo dnf install -y nodejs22`, sinon le dépôt NodeSource (`https://rpm.nodesource.com/setup_22.x`). Vérifier avec `node -v` |
| Le dossier survit aux déploiements | Il est hors de `/var/app/current`. Un déploiement complet ne l'efface pas |
| Premier déploiement | Le dossier est vide tant que le frontend n'a pas été publié : `/` répond 404, l'API et `/healthz` fonctionnent |
| Rotation de la clé d'application | Mettre à jour `/opt/okoktinent-secrets/front_key.txt`, puis relancer un build avec `SERVICE=frontend` |
| Navigateur et certificat | Certificat Let's Encrypt reconnu (section 11.11). Sur une installation neuve sans nom de domaine, accepter une fois l'avertissement du certificat auto-signé |
| Retour arrière | Relancer un build de l'ancien commit avec `SERVICE=frontend` (une seule version est conservée sur le serveur) |
| Version publiée | `/opt/okoktinent-frontend/VERSION` contient le commit |
| Contrôle des demandes de fusion | Le travail « Build frontend (Angular) » de la CI GitHub reconstruit l'application à chaque push |
| Droits IAM de Jenkins | Déjà couverts par le rôle `jenkins-ec2-deploy-role` : accès S3, Elastic Beanstalk et `ssm:SendCommand`. Aucun ajout nécessaire |
| Fusion `develop` vers `master` sans changement de `frontend/` | Le plan est `full` sans `frontend` : le frontend n'est pas republié. Pour le republier : build Jenkins avec `SERVICE=frontend` |

---

## 11. Exploitation

### 11.1 Se connecter à l'instance sans SSH

```bash
aws ssm start-session --target <ID_INSTANCE_APP> --region eu-north-1
```

Cette commande demande le plugin « Session Manager » de l'AWS CLI (installation décrite dans la documentation d'AWS). À défaut, utilisez SSH avec la clé `.pem`, ou `aws ssm send-command` pour une commande isolée (section 8.2).

### 11.2 Journaux

| Besoin | Commande (sur l'instance) |
|--------|---------------------------|
| État des conteneurs | `cd /var/app/current && sudo docker compose ps` |
| Journal d'un service | `sudo docker logs --tail 100 current-<service>-1` |
| Déploiement EB | `sudo tail -n 100 /var/log/eb-engine.log` |
| Hooks | `sudo tail -n 100 /var/log/eb-hooks.log` |

Les journaux des conteneurs restent sur l'instance, gérés par Docker, avec une rotation de 5 fichiers de 10 Mo. Ce réglage vient de la configuration de l'instance : il n'est pas fixé dans les fichiers du dépôt, à contrôler avec `sudo docker inspect -f '{{.HostConfig.LogConfig}}' <conteneur>`. Ces fichiers disparaissent si l'instance est remplacée. Les lignes sont aussi envoyées à Loki et consultées avec Grafana (section 11.15) ; les commandes ci-dessus restent valables.

Le journal d'accès Nginx ne contient pas de données personnelles. Son format, `sans_donnees_personnelles`, écrit l'adresse IP, l'heure, la méthode, le chemin sans la chaîne de requête, le code, la taille, la durée, l'agent utilisateur et l'identifiant de corrélation. Les rejets de limitation de débit sont au niveau `info`, qui n'est pas écrit dans le journal d'erreurs.

### 11.3 Redémarrer un service

```bash
cd /var/app/current && sudo docker compose restart <service>
```

### 11.4 Retour arrière

* Déploiement complet : redéployer une ancienne version, qui reste enregistrée dans EB :
  ```bash
  aws elasticbeanstalk describe-application-versions --application-name okoktinent --region eu-north-1 \
    --query 'ApplicationVersions[].[VersionLabel,DateCreated]' --output text
  aws elasticbeanstalk update-environment --environment-name okoktinent-prod \
    --version-label <ANCIENNE_VERSION> --region eu-north-1
  ```
* Déploiement ciblé : le plus propre est d'annuler le commit fautif (`git revert <commit>`), de pousser, et de laisser Jenkins redéployer. En urgence, depuis une machine ayant les droits SSM : `SHA=<ancien_commit> ./okoktinent/infra/scripts/deploy_service.sh <service>`.

Attention : les migrations de base de données ne sont pas annulées par un retour arrière du code. Une migration qui supprime une colonne exige une correction de la base à part.

### 11.5 Sauvegarde de la base

Chaque jour vers 01 h 30 UTC, `infra/backup/backup_db.sh` exporte toutes les bases et les rôles (`pg_dumpall`), compresse, vérifie que l'export est complet, puis l'envoie chiffré (SSE-S3, AES256) sous `s3://<bucket>/backups/`. Le bucket est celui de la variable `MEDIA_S3_BUCKET` (section 11.10). Si elle est vide, la sauvegarde est désactivée. Le fichier temporaire (mode 600, sous `/var/tmp`) est supprimé dans tous les cas.

Le hook `.platform/hooks/postdeploy/02_install_backup.sh` installe le timer systemd `okok-backup.timer` à chaque déploiement complet. Une exécution manquée (instance arrêtée) est rattrapée au démarrage.

Pour vérifier ou lancer une sauvegarde à la main (sur l'instance, par Session Manager) :

```bash
systemctl list-timers okok-backup.timer
sudo systemctl start okok-backup.service        # sauvegarde immédiate
sudo journalctl -u okok-backup.service -n 50    # résultat ; un échec commence par "ECHEC"
systemctl is-failed okok-backup.service         # "failed" si la dernière sauvegarde a échoué
```

La sauvegarde est chiffrée au repos dans S3 (`--sse AES256`). Dernier test de restauration réussi : le 27/12/2026, 81 tables restaurées. Quand les alertes sont actives (section 11.14), une sauvegarde de plus de 26 heures déclenche un message. Sinon, contrôlez ces commandes, ou la date du dernier objet sous `backups/`, au moins une fois par semaine.

Testez la restauration après la mise en service, puis chaque mois :

```bash
cd /var/app/current && sudo ./infra/backup/restore_test.sh
```

Le script télécharge la dernière sauvegarde, la restaure dans un conteneur PostgreSQL jetable sans réseau, compte les tables, puis supprime le conteneur. La base réelle n'est pas touchée.

Les sauvegardes sont gardées 30 jours (variable `BACKUP_RETENTION_DAYS` pour changer). Seuls les objets `backups/okoktinent-*.sql.gz` sont supprimés. Le bucket étant versionné, une suppression garde l'ancienne version : pour la purger, ajoutez dans la console S3 une règle de cycle de vie **limitée au préfixe `backups/`** qui expire les versions non actuelles après 30 jours. Ne jamais appliquer de règle au préfixe `media/`.

Côté droits, le rôle d'instance doit avoir `s3:ListBucket`, `s3:PutObject`, `s3:GetObject` et `s3:DeleteObject` sur ce bucket. C'est le cas avec la politique actuelle `PowerUserAccess`. Si vous la remplacez par les politiques de la section 3.2, ajoutez ces droits.

En cas de perte de la base, voici la restauration en production. Les applications sont arrêtées pendant l'opération.

```bash
cd /var/app/current
aws s3 ls s3://<BUCKET>/backups/                # choisir la sauvegarde
( umask 077; aws s3 cp s3://<BUCKET>/backups/<FICHIER>.sql.gz /var/tmp/restore.sql.gz )
sudo docker compose stop                        # arrête tout
sudo docker compose up -d postgres              # la base seule
# Supprime la base actuelle : vérifiez le fichier téléchargé avant (gzip -t /var/tmp/restore.sql.gz).
sudo docker compose exec -T postgres sh -c 'dropdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
gzip -dc /var/tmp/restore.sql.gz | sudo docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d postgres'
rm -f /var/tmp/restore.sql.gz
```

Les erreurs `role "..." already exists` sont attendues. Relancez ensuite un déploiement complet, qui réaligne les mots de passe des rôles et redémarre les services.

La sauvegarde ne contient ni le `.env` (dont `APP_KEY_PEPPER`) ni les clés JWT de `/opt/okoktinent-secrets/`. Sans le même `APP_KEY_PEPPER`, les clés d'application restaurées sont inutilisables. Conservez une copie de ce dossier dans un coffre de mots de passe, hors de l'instance.

### 11.6 Changer un secret

* Mot de passe d'un service (`SVC_<SERVICE>_DB_PASS`), mots de passe Redis, clés secrètes Django : définir la nouvelle valeur comme propriété d'environnement dans EB (`aws elasticbeanstalk update-environment --option-settings Namespace=aws:elasticbeanstalk:application:environment,OptionName=<NOM>,Value=<VALEUR>`), car le `predeploy` applique ces propriétés par-dessus le `.env`. Le `postdeploy` réaligne alors les rôles de base `svc_*`. Après un changement de configuration, lancez un déploiement complet : un simple changement de configuration d'EB peut laisser le dossier de travail de l'instance incohérent.
* `POSTGRES_PASSWORD` (compte administrateur de la base) : ne pas le changer sans exécuter d'abord `ALTER ROLE postgres WITH PASSWORD '<NOUVEAU>'` dans la base. Le `postdeploy` ne le réaligne pas.
* Clé d'application d'un client : la faire pivoter par l'API (`POST /api/v1/admin/app-keys/{id}/rotate`) plutôt que par le `.env`.
* Mot de passe administrateur : par l'API (`POST /api/v1/auth/change-password`).
* Une clé AWS, un jeton GitHub ou un mot de passe qui a été diffusé en clair : désactivez-le chez le fournisseur sans attendre, puis créez-en un nouveau.

### 11.7 Coût

Deux instances EC2 en marche (application et Jenkins) plus du stockage : arrêter Jenkins entre deux livraisons réduit la facture mais suspend la livraison automatique. Surveillez la facture dans AWS Billing et créez une alerte budgétaire.

### 11.8 Modifier les variables d'environnement dans la console EB

Elastic Beanstalk génère le `.env` à partir des variables de la console puis redémarre les conteneurs. Ce que fait le projet pour que les secrets générés (mots de passe PostgreSQL, `APP_KEY_PEPPER`, clé d'amorçage, clés JWT) survivent :

1. Une copie durable vit dans `/opt/okoktinent-secrets/` : `env`, `jwt_private.pem`, `jwt_public.pem`, `console_keys` (noms des variables de la console), plus `front_key.txt` et `ia_key.txt` (clés d'application). Le dossier est en mode 700, les fichiers en 600.
2. `.platform/hooks/predeploy/` (déploiement d'application) et `.platform/confighooks/predeploy/` (changement de configuration) reconstruisent le `.env` depuis cette copie, puis appliquent les variables de la console, qui gardent la priorité. Le hook de configuration restaure aussi les clés JWT.
3. `.platform/confighooks/postdeploy/` réaligne les mots de passe des rôles PostgreSQL.

Règles : saisir toutes les variables, appliquer une seule fois, attendre `Ready`. Ne pas modifier `APP_KEY_PEPPER` ni `BOOTSTRAP_APP_KEY` (cela invaliderait toutes les clés d'application). Test fait en production le 21/12/2026 : ajout puis retrait d'une variable, secrets et clés conservés.

### 11.9 Comptes de test

Les commandes se lancent à la main par Session Manager (`sudo -i`, puis `cd /var/app/current` dans le nouveau shell) :

| Besoin | Commande |
|---|---|
| 3 comptes fixes (CLIENT `+237699000001`, FOURNISSEUR `+237699000002`, LIVREUR `+237699000003`) | `docker compose exec -T -e SEED_TEST_PASSWORD='<mot de passe>' auth python manage.py seed_test_accounts` ; `--reset-passwords` pour réinitialiser |
| N comptes aléatoires (plage `+2376991XXXXXX`, 1 à 50) | `docker compose exec -T -e SEED_TEST_PASSWORD='<mot de passe>' auth python manage.py seed_random_test_accounts --count 10` ; `--role CLIENT` (répétable) pour limiter les rôles |
| Supprimer les comptes aléatoires | `... seed_random_test_accounts --purge` (les 3 comptes fixes ne sont pas touchés) |

Sans `SEED_TEST_PASSWORD`, un mot de passe aléatoire est généré par compte et affiché une seule fois. Il n'y a pas de compte administrateur de test : l'administrateur est créé par `seed_admin`. Un compte créé par ces scripts n'a pas d'adresse e-mail et ne reçoit donc pas d'OTP par mail.

### 11.10 Copie des images sur S3

Les images restent servies par Nginx depuis les volumes. Si la variable `MEDIA_S3_BUCKET` est définie dans la console EB (valeur : le bucket des livrables, `okoktinent-eb-artifacts-<ID_COMPTE_AWS>`), chaque image envoyée est aussi copiée sous `media/produits/` ou `media/profils/`. Le bucket reste privé. Quand un fichier manque dans le volume (instance remplacée), le service le récupère dans S3 à la première demande.

Copier une fois les images déjà présentes, après avoir défini la variable :

```
docker compose exec -T boutique python manage.py shell -c "from okok_common import media; print(media.backup_all(url_prefix='/media/produits'))"
docker compose exec -T auth python manage.py shell -c "from okok_common import media; print(media.backup_all(url_prefix='/media/profils'))"
```

Le résultat est `(réussies, échouées)`. Un échec de copie ne bloque pas l'envoi d'une photo : il est écrit dans le journal du service, et ces deux commandes rattrapent les images manquantes. Ne pas ajouter de règle d'expiration qui toucherait le préfixe `media/`.

### 11.11 Nom de domaine et certificat Let's Encrypt

Avec `TLS_MODE=certbot`, le script `okoktinent/infra/tls/certbot_tls.sh` obtient un certificat reconnu par les navigateurs (défi HTTP-01 sur le port 80) et un minuteur systemd (`okok-certbot.timer`, deux fois par jour) le renouvelle puis recharge Nginx. Certificats et fichiers du défi sont dans `/opt/okoktinent-certbot/` (hors du dossier de l'application, ils survivent aux déploiements). Aucun service AWS supplémentaire n'est utilisé. Sans certificat (premier essai en échec), le site reste en ligne avec le certificat auto-signé et le déploiement réussit.

Étapes du propriétaire :

1. Sur https://www.duckdns.org, créer un sous-domaine et y saisir l'adresse IP élastique de l'instance. Vérifier depuis son poste : `nslookup <nom>.duckdns.org` doit renvoyer cette adresse.
2. Vérifier que le groupe de sécurité de l'instance autorise les ports 80 et 443 depuis `0.0.0.0/0`. Le port 80 doit rester ouvert en permanence, pour les renouvellements.
3. Fusionner la modification et laisser Jenkins faire un déploiement complet (plan `full`).
4. Essai : dans la console EB (Configuration, puis propriétés d'environnement), saisir :

| Variable | Valeur |
|---|---|
| `TLS_MODE` | `certbot` |
| `TLS_DOMAIN` | `<nom>.duckdns.org` (sans `https://` ni `/`) |
| `TLS_EMAIL` | adresse de contact (facultative) |
| `TLS_STAGING` | `true` |

5. Après la mise à jour, ouvrir `https://<nom>.duckdns.org/`. Le navigateur affiche encore un avertissement, mais l'émetteur du certificat doit être un émetteur de test Let's Encrypt (mention « STAGING »). En cas d'échec, consulter `/var/log/eb-hooks.log` et `/opt/okoktinent-certbot/log/letsencrypt.log` (Session Manager, section 11.1).
6. Passage au certificat réel : mettre `TLS_STAGING` à `false` et, dans la même mise à jour, `CORS_ALLOW_ORIGIN` à `https://<nom>.duckdns.org` (ajouter les autres origines encore utilisées, séparées par des virgules). Vérifier que le navigateur n'affiche plus d'avertissement.

Faire l'essai avec `TLS_STAGING=true` d'abord : Let's Encrypt limite le nombre d'essais et de certificats en production.

Relancer l'obtention sans attendre le minuteur : `sudo systemctl start okok-certbot.service`, puis `journalctl -u okok-certbot.service`. Vérifier le minuteur : `systemctl list-timers okok-certbot.timer`.

`DJANGO_ALLOWED_HOSTS` n'a pas à changer : Nginx transmet `Host: nginx` aux services. L'accès par adresse IP reste possible (`http://<IP_APP>/healthz` répond toujours 200), mais en HTTPS le navigateur signalera que le certificat ne correspond pas à l'adresse. Retour arrière : `TLS_MODE=selfsigned`.

### 11.12 Sécurité applicative en place

| Mesure | Détail |
|--------|--------|
| Jetons internes par service | Chaque service et la passerelle ont leur jeton `INTERNAL_TOKEN` ; le service appelé ne connaît que les empreintes SHA-256 (`okok_common/internes.py`). `INTERNAL_TOKENS_SEPARES=false` revient au jeton commun |
| Limitation des tentatives | Connexion, code OTP et mot de passe oublié : compteurs en base, blocage de durée doublée à chaque récidive, plafonnée à 24 h. S'ajoute à la limitation de débit de Nginx |
| Mot de passe oublié | `POST /api/v1/auth/password-reset/request` puis `/confirm` : code à usage unique valable 15 minutes, stocké haché, même réponse que le compte existe ou non |
| Images | Contrôle de la signature du fichier, taille et nombre de pixels bornés, réécriture complète par Pillow (les métadonnées EXIF sont perdues) |
| Navigateur | En-tête `Content-Security-Policy` sur l'application et les médias, HSTS en HTTPS |
| Journaux | Journal d'accès Nginx sans données personnelles (section 11.2) |
| Dépendances | Versions figées dans les `requirements.txt` (Django 5.2, DRF, Pillow) |

### 11.13 Protection des branches

Sur GitHub, on ne modifie `master` et `develop` que par pull request, et ni la suppression ni le force push n'y sont permis. Aucun contrôle d'intégration continue n'est encore exigé pour fusionner : le workflow `backend-ci.yml` s'exécute, mais son résultat doit être vérifié par la personne qui fusionne. Ce réglage se fait dans GitHub et n'est pas décrit par un fichier du dépôt.

### 11.14 Alertes par e-mail

Le hook `.platform/hooks/postdeploy/03_install_alerts.sh` installe le minuteur `okok-alerts.timer`, qui lance `infra/alerts/alertes.py` toutes les 5 minutes sur l'hôte. L'envoi n'a lieu que si `ALERT_EMAIL`, `EMAIL_HOST_USER` et `EMAIL_HOST_PASSWORD` sont renseignées ; `ALERT_EMAIL` vide désactive les alertes.

Le script contrôle l'état des conteneurs, la réponse du site et de l'API, le disque (seuil 85 %), le certificat (moins de 20 jours) et l'âge de la dernière sauvegarde (plus de 26 heures). Un message part à l'apparition d'un problème, puis un rappel toutes les 24 heures, puis un message au retour à la normale.

```bash
systemctl list-timers okok-alerts.timer
journalctl -u okok-alerts.service -n 30
sudo python3 /var/app/current/infra/alerts/alertes.py --test   # envoie un message d'essai
```

Si l'instance entière s'arrête, rien ne part. Il faudrait une surveillance externe, qui n'est pas en place, comme le chiffrement du disque et un contrôle d'intégration continue exigé avant fusion.

### 11.15 Liaison avec le module IA

La boutique appelle un moteur d'IA externe, hébergé sur Render, et lui ouvre la lecture du catalogue. La base n'est pas exposée.

| Variable | Rôle |
|----------|------|
| `OKOK_IA_BASE_URL` | Adresse du moteur (une valeur par défaut est dans `docker-compose.yml`) |
| `AI_SERVICE_TOKEN` | Jeton envoyé à l'IA ; vide : pas d'envoi d'événements ni d'historique |
| `IA_CATALOGUE_TOKEN` | Jeton exigé pour `GET /api/v1/ia/catalogue` ; vide : catalogue fermé |

Si le moteur est indisponible, les recommandations reviennent vides et la boutique continue de fonctionner.

### 11.16 Journaux avec Loki et Grafana

```
instance applicative : conteneurs -> socket-proxy -> Alloy --HTTP 3100, IP privée--> serveur de supervision : Loki <- Grafana
```

Loki et Grafana tournent sur le serveur qui héberge Jenkins. Sur l'instance applicative, Alloy lit les journaux Docker à travers un relais en lecture seule. Le collecteur démarre après chaque déploiement si `LOKI_URL` est définie, et son échec n'arrête pas le site. Loki garde 14 jours. La procédure complète est dans `okoktinent/infra/logs/README.md`.

| Variable (console EB) | Rôle |
|----------|------|
| `LOKI_URL` | Adresse privée de Loki, `http://<IP_PRIVEE_SUPERVISION>:3100` ; absente : pas de collecte |
| `GRAFANA_DOMAIN` | Sous-domaine de Grafana ; demande `TLS_MODE=certbot` |
| `GRAFANA_UPSTREAM` | `<IP_PRIVEE_SUPERVISION>:3000`, vers lequel Nginx relaie le sous-domaine |

Grafana est accessible sur ce sous-domaine, avec son propre certificat, ou par un tunnel SSM ou SSH. Sa page de connexion est alors publique, il lui faut un mot de passe long. Loki n'a pas d'authentification : sa seule protection est l'adresse privée et le groupe de sécurité, qui ne doit jamais ouvrir le port 3100 à `0.0.0.0/0`. Alloy peut lire les variables d'environnement des conteneurs ; gardez les versions à jour. Aucune alerte ne porte sur le serveur de supervision.

### 11.17 Variables ajoutées

| Variable (console EB) | Défaut | Rôle |
|----------|--------|------|
| `ALERT_EMAIL` | vide | Destinataire des alertes (section 11.14) |
| `CONTACT_DONNEES_EMAIL` | vide | Contact affiché sur la page `/confidentialite` |
| `FRONTEND_BASE_URL` | vide | Base du lien de suivi envoyé au client ; vide : pas de lien |
| `QUANTITE_MAX_PAR_ARTICLE` | 20 | Quantité maximale d'un article |
| `PANIER_LIGNES_MAX` | 30 | Lignes maximales d'un panier |
| `COMMANDES_EN_ATTENTE_MAX` | 3 | Commandes impayées par téléphone ou compte |
| `COMMANDES_PAR_IP_MAX_15MIN` | 10 | Commandes par adresse IP sur 15 minutes |

---

## 12. Incidents rencontrés et remèdes

Nous avons rencontré ces incidents pendant le déploiement initial. Si un symptôme revient, commencez par là.

| Symptôme | Cause | Remède |
|----------|-------|--------|
| Les conteneurs Celery ne démarrent pas, erreur `kombu`/`redis` à l'import | Versions incompatibles de `redis` et `kombu` | Versions bornées dans les `requirements.txt` : `redis>=5,<6`, `kombu>=5.4,<5.6` |
| `password authentication failed for user "svc_..."` après un redéploiement | Le disque de la base survit, mais le `.env` a de nouveaux mots de passe | Le `postdeploy` fait `ALTER ROLE` à chaque déploiement. Si l'erreur persiste, relancer un déploiement complet |
| Erreur 400 « Invalid HTTP_HOST header » | Le service reçoit un nom d'hôte non listé dans `DJANGO_ALLOWED_HOSTS` | Nginx transmet `Host: nginx` (valeur déjà dans la liste). Ne pas mettre `*` : Django le refuse en production |
| Le conteneur d'un service plante au démarrage sur un import circulaire | Gestionnaire d'exceptions importé trop tôt | Import déplacé dans la fonction (corrigé dans le code) |
| Swagger (`/docs/`) répond 500 ou schémas vides | Les réglages de la documentation n'étaient pas rechargés (cache interne de Django REST Framework) | La fonction `reload_drf_settings` est appelée à la fin de chaque `settings.py` |
| `/docs/` répond 500 | Directive `alias` Nginx mal formée | Remplacée par `root` et `rewrite ... break` dans `routes.conf.template` |
| Un service est `unhealthy` juste après un déploiement ; la vue plante à l'import | Erreur de syntaxe Python (étoile en trop devant un appel) dans `auth/views.py` | Corrigé. Réflexe : reproduire en local et lire `docker logs current-<service>-1` |
| Après un changement de configuration EB, l'application ne répond plus | Le dossier de travail `/var/app/staging` est incohérent | Lancer un déploiement complet (`SERVICE=full`) |
| Après une modification des variables d'environnement dans la console EB, erreurs 500 et `password authentication failed for user "svc_..."` | EB régénère le `.env` à partir des seules variables de la console et redémarre les conteneurs. Les hooks `.platform/hooks/` ne tournent pas pour un changement de configuration : les secrets générés (mots de passe PostgreSQL, `APP_KEY_PEPPER`, clé bootstrap) disparaissaient du `.env` | Les hooks `.platform/confighooks/predeploy/01_restore_env.sh` (restaure le `.env` depuis `/opt/okoktinent-secrets/env` puis applique les variables de la console) et `postdeploy/01_sync_db_roles.sh` (réaligne les rôles PostgreSQL) couvrent ce cas. Sans eux : restaurer le `.env` depuis la copie durable, `ALTER ROLE` des 5 rôles `svc_*`, puis `docker compose up -d --force-recreate` |
| Login en 500 : `Clé privée JWT RS256 absente` (après une mise à jour de configuration EB) | `infra/keys/` est recréé vide : la clé privée JWT n'existe plus dans le conteneur | Le hook `confighooks/predeploy/01_restore_env.sh` recopie `jwt_private.pem` et `jwt_public.pem` depuis `/opt/okoktinent-secrets`. Sans lui : copier les deux fichiers dans `/var/app/current/infra/keys/` puis recréer les services |
| 500 sur toute l'API alors que les conteneurs sont sains, juste après une recréation | `nginx` garde les anciennes adresses IP des conteneurs | `docker compose restart nginx` |
| Une variable supprimée de la console EB réapparaît dans le `.env` | Elle avait été recopiée dans la copie durable | Corrigé : les noms des variables de la console sont mémorisés dans `/opt/okoktinent-secrets/console_keys` et une variable retirée de la console est retirée du `.env`. Au tout premier passage rien n'est supprimé |
| `Temporary failure in name resolution` sur `smtp.gmail.com` (aucun e-mail OTP) | `backend_net` et `data_net` sont `internal: true` : les conteneurs n'avaient aucune sortie Internet | Réseau `egress_net` (non interne) rattaché à `notification`, `notif-worker` et `boutique` dans `docker-compose.yml`. Aucun port n'est publié par ces services |
| L'inscription réussit mais aucun e-mail OTP n'arrive, alors que le SMTP fonctionne | Le compte a été créé sans champ `email` : seul l'événement SMS (simulé) est publié | Le frontend doit envoyer `email` à l'inscription |
| `POST https://<site-vercel>/api/v1/auth/login` répond 405 | L'ancien déploiement Vercel n'avait pas de fonction pour `/api/v1`, donc le site s'appelait lui-même | Le frontend contient maintenant la fonction proxy `frontend/api`. L'application servie par la passerelle (`https://<IP_APP>/`) appelle l'API en chemin relatif, sans proxy |
| Build Jenkins en échec : « Unable to find okoktinent/Jenkinsfile » | « Lightweight checkout » activé | Le décocher (section 9.4) |
| Le build ne déploie rien alors qu'un service a changé | Pas de build réussi précédent, comparaison avec `HEAD~1` | Relancer avec `SERVICE=<nom>` ou `full` |
| Un déploiement complet recrée tous les conteneurs alors qu'un seul service a changé | Le plan était `full` (fichier hors `services/` modifié) | Normal. Pour éviter cela, ne modifier qu'un dossier `services/<nom>/` par commit |
| `curl` vers l'application bloqué ou intercepté depuis votre poste | Portail captif ou filtrage du réseau local | Tester par SSM (section 8.2) ou changer de réseau |
| Le webhook GitHub reste en attente | Port 8080 de Jenkins fermé aux adresses de GitHub | Section 4.2 |

---

## 13. Annexes

### 13.1 Variables d'environnement (noms seulement)

Définies par défaut dans `.ebextensions/02_beanstalk_settings.config` et complétées par le `predeploy` :

`DJANGO_ENV`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `NGINX_HOST_PORT`, `NGINX_HTTPS_PORT`, `HTTPS_ENABLED`, `TLS_MODE`, `TLS_DOMAIN`, `TLS_EMAIL`, `TLS_STAGING`, `CORS_ALLOW_ORIGIN`, `APP_KEY_REQUIRED_ON_LOGIN`, `PAYMENT_MODE`, `SMS_PROVIDER`, `SMS_SENDER_ID`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_HOST`, `POSTGRES_PORT`, `SEED_ADMIN_TELEPHONE`, `SEED_ADMIN_NOM`.

Générées au premier déploiement (secrets) : `POSTGRES_PASSWORD`, `SVC_AUTH_DB_PASS`, `SVC_BOUTIQUE_DB_PASS`, `SVC_PAIEMENT_DB_PASS`, `SVC_LIVRAISON_DB_PASS`, `SVC_NOTIFICATION_DB_PASS`, `IA_READONLY_DB_PASS`, `REDIS_BROKER_PASSWORD`, `REDIS_CACHE_PASSWORD`, `DJANGO_SECRET_KEY_AUTH`, `DJANGO_SECRET_KEY_BOUTIQUE`, `DJANGO_SECRET_KEY_PAIEMENT`, `DJANGO_SECRET_KEY_LIVRAISON`, `DJANGO_SECRET_KEY_NOTIFICATION`, `INTERNAL_SERVICE_TOKEN`, `MOMO_WEBHOOK_SECRET`, `OM_WEBHOOK_SECRET`, `SANDBOX_WEBHOOK_SECRET`, `APP_KEY_PEPPER`, `BOOTSTRAP_APP_KEY`, `SEED_ADMIN_PASSWORD`.

Saisies par le propriétaire dans la console EB (jamais dans Git) : `EMAIL_PROVIDER`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `AI_SERVICE_TOKEN`, `IA_CATALOGUE_TOKEN`, `OKOK_IA_BASE_URL`. Une valeur contenant des espaces est acceptée (le `.env` la met entre apostrophes).

Valeurs de production à connaître : `SMS_PROVIDER=CONSOLE` (les SMS ne sont pas réellement envoyés, ils sont écrits dans les journaux), `PAYMENT_MODE=SANDBOX` (aucun vrai paiement), `CORS_ALLOW_ORIGIN=*` (à restreindre à l'origine du frontend dès qu'elle est connue). Ces trois points sont à traiter avant une mise en service réelle.

### 13.2 Commandes de référence

| Action | Commande |
|--------|----------|
| Tester en local | `cd okoktinent && make test-all` |
| Contrôler le contrat d'API | `make openapi-check` |
| Fabriquer le paquet | `./infra/scripts/package_eb.sh` |
| Déployer un service | `SHA=<commit> ./infra/scripts/deploy_service.sh <service>` |
| Prévoir le plan d'un push | `./infra/scripts/classify_changes.sh <commit_base> <commit_cible>` |
| État de l'environnement | `aws elasticbeanstalk describe-environments --environment-names okoktinent-prod` |

### 13.3 Si le dépôt devient privé

`deploy_service.sh` télécharge l'archive de `codeload.github.com` sans identifiant. Pour un dépôt privé, il faudrait fournir à l'instance un jeton en lecture seule (stocké dans AWS Secrets Manager ou le magasin de paramètres SSM, jamais en clair dans le script), et Jenkins aurait besoin d'identifiants pour cloner. Cette modification n'est pas faite.

### 13.4 Table de correspondance (hors dépôt)

Les valeurs suivantes ne figurent pas dans ce document ; le propriétaire du projet les conserve dans un fichier non versionné :

`<ID_COMPTE_AWS>`, `<BUCKET_ARTEFACTS>`, `<IP_APP>`, `<ID_INSTANCE_APP>`, `<IP_JENKINS>`, `<ID_INSTANCE_JENKINS>`, `<SG_JENKINS>`, `<NOM_CLE_EC2>` et le chemin du fichier `.pem`, `<ORGANISATION_GITHUB>/<DEPOT>`, ainsi que tous les identifiants et clés (administrateur de l'application, clé de départ, comptes Jenkins).

Le fichier du dépôt `HANDOVER_DEV.md` donne le mode d'emploi côté développeur et les règles de transmission.
