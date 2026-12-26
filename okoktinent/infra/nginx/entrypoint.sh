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
add_header Access-Control-Allow-Headers "Authorization, Content-Type, X-App-Key, Idempotency-Key, X-Correlation-ID, X-Visitor-Token" always;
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

nginx -t
exec nginx -g 'daemon off;'
