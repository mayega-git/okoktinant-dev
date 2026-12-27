# Journaux avec Grafana

```
instance applicative (Elastic Beanstalk)          serveur de supervision
conteneurs -> socket-proxy -> Alloy  --HTTP 3100, IP privee-->  Loki <- Grafana (127.0.0.1:3000)
                                                                              ^ tunnel SSM ou SSH
```

Promtail n'est plus maintenu (fin de vie le 2 mars 2026) : le collecteur est Grafana Alloy.
Versions figees : Loki 3.7.11, Grafana 13.4.1, Alloy 1.23.0, wollomatic/socket-proxy 1.14.0.

Limites memoire : Loki 512 Mo et Grafana 384 Mo sur le serveur ; Alloy 192 Mo et socket-proxy 32 Mo
sur l'instance applicative. Conservation : 14 jours. Aucun service AWS payant n'est ajoute
(le volume disque et la memoire sont pris sur les machines existantes).

## Installation

1. Mesurer le serveur (lecture seule) : `bash serveur/mesurer_serveur.sh`. Prevoir au moins 1,5 Go de
   memoire disponible et 10 Go de disque libre. Le serveur est partage : prevenir l'autre projet.
2. Reseau : creer un groupe de securite dedie, avec une seule regle entrante TCP 3100 dont la source
   est le groupe de securite de l'instance applicative, puis l'attacher au serveur. Jamais `0.0.0.0/0`.
3. Sur le serveur, copier le dossier `serveur/` puis :

   ```bash
   # fichier .env, jamais versionne
   umask 077
   read -rsp 'Mot de passe admin Grafana : ' MDP; echo
   printf 'LOKI_BIND_IP=%s\nGRAFANA_ADMIN_PASSWORD=%s\nGRAFANA_PORT=3000\n' \
     "IP_PRIVEE_SERVEUR" "$MDP" > .env
   docker compose up -d
   docker compose ps
   ```

4. Cote application : deployer le code (sans effet tant que `LOKI_URL` est absente), puis ajouter dans
   la console Elastic Beanstalk la propriete d'environnement `LOKI_URL=http://IP_PRIVEE_SERVEUR:3100`.
5. Verifier sur l'instance applicative :
   `docker compose -p okok-logs logs --tail 20 alloy` (aucune erreur d'envoi).

## Acces

Ouvrir un tunnel, puis http://localhost:3000 (utilisateur `admin`), tableau
"OkokTinent / Journaux OkokTinent".

```bash
# SSH (si la cle du serveur est disponible)
ssh -N -L 3000:127.0.0.1:3000 UTILISATEUR@ADRESSE_DU_SERVEUR

# ou SSM (serveur enregistre dans Systems Manager, greffon session-manager-plugin installe en local)
aws ssm start-session --target ID_INSTANCE_SERVEUR \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["3000"],"localPortNumber":["3000"]}'
```

`GRAFANA_ADMIN_PASSWORD` n'est lu qu'au premier demarrage. Pour le changer ensuite :
`docker compose exec grafana grafana cli admin reset-admin-password NOUVEAU`.

## Sous-domaine (facultatif)

Exige `TLS_MODE=certbot`. La page de connexion devient publique : mot de passe long obligatoire.

1. Reseau : ajouter au groupe dedie une regle TCP 3000, meme source que la regle 3100.
2. Serveur : ajouter au `.env` `GRAFANA_ROOT_URL=https://grafana.DOMAINE` et `GRAFANA_COOKIE_SECURE=true`,
   puis `docker compose up -d`.
3. Elastic Beanstalk : `GRAFANA_DOMAIN=grafana.DOMAINE` et `GRAFANA_UPSTREAM=IP_PRIVEE_SERVEUR:3000`.
   Le certificat du sous-domaine est demande au deploiement et renouvele avec l'autre.

Retour arriere : supprimer les deux proprietes Elastic Beanstalk et la regle TCP 3000.

## Retour arriere

- Collecteur : supprimer la propriete `LOKI_URL` (le hook arrete les conteneurs). Arret immediat sur
  l'instance : `docker compose -p okok-logs down`.
- Serveur : `docker compose down` (ajouter `-v` pour effacer les journaux et la base Grafana).
- Reseau : detacher puis supprimer le groupe de securite dedie.

Les journaux Docker restent sur l'instance applicative : `docker compose logs` fonctionne comme avant.

## Securite

- **Socket Docker.** Qui le controle est root sur la machine ; un montage `:ro` n'y change rien. Seul
  `socket-proxy` le monte. Il n'accepte que des lectures (liste, detail et journaux des conteneurs),
  uniquement depuis `alloy`, sur un reseau Docker interne, sans port publie, sans capacite, en lecture
  seule et avec un utilisateur non root.
- **Risque restant.** La lecture du detail d'un conteneur, necessaire a Alloy, expose ses variables
  d'environnement, donc les secrets de l'application. Un Alloy compromis pourrait les lire. Il n'ouvre
  aucun port publie ; garder les versions a jour et ne rien ajouter au reseau `socket`.
- **Loki n'a pas d'authentification.** Toute machine ou conteneur sortant par l'instance applicative
  peut lire et ecrire des journaux. La protection est l'IP privee et le groupe de securite. Le trafic
  est en HTTP a l'interieur du VPC.
- Si le groupe de securite de l'environnement Elastic Beanstalk est recree, mettre a jour la regle.

## Limites

- Si le serveur est injoignable trop longtemps, Alloy abandonne des lignes apres ses nouvelles
  tentatives ; elles restent lisibles sur l'instance avec `docker compose logs`.
- Les toutes dernieres lignes d'un conteneur supprime par un deploiement peuvent ne pas etre collectees.
- La surveillance du serveur lui-meme n'est pas couverte, et aucune alerte n'est configuree.
