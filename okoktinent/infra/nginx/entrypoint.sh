#!/bin/sh
set -eu

TLS_MODE="${TLS_MODE:-selfsigned}"
HTTPS_ENABLED="${HTTPS_ENABLED:-true}"
CORS_ALLOW_ORIGIN="${CORS_ALLOW_ORIGIN:-*}"
# R43 : jeton interne propre a la passerelle s'il existe, sinon l'ancien jeton commun.
INTERNAL_SERVICE_TOKEN="${INTERNAL_TOKEN_NGINX:-${INTERNAL_SERVICE_TOKEN:-dev_internal_s2s_token}}"
APP_KEY_REQUIRED_ON_LOGIN="${APP_KEY_REQUIRED_ON_LOGIN:-true}"
TLS_CERT_DIR="${TLS_CERT_DIR:-/etc/nginx/certs}"
TLS_CERT_FILE="${TLS_CERT_FILE:-$TLS_CERT_DIR/okok.crt}"
TLS_KEY_FILE="${TLS_KEY_FILE:-$TLS_CERT_DIR/okok.key}"

# TLS_MODE=certbot : certificat Let's Encrypt obtenu par infra/tls/certbot_tls.sh (monte en lecture seule).
# Tant qu'il n'existe pas, on reste sur le certificat auto-signe.
if [ "$TLS_MODE" = "certbot" ] && [ -n "${TLS_DOMAIN:-}" ]; then
    CERT_NAME=$(printf '%s' "$TLS_DOMAIN" | tr 'A-Z' 'a-z')
    [ "${TLS_STAGING:-false}" = "true" ] && CERT_NAME="$CERT_NAME-staging"
    LE_LIVE="${LE_DIR:-/etc/letsencrypt}/live/$CERT_NAME"
    if [ -s "$LE_LIVE/fullchain.pem" ] && [ -s "$LE_LIVE/privkey.pem" ]; then
        TLS_CERT_FILE="$LE_LIVE/fullchain.pem"
        TLS_KEY_FILE="$LE_LIVE/privkey.pem"
    else
        echo "[nginx-entrypoint] Certificat Let's Encrypt absent pour $CERT_NAME : certificat auto-signe en attendant."
    fi
fi

export INTERNAL_SERVICE_TOKEN TLS_CERT_FILE TLS_KEY_FILE

mkdir -p "$TLS_CERT_DIR" /etc/nginx/snippets /var/www/certbot

# 1. Générer certificat TLS auto-signé si absent (garantit le démarrage sur :443)
if [ ! -s "$TLS_CERT_FILE" ] || [ ! -s "$TLS_KEY_FILE" ]; then
    echo "[nginx-entrypoint] Génération certificat TLS auto-signé (/CN=okoktinent)..."
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
        -keyout "$TLS_KEY_FILE" \
        -out "$TLS_CERT_FILE" \
        -subj "/CN=okoktinent" >/dev/null 2>&1
    chmod 600 "$TLS_KEY_FILE"
    chmod 644 "$TLS_CERT_FILE"
fi

# 2. Configurer CORS dynamique selon CORS_ALLOW_ORIGIN
if [ "$CORS_ALLOW_ORIGIN" = "*" ]; then
    cat <<'EOF' > /etc/nginx/snippets/cors_set.conf
set $cors_origin "*";
if ($http_origin != "") {
    set $cors_origin $http_origin;
}
EOF
else
    ESCAPED_ORIGINS=$(printf '%s' "$CORS_ALLOW_ORIGIN" | sed 's#[.[*^$()+?{}|\\]#\\&#g; s#,#|#g; s# ##g')
    cat <<EOF > /etc/nginx/snippets/cors_set.conf
set \$cors_origin "";
if (\$http_origin ~* "^(${ESCAPED_ORIGINS})\$") {
    set \$cors_origin \$http_origin;
}
EOF
fi

# 3. En-têtes sécurité OWASP ASVS L1 + CORS centralisé (inclus dans chaque sous-bloc location)
HSTS_LINE=""
if [ "$HTTPS_ENABLED" = "true" ]; then
    HSTS_LINE='add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;'
fi
cat <<EOF > /etc/nginx/snippets/api_headers.conf
$HSTS_LINE
add_header X-Content-Type-Options "nosniff" always;
add_header X-Frame-Options "DENY" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
add_header X-Correlation-ID \$correlation_id always;
add_header Access-Control-Allow-Origin \$cors_origin always;
add_header Access-Control-Allow-Headers "Authorization, Content-Type, X-App-Key, Idempotency-Key, X-Correlation-ID, X-Visitor-Token, X-Suivi-Token" always;
add_header Access-Control-Allow-Methods "GET, POST, PUT, PATCH, DELETE, OPTIONS" always;
add_header Access-Control-Expose-Headers "X-Correlation-ID" always;
add_header Vary "Origin" always;
EOF

cat <<'EOF' > /etc/nginx/snippets/preflight.conf
error_page 418 = @cors_preflight;

if ($request_method = OPTIONS) {
    return 418;
}

location @cors_preflight {
    include /etc/nginx/snippets/api_headers.conf;
    add_header Access-Control-Max-Age 600 always;
    add_header Content-Length 0;
    add_header Content-Type text/plain;
    return 204;
}
EOF

# 4. Vérification X-App-Key sur /api/v1/auth/* selon APP_KEY_REQUIRED_ON_LOGIN
if [ "$APP_KEY_REQUIRED_ON_LOGIN" = "true" ]; then
    AUTH_APP_KEY_CHECK="auth_request /_verify_app_key;"
else
    AUTH_APP_KEY_CHECK="# auth_request disabled on /auth/* (APP_KEY_REQUIRED_ON_LOGIN=false)"
fi
export AUTH_APP_KEY_CHECK

# 5. Substitution explicite (préserve toutes les variables $ de Nginx)
envsubst '${INTERNAL_SERVICE_TOKEN} ${AUTH_APP_KEY_CHECK}' < /etc/nginx/routes.conf.template > /etc/nginx/routes.conf
envsubst '${TLS_CERT_FILE} ${TLS_KEY_FILE}' < /etc/nginx/nginx.conf.template > /etc/nginx/nginx.conf

# 6. Routage HTTP :80 selon TLS_MODE
if [ "$TLS_MODE" = "selfsigned" ] || [ "$TLS_MODE" = "certbot" ]; then
    cat <<'EOF' > /etc/nginx/snippets/http_mode.conf
# Sonde santé HTTP directe pour Elastic Beanstalk / Load Balancer (pas de 301)
location = /healthz {
    default_type application/json;
    return 200 '{"status":"ok","gateway":"nginx"}';
}

# Défi HTTP-01 Let's Encrypt / Certbot
location ^~ /.well-known/acme-challenge/ {
    root /var/www/certbot;
}

location / {
    return 301 https://$host$request_uri;
}
EOF
else
    cat <<'EOF' > /etc/nginx/snippets/http_mode.conf
include /etc/nginx/routes.conf;
EOF
fi

# 7. Sous-domaine Grafana (facultatif) : relaie vers le serveur de supervision par son adresse privee.
# Le bloc n'est ecrit que si le certificat du sous-domaine existe (voir infra/tls/certbot_tls.sh).
rm -f /etc/nginx/snippets/grafana.conf
if [ "$TLS_MODE" = "certbot" ] && [ -n "${GRAFANA_DOMAIN:-}" ] && [ -n "${GRAFANA_UPSTREAM:-}" ]; then
    G_NAME=$(printf '%s' "$GRAFANA_DOMAIN" | tr 'A-Z' 'a-z')
    G_CERT="$G_NAME"
    [ "${TLS_STAGING:-false}" = "true" ] && G_CERT="$G_CERT-staging"
    G_LIVE="${LE_DIR:-/etc/letsencrypt}/live/$G_CERT"
    if ! printf '%s' "$G_NAME" | grep -Eq '^[a-z0-9.-]+$' || ! printf '%s' "$GRAFANA_UPSTREAM" | grep -Eq '^[0-9.]+:[0-9]+$'; then
        echo "[nginx-entrypoint] GRAFANA_DOMAIN ou GRAFANA_UPSTREAM invalide (attendu : nom et IP:port) : sous-domaine ignore."
    elif [ -s "$G_LIVE/fullchain.pem" ] && [ -s "$G_LIVE/privkey.pem" ]; then
        cat > /etc/nginx/snippets/grafana.conf <<EOF
map \$http_upgrade \$connection_upgrade { default upgrade; "" close; }
server {
    listen 443 ssl;
    http2 on;
    server_name $G_NAME;
    ssl_certificate     $G_LIVE/fullchain.pem;
    ssl_certificate_key $G_LIVE/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    proxy_set_header Host \$host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto https;
    proxy_connect_timeout 5s;
    location = /login {
        limit_req zone=auth_limit burst=5 nodelay;
        proxy_pass http://$GRAFANA_UPSTREAM;
    }
    location /api/live/ {
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection \$connection_upgrade;
        proxy_set_header Host \$host;
        proxy_pass http://$GRAFANA_UPSTREAM;
    }
    location / { proxy_pass http://$GRAFANA_UPSTREAM; }
}
EOF
    else
        echo "[nginx-entrypoint] Certificat absent pour $G_CERT : sous-domaine Grafana non publie."
    fi
fi

# 8. Contact affiche par la page de confidentialite (variable Elastic Beanstalk, hors du depot).
CONTACT="${CONTACT_DONNEES_EMAIL:-}"
if [ -n "$CONTACT" ] && ! printf '%s' "$CONTACT" | grep -Eq '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'; then
    echo "[nginx-entrypoint] CONTACT_DONNEES_EMAIL invalide : ignore."
    CONTACT=""
fi
cat > /etc/nginx/snippets/legal.conf <<EOF
location = /legal.json {
    default_type application/json;
    return 200 '{"contact":"$CONTACT"}';
}
EOF

nginx -t
# "entrypoint.sh reload" : appele apres l'obtention ou le renouvellement d'un certificat.
if [ "${1:-}" = "reload" ]; then
    exec nginx -s reload
fi
exec nginx -g 'daemon off;'
