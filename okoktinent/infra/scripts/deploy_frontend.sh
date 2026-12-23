#!/usr/bin/env bash
# Publie l'application Angular (fichiers statiques deja construits) sur l'instance Elastic Beanstalk, sans toucher
# aux conteneurs : Nginx sert le dossier /opt/okoktinent-frontend/site monte en lecture seule.
# Usage : SHA=<commit> ./deploy_frontend.sh <archive.tgz>
#   <archive.tgz> : contenu de dist/frontend/browser (index.html a la racine), construit avec APP_KEY=__OKOK_APP_KEY__.
# Variables : SHA (obligatoire), S3_BUCKET, AWS_REGION (eu-north-1), EB_ENV (okoktinent-prod)
# Principe : archive -> S3 -> URL signee (10 min) -> l'instance la telecharge, remplace le marqueur __OKOK_APP_KEY__
# par la cle d'application du frontend (/opt/okoktinent-secrets/front_key.txt, jamais dans Git ni dans Jenkins)
# puis synchronise le dossier servi par Nginx.
set -euo pipefail

: "${SHA:?SHA du commit requis}"
ARCHIVE="${1:?archive .tgz requise}"
REGION="${AWS_REGION:-eu-north-1}"
EB_ENV="${EB_ENV:-okoktinent-prod}"
BUCKET="${S3_BUCKET:?S3_BUCKET requis}"
[[ "$SHA" =~ ^[0-9a-f]{7,40}$ ]] || { echo "SHA invalide: $SHA" >&2; exit 2; }
[ -f "$ARCHIVE" ] || { echo "Archive introuvable: $ARCHIVE" >&2; exit 2; }
LISTING=$(tar -tzf "$ARCHIVE")
grep -qE '^(\./)?index\.html$' <<<"$LISTING" || { echo "index.html absent de l'archive" >&2; exit 2; }

IID=$(aws elasticbeanstalk describe-environment-resources --environment-name "$EB_ENV" --region "$REGION" \
      --query 'EnvironmentResources.Instances[0].Id' --output text)
[ -n "$IID" ] && [ "$IID" != "None" ] || { echo "Aucune instance pour $EB_ENV" >&2; exit 1; }

KEY="frontend/$SHA.tgz"
aws s3 cp "$ARCHIVE" "s3://$BUCKET/$KEY" --region "$REGION" --only-show-errors
URL=$(aws s3 presign "s3://$BUCKET/$KEY" --expires-in 600 --region "$REGION")

read -r -d '' REMOTE <<EOF || true
set -euo pipefail
TMP=\$(mktemp -d); trap 'rm -rf "\$TMP"' EXIT
curl -fsSL "$URL" -o "\$TMP/site.tgz"
mkdir "\$TMP/site"; tar -xzf "\$TMP/site.tgz" -C "\$TMP/site"
[ -f "\$TMP/site/index.html" ] || { echo "archive invalide : index.html absent"; exit 1; }
KEYFILE=/opt/okoktinent-secrets/front_key.txt
[ -s "\$KEYFILE" ] || { echo "ECHEC: \$KEYFILE absent (cle d'application du frontend)"; exit 1; }
APPKEY=\$(tr -d ' \n\r' < "\$KEYFILE")
case "\$APPKEY" in ok_app_*) ;; *) echo "ECHEC: cle d'application invalide"; exit 1 ;; esac
N=\$(grep -rl '__OKOK_APP_KEY__' "\$TMP/site" --include='*.js' | wc -l)
[ "\$N" -ge 1 ] || { echo "ECHEC: marqueur __OKOK_APP_KEY__ introuvable (construire avec APP_KEY=__OKOK_APP_KEY__)"; exit 1; }
grep -rl '__OKOK_APP_KEY__' "\$TMP/site" --include='*.js' | xargs sed -i "s|__OKOK_APP_KEY__|\$APPKEY|g"
echo "[frontend] cle injectee dans \$N fichier(s)"
mkdir -p /opt/okoktinent-frontend/site
rsync -a --delete "\$TMP/site/" /opt/okoktinent-frontend/site/
chmod -R a+rX /opt/okoktinent-frontend/site
echo "$SHA" > /opt/okoktinent-frontend/VERSION
code=\$(curl -sk -o /dev/null -w '%{http_code}' https://localhost/)
echo "[frontend] GET / -> \$code"
[ "\$code" = 200 ] || { echo "ECHEC: la page d'accueil ne repond pas 200"; exit 1; }
echo "[frontend] OK ($SHA)"
EOF

CMD_ID=$(aws ssm send-command --region "$REGION" --instance-ids "$IID" --document-name AWS-RunShellScript \
         --comment "deploy-frontend $SHA" --timeout-seconds 300 \
         --parameters "$(python3 -c 'import json,sys;print(json.dumps({"commands":[sys.argv[1]]}))' "$REMOTE")" \
         --query Command.CommandId --output text)

STATUS=InProgress
for i in $(seq 1 60); do
  STATUS=$(aws ssm get-command-invocation --region "$REGION" --command-id "$CMD_ID" --instance-id "$IID" \
           --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Success|Failed|Cancelled|TimedOut) break ;; esac
  sleep 5
done
aws ssm get-command-invocation --region "$REGION" --command-id "$CMD_ID" --instance-id "$IID" \
  --query '[StandardOutputContent,StandardErrorContent]' --output text | sed -E 's#(X-Amz-[A-Za-z]+=)[^& ]+#\1***#g'
aws s3 rm "s3://$BUCKET/$KEY" --region "$REGION" --only-show-errors || true
[ "$STATUS" = Success ] || { echo "ECHEC du deploiement du frontend (statut SSM: $STATUS)" >&2; exit 1; }
echo "Frontend publie : $SHA"
