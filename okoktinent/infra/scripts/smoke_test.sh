#!/usr/bin/env bash
# Smoke test E2E non destructif contre une instance locale ou AWS Elastic Beanstalk déployée.
# Usage : ./infra/scripts/smoke_test.sh https://localhost:8443 [X_APP_KEY]
set -euo pipefail

BASE_URL="${1:-https://localhost:8443}"
BASE_URL="${BASE_URL%/}"
APP_KEY="${2:-${BOOTSTRAP_APP_KEY:-}}"

CURL_FLAGS=(-s)
if [[ "$BASE_URL" == https://* ]]; then
    CURL_FLAGS+=(-k)
fi

echo "=== Smoke Test OkokTinent sur : $BASE_URL ==="

check_status() {
    local method="$1"
    local path="$2"
    local expected="$3"
    local extra_args=("${@:4}")
    local code
    code=$(curl "${CURL_FLAGS[@]}" -o /tmp/okok_smoke_body -w "%{http_code}" -X "$method" "${extra_args[@]}" "${BASE_URL}${path}")
    if [ "$code" != "$expected" ]; then
        echo "[ECHEC] $method $path -> HTTP $code (attendu $expected)" >&2
        cat /tmp/okok_smoke_body >&2
        exit 1
    fi
    echo "[OK]    $method $path -> HTTP $code"
}

check_status GET "/healthz" 200
check_status GET "/" 200
check_status GET "/docs" 200
check_status GET "/docs/schemas/auth.json" 200
check_status GET "/docs/schemas/boutique.json" 200
check_status GET "/docs/schemas/paiement.json" 200
check_status GET "/docs/schemas/livraison.json" 200
check_status GET "/docs/schemas/notification.json" 200
check_status GET "/internal/commandes/00000000-0000-0000-0000-000000000000/payment-info" 403

# Vérifier CORS Preflight OPTIONS -> 204
code_opt=$(curl "${CURL_FLAGS[@]}" -D /tmp/okok_smoke_opt -o /dev/null -w "%{http_code}" \
    -X OPTIONS -H "Origin: https://front.local" -H "Access-Control-Request-Method: POST" \
    "${BASE_URL}/api/v1/auth/login")
if [ "$code_opt" != "204" ]; then
    echo "[ECHEC] OPTIONS preflight -> HTTP $code_opt (attendu 204)" >&2
    exit 1
fi
grep -qi "Access-Control-Allow-Origin" /tmp/okok_smoke_opt || { echo "[ECHEC] Header CORS absent sur OPTIONS" >&2; exit 1; }
echo "[OK]    OPTIONS preflight CORS -> HTTP 204"

# Vérifier protection X-App-Key : /api/v1/menus sans clé -> 401 RFC 7807
code_nokey=$(curl "${CURL_FLAGS[@]}" -D /tmp/okok_smoke_nokey_hdr -o /tmp/okok_smoke_nokey -w "%{http_code}" \
    "${BASE_URL}/api/v1/menus")
if [ "$code_nokey" != "401" ]; then
    echo "[ECHEC] GET /api/v1/menus sans X-App-Key -> HTTP $code_nokey (attendu 401)" >&2
    exit 1
fi
grep -qi "application/problem+json" /tmp/okok_smoke_nokey_hdr || { echo "[ECHEC] En-tête RFC 7807 absent sans X-App-Key" >&2; exit 1; }
echo "[OK]    GET /api/v1/menus sans X-App-Key -> HTTP 401 (RFC 7807)"

# Vérifier exemption X-App-Key sur webhooks (GET renvoie 405 Method Not Allowed, pas 401)
code_wh=$(curl "${CURL_FLAGS[@]}" -o /dev/null -w "%{http_code}" "${BASE_URL}/api/v1/webhooks/momo")
if [ "$code_wh" = "401" ]; then
    echo "[ECHEC] /api/v1/webhooks/momo ne doit pas renvoyer 401 (route exemptée)" >&2
    exit 1
fi
echo "[OK]    GET /api/v1/webhooks/momo (exempté X-App-Key) -> HTTP $code_wh"

if [ -z "$APP_KEY" ]; then
    echo "[INFO]  Aucune X-App-Key fournie (arg 2 ou BOOTSTRAP_APP_KEY) — vérifications publiques terminées."
    echo "=== Smoke tests de base réussis ==="
    exit 0
fi

HDR_KEY=(-H "X-App-Key: ${APP_KEY}")
check_status GET "/api/v1/menus" 200 "${HDR_KEY[@]}"
check_status GET "/api/v1/produits" 200 "${HDR_KEY[@]}"
check_status GET "/api/v1/promotions" 200 "${HDR_KEY[@]}"
check_status GET "/api/v1/zones" 200 "${HDR_KEY[@]}"
check_status GET "/api/v1/creneaux" 200 "${HDR_KEY[@]}"
check_status GET "/api/v1/panier/lignes" 200 "${HDR_KEY[@]}"

# Vérifier format d'erreur RFC 7807 sur login invalide
code_login=$(curl "${CURL_FLAGS[@]}" -o /tmp/okok_smoke_login -D /tmp/okok_smoke_hdr -w "%{http_code}" \
    -X POST "${HDR_KEY[@]}" -H "Content-Type: application/json" \
    -d '{"telephone":"+237600000000","motDePasse":"MauvaisPass123!"}' \
    "${BASE_URL}/api/v1/auth/login")
if [ "$code_login" != "401" ]; then
    echo "[ECHEC] POST /api/v1/auth/login -> HTTP $code_login (attendu 401)" >&2
    exit 1
fi
grep -qi "application/problem+json" /tmp/okok_smoke_hdr || { echo "[ECHEC] En-tête RFC 7807 absent" >&2; exit 1; }
echo "[OK]    POST /api/v1/auth/login (RFC 7807 problem+json) -> HTTP 401"

# Vérifier inscription visiteur unique
RAND_SUF=$(python3 -c 'import random; print(random.randint(100000,999999))')
check_status POST "/api/v1/auth/register" 201 \
    "${HDR_KEY[@]}" -H "Content-Type: application/json" \
    -d "{\"acceptePolitique\":true,\"nom\":\"SmokeTest\",\"telephone\":\"+237699${RAND_SUF}\",\"motDePasse\":\"SmokeOkok123!\"}"

echo "=== Tous les smoke tests ont réussi ==="
