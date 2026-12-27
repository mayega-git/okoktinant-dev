#!/usr/bin/env bash
# Certificat Let's Encrypt (HTTP-01, webroot) pour la passerelle Nginx. Actif seulement si TLS_MODE=certbot.
# Usage : certbot_tls.sh [setup|renew]
#   setup (defaut, hooks Elastic Beanstalk) : installe le minuteur systemd puis obtient le certificat.
#   renew (minuteur systemd)                : obtient ou renouvelle le certificat.
# Variables (.env) : TLS_DOMAIN (obligatoire), TLS_EMAIL (facultative), TLS_STAGING=true pour les essais.
# En cas d'echec, Nginx garde le certificat en place (auto-signe au premier essai).
set -uo pipefail

ACTION="${1:-setup}"
APP_DIR="${APP_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
SYSTEMD_DIR="${SYSTEMD_DIR:-/etc/systemd/system}"
UNIT="okok-certbot"

log() { echo "[certbot-tls] $*"; }

if docker compose version >/dev/null 2>&1; then DC="docker compose"; else DC="docker-compose"; fi

cd "$APP_DIR" || exit 1
set -a
# shellcheck disable=SC1091
[ -f .env ] && . ./.env
set +a

CERTBOT_DIR="${CERTBOT_DIR:-/opt/okoktinent-certbot}"
CERTBOT_IMAGE="certbot/certbot:v5.12.1"

if [ "${TLS_MODE:-selfsigned}" != "certbot" ]; then
    if [ -f "$SYSTEMD_DIR/$UNIT.timer" ]; then
        systemctl disable --now "$UNIT.timer" || true
        rm -f "$SYSTEMD_DIR/$UNIT.timer" "$SYSTEMD_DIR/$UNIT.service"
        systemctl daemon-reload || true
        log "TLS_MODE n'est plus certbot : minuteur supprime."
    fi
    exit 0
fi

DOMAIN="$(printf '%s' "${TLS_DOMAIN:-}" | tr 'A-Z' 'a-z')"
if ! [[ "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
    log "TLS_DOMAIN absent ou invalide : certificat auto-signe conserve." >&2
    exit 1
fi

if [ "$ACTION" = "setup" ]; then
    cat > "$SYSTEMD_DIR/$UNIT.service" <<UNITEOF
[Unit]
Description=Certificat Let's Encrypt OkokTinent
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/env bash $APP_DIR/infra/tls/certbot_tls.sh renew
UNITEOF
    cat > "$SYSTEMD_DIR/$UNIT.timer" <<UNITEOF
[Unit]
Description=Renouvellement du certificat OkokTinent (deux fois par jour)

[Timer]
OnCalendar=*-*-* 03,15:00:00
RandomizedDelaySec=1h
Persistent=true

[Install]
WantedBy=timers.target
UNITEOF
    { systemctl daemon-reload && systemctl enable --now "$UNIT.timer"; } \
        || log "ATTENTION : minuteur de renouvellement non active." >&2
fi

# Une seule execution a la fois (deploiement et minuteur).
mkdir -p "$CERTBOT_DIR/conf" "$CERTBOT_DIR/www" "$CERTBOT_DIR/lib" "$CERTBOT_DIR/log"
chmod 755 "$CERTBOT_DIR" "$CERTBOT_DIR/www"
chmod 700 "$CERTBOT_DIR/conf" "$CERTBOT_DIR/lib" "$CERTBOT_DIR/log"
exec 9>"$CERTBOT_DIR/.lock"
flock -w 300 9 || { log "Une autre execution est en cours." >&2; exit 1; }

# Nom distinct en essai : un certificat de test n'est jamais conserve a la place du vrai.
CERT_NAME="$DOMAIN"
args=(certonly --webroot -w /var/www/certbot -d "$DOMAIN" --non-interactive --agree-tos --keep-until-expiring)
if [ "${TLS_STAGING:-false}" = "true" ]; then
    CERT_NAME="$DOMAIN-staging"
    args+=(--staging)
fi
args+=(--cert-name "$CERT_NAME")
if [ -n "${TLS_EMAIL:-}" ]; then
    args+=(--email "$TLS_EMAIL")
else
    args+=(--register-unsafely-without-email)
fi

# Nginx doit tourner (et avoir les variables a jour) pour servir le defi HTTP-01 sur le port 80.
$DC up -d --no-deps nginx || { log "Nginx indisponible." >&2; exit 1; }

status=0
timeout 300 docker run --rm \
    -v "$CERTBOT_DIR/conf:/etc/letsencrypt" \
    -v "$CERTBOT_DIR/lib:/var/lib/letsencrypt" \
    -v "$CERTBOT_DIR/log:/var/log/letsencrypt" \
    -v "$CERTBOT_DIR/www:/var/www/certbot" \
    "$CERTBOT_IMAGE" "${args[@]}" || status=$?
[ "$status" = 0 ] || log "ECHEC certbot (code $status) pour $DOMAIN. Nouvel essai au prochain passage du minuteur." >&2

# Certificat separe pour le sous-domaine Grafana : son echec ne touche pas le certificat principal.
if [ -n "${GRAFANA_DOMAIN:-}" ]; then
    g_name=$(printf '%s' "$GRAFANA_DOMAIN" | tr 'A-Z' 'a-z')
    g_args=()
    for a in "${args[@]}"; do
        case "$a" in
            "$DOMAIN") g_args+=("$g_name") ;;
            "$CERT_NAME") g_args+=("$g_name${CERT_NAME#"$DOMAIN"}") ;;
            *) g_args+=("$a") ;;
        esac
    done
    timeout 300 docker run --rm \
        -v "$CERTBOT_DIR/conf:/etc/letsencrypt" \
        -v "$CERTBOT_DIR/lib:/var/lib/letsencrypt" \
        -v "$CERTBOT_DIR/log:/var/log/letsencrypt" \
        -v "$CERTBOT_DIR/www:/var/www/certbot" \
        "$CERTBOT_IMAGE" "${g_args[@]}" || log "ECHEC certbot pour $g_name (site principal non affecte)." >&2
fi

# Rechargement meme apres un echec : un certificat deja present doit rester utilise.
$DC exec -T nginx sh /etc/nginx/entrypoint.sh reload \
    || { log "ECHEC du rechargement de Nginx." >&2; exit 1; }
[ "$status" = 0 ] && log "Certificat a jour pour $CERT_NAME, Nginx recharge."
exit "$status"
