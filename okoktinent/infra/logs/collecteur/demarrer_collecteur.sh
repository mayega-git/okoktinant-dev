#!/usr/bin/env bash
# Demarre le collecteur si la variable LOKI_URL est definie, l'arrete si elle ne l'est plus.
# Appele par les hooks Elastic Beanstalk : ne fait JAMAIS echouer un deploiement (code retour 0).
set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GET_CONFIG="${OKOK_GET_CONFIG:-/opt/elasticbeanstalk/bin/get-config environment}"

avertir() { echo "[journaux] AVERTISSEMENT : $*" >&2; }
compose() { timeout "${OKOK_LOGS_TIMEOUT:-180}" docker compose -p okok-logs -f "$DIR/docker-compose.yml" "$@"; }

# Les variables de la console EB font foi ; sans get-config (essai local), on lit l'environnement.
if config="$($GET_CONFIG 2>/dev/null)"; then
    LOKI_URL="$(printf '%s' "$config" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("LOKI_URL") or "")' 2>/dev/null)" || {
        avertir "configuration EB illisible, collecteur laisse tel quel."
        exit 0
    }
fi
export LOKI_URL="${LOKI_URL:-}"

if [ -z "$LOKI_URL" ]; then
    if [ -n "$(docker ps -aq --filter label=com.docker.compose.project=okok-logs 2>/dev/null)" ]; then
        compose down || avertir "arret du collecteur impossible."
    fi
    exit 0
fi

LOKI_URL="${LOKI_URL%/}"
if ! [[ "$LOKI_URL" =~ ^http://[A-Za-z0-9.-]+:[0-9]+$ ]]; then
    avertir "LOKI_URL invalide (attendu : http://hote:port), collecteur non demarre."
    exit 0
fi

DOCKER_GID="$(stat -c %g "${DOCKER_SOCK:-/var/run/docker.sock}" 2>/dev/null)" || {
    avertir "socket Docker introuvable, collecteur non demarre."
    exit 0
}
export DOCKER_GID

# --force-recreate : chaque deploiement remplace /var/app/current, donc le fichier config.alloy monte.
compose up -d --force-recreate --remove-orphans || avertir "collecteur non demarre, le site n'est pas affecte."
exit 0
