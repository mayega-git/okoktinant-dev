#!/usr/bin/env bash
# Elastic Beanstalk AL2023 predeploy hook : génère/préserve .env sécurisé et clés JWT RS256.
set -euo pipefail

APP_DIR="/var/app/staging"
CUR_DIR="/var/app/current"
cd "$APP_DIR"

mkdir -p "$APP_DIR/infra/keys"

# Copie durable des secrets, HORS du dossier de l'application. Un deploiement echoue peut laisser
# /var/app/current vide : sans cette copie, .env (pepper des cles d'application, cle bootstrap, mots
# de passe) et les cles JWT seraient regeneres et toutes les cles d'application deviendraient invalides.
PERSIST_DIR="/opt/okoktinent-secrets"
mkdir -p "$PERSIST_DIR"
chmod 700 "$PERSIST_DIR"

# 1. Préserver les clés RSA existantes lors des redéploiements, sinon en générer
if [ -f "$CUR_DIR/infra/keys/jwt_private.pem" ] && [ -f "$CUR_DIR/infra/keys/jwt_public.pem" ]; then
    cp "$CUR_DIR/infra/keys/jwt_private.pem" "$APP_DIR/infra/keys/jwt_private.pem"
    cp "$CUR_DIR/infra/keys/jwt_public.pem" "$APP_DIR/infra/keys/jwt_public.pem"
elif [ -f "$PERSIST_DIR/jwt_private.pem" ] && [ -f "$PERSIST_DIR/jwt_public.pem" ]; then
    cp "$PERSIST_DIR/jwt_private.pem" "$APP_DIR/infra/keys/jwt_private.pem"
    cp "$PERSIST_DIR/jwt_public.pem" "$APP_DIR/infra/keys/jwt_public.pem"
else
    openssl genrsa -out "$APP_DIR/infra/keys/jwt_private.pem" 2048
    openssl rsa -in "$APP_DIR/infra/keys/jwt_private.pem" -pubout -out "$APP_DIR/infra/keys/jwt_public.pem"
fi
chmod 644 "$APP_DIR/infra/keys/jwt_private.pem" "$APP_DIR/infra/keys/jwt_public.pem"
install -m 600 "$APP_DIR/infra/keys/jwt_private.pem" "$PERSIST_DIR/jwt_private.pem"
install -m 600 "$APP_DIR/infra/keys/jwt_public.pem" "$PERSIST_DIR/jwt_public.pem"

# 2. Construire .env en préservant les secrets initiaux (PostgreSQL/Redis) et en appliquant les variables EB
python3 - <<'PY'
import json
import os
import secrets
import subprocess
from pathlib import Path

app_dir = Path("/var/app/staging")
cur_env_file = Path("/var/app/current/.env")
target_env_file = app_dir / ".env"

env_map: dict[str, str] = {}

def parse_env_file(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] == "'":
            v = v[1:-1]  # valeur protegee par shell_value() lors d'un deploiement precedent
        data[k.strip()] = v
    return data

# Base depuis .env existant (redéploiement sans casser la BDD déjà initialisée).
# Copie durable d'abord, puis le .env courant (prioritaire s'il existe).
persist_env_file = Path("/opt/okoktinent-secrets/env")
env_map.update(parse_env_file(persist_env_file))
env_map.update(parse_env_file(cur_env_file))

# Surcharges depuis la console Elastic Beanstalk (get-config environment)
try:
    out = subprocess.check_output(["/opt/elasticbeanstalk/bin/get-config", "environment"], text=True, timeout=5)
    eb_vars = json.loads(out)
    for k, v in eb_vars.items():
        if v is not None and str(v) != "":
            env_map[str(k)] = str(v)
    # Une variable presente dans la console au passage precedent et absente maintenant a ete supprimee
    # par l'operateur : on la retire aussi du .env et de la copie durable (sinon elle y resterait).
    console_keys_file = persist_env_file.parent / "console_keys"
    current_console = {str(k) for k, v in eb_vars.items() if v is not None and str(v) != ""}
    if console_keys_file.exists():
        for removed in set(console_keys_file.read_text(encoding="utf-8").split()) - current_console:
            env_map.pop(removed, None)
    console_keys_file.parent.mkdir(parents=True, exist_ok=True)
    console_keys_file.write_text("\n".join(sorted(current_console)) + "\n", encoding="utf-8")
    os.chmod(console_keys_file, 0o600)
except Exception:
    pass

had_seed_password = bool(env_map.get("SEED_ADMIN_PASSWORD")) and not env_map["SEED_ADMIN_PASSWORD"].startswith("CHANGE_ME")
had_bootstrap_key = bool(env_map.get("BOOTSTRAP_APP_KEY")) and not env_map["BOOTSTRAP_APP_KEY"].startswith("CHANGE_ME")
first_seed_creation = not (had_seed_password and had_bootstrap_key)

def ensure_secret(key: str, nbytes: int = 24) -> None:
    cur = env_map.get(key, "")
    if not cur or cur.startswith("CHANGE_ME"):
        env_map[key] = secrets.token_hex(nbytes)

defaults = {
    "NGINX_HOST_PORT": "80",
    "NGINX_HTTPS_PORT": "443",
    "HTTPS_ENABLED": "true",
    "TLS_MODE": "selfsigned",
    "CORS_ALLOW_ORIGIN": "*",
    "APP_KEY_REQUIRED_ON_LOGIN": "true",
    "SEED_ADMIN_TELEPHONE": "+237600000000",
    "SEED_ADMIN_NOM": "Administrateur",
    "POSTGRES_DB": "okoktinent",
    "POSTGRES_USER": "postgres",
    "POSTGRES_HOST": "postgres",
    "POSTGRES_PORT": "5432",
    "DJANGO_ENV": "production",
    "DJANGO_DEBUG": "False",
    "DJANGO_ALLOWED_HOSTS": ".elasticbeanstalk.com,.elb.amazonaws.com,localhost,127.0.0.1,nginx,auth,boutique,paiement,livraison,notification",
    "PAYMENT_MODE": "SANDBOX",
    "SMS_PROVIDER": "CONSOLE",
    "SMS_SENDER_ID": "OkokTinent",
    "EMAIL_PROVIDER": "CONSOLE",
}
for k, v in defaults.items():
    env_map.setdefault(k, v)

for secret_key in (
    "POSTGRES_PASSWORD",
    "SVC_AUTH_DB_PASS",
    "SVC_BOUTIQUE_DB_PASS",
    "SVC_PAIEMENT_DB_PASS",
    "SVC_LIVRAISON_DB_PASS",
    "SVC_NOTIFICATION_DB_PASS",
    "IA_READONLY_DB_PASS",
    "REDIS_BROKER_PASSWORD",
    "REDIS_CACHE_PASSWORD",
    "DJANGO_SECRET_KEY_AUTH",
    "DJANGO_SECRET_KEY_BOUTIQUE",
    "DJANGO_SECRET_KEY_PAIEMENT",
    "DJANGO_SECRET_KEY_LIVRAISON",
    "DJANGO_SECRET_KEY_NOTIFICATION",
    "INTERNAL_SERVICE_TOKEN",
    "MOMO_WEBHOOK_SECRET",
    "OM_WEBHOOK_SECRET",
    "SANDBOX_WEBHOOK_SECRET",
):
    ensure_secret(secret_key, 24)

# R43 : un jeton interne par service (et pour nginx). Chaque conteneur ne recoit que le sien, en clair,
# et les empreintes SHA-256 de tous (INTERNAL_TOKENS_ACCEPTES) pour reconnaitre l'appelant.
# INTERNAL_TOKENS_SEPARES=false (console EB) : retour au seul jeton commun INTERNAL_SERVICE_TOKEN.
import hashlib
appelants_internes = ("auth", "boutique", "paiement", "livraison", "notification", "nginx")
for nom in appelants_internes:
    ensure_secret(f"INTERNAL_TOKEN_{nom.upper()}", 24)
if env_map.get("INTERNAL_TOKENS_SEPARES", "true").strip().lower() == "false":
    env_map["INTERNAL_TOKENS_ACCEPTES"] = ""
else:
    env_map["INTERNAL_TOKENS_ACCEPTES"] = ",".join(
        f"{nom}:{hashlib.sha256(env_map[f'INTERNAL_TOKEN_{nom.upper()}'].encode('utf-8')).hexdigest()}"
        for nom in appelants_internes
    )

if not env_map.get("APP_KEY_PEPPER") or env_map["APP_KEY_PEPPER"].startswith("CHANGE_ME"):
    env_map["APP_KEY_PEPPER"] = secrets.token_urlsafe(48)

if not env_map.get("BOOTSTRAP_APP_KEY") or env_map["BOOTSTRAP_APP_KEY"].startswith("CHANGE_ME"):
    env_map["BOOTSTRAP_APP_KEY"] = f"ok_app_{secrets.token_urlsafe(24)}"

if not env_map.get("SEED_ADMIN_PASSWORD") or env_map["SEED_ADMIN_PASSWORD"].startswith("CHANGE_ME"):
    env_map["SEED_ADMIN_PASSWORD"] = secrets.token_urlsafe(15)

env_map["REDIS_BROKER_URL"] = f"redis://:{env_map['REDIS_BROKER_PASSWORD']}@redis-broker:6379/0"
env_map["REDIS_CACHE_URL"] = f"redis://:{env_map['REDIS_CACHE_PASSWORD']}@redis-cache:6379/0"

import re

def shell_value(v: str) -> str:
    """Protege une valeur pour que .env soit lisible par `source` (postdeploy) ET par docker compose.

    Un espace, une parenthese, un point-virgule... dans une valeur (ex. mot de passe d'application
    Gmail colle avec ses espaces) casserait `. ./.env` (code 127) et ferait echouer le deploiement.
    """
    if re.search(r"[\s();&|<>$`\"\\#]", v) and "'" not in v:
        return f"'{v}'"
    return v

lines = [f"{k}={shell_value(v)}" for k, v in sorted(env_map.items())]
target_env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
os.chmod(target_env_file, 0o600)
persist_env_file.parent.mkdir(parents=True, exist_ok=True)
persist_env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
os.chmod(persist_env_file, 0o600)
print(f"Generated {target_env_file} with {len(lines)} entries.")

if first_seed_creation:
    banner = (
        "\n===== SEED CREDENTIALS (keep these - shown only once) =====\n"
        f"SEED_ADMIN_TELEPHONE={env_map['SEED_ADMIN_TELEPHONE']}\n"
        f"SEED_ADMIN_PASSWORD={env_map['SEED_ADMIN_PASSWORD']}\n"
        f"BOOTSTRAP_APP_KEY={env_map['BOOTSTRAP_APP_KEY']}\n"
        "===========================================================\n"
    )
    print(banner, flush=True)
    try:
        with open("/var/log/eb-engine.log", "a", encoding="utf-8") as logf:
            logf.write(banner)
    except Exception:
        pass
PY
