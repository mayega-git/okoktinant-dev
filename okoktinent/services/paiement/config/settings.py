import os
from pathlib import Path

from okok_common.openapi import build_installed_apps, build_spectacular_settings
from okok_common.settings_helper import (
    reload_drf_settings,
    build_base_drf_settings,
    build_database_config,
    build_https_security_settings,
    build_logging_config,
    build_redis_client,
    resolve_secret_and_hosts,
)

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY, ALLOWED_HOSTS = resolve_secret_and_hosts("dev-insecure-paiement-secret-change-in-prod-003")
DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() == "true"

INSTALLED_APPS = build_installed_apps("payments")
SPECTACULAR_SETTINGS = build_spectacular_settings(
    "OkokTinent — Paiement API",
    "Paiements MTN MoMo, Orange Money, Cash à la livraison, webhooks HMAC et remboursements.",
)

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "okok_common.middleware.CorrelationIdMiddleware",
    "okok_common.audit.AuditEcrituresMiddleware",
    "django.middleware.common.CommonMiddleware",
]

# R21 : journal d'audit des ecritures du personnel (et des appels internes listes ci-dessous).
AUDIT_MODEL = "payments.JournalAudit"
AUDIT_INTERNES = ['^/internal/paiements/refund$']

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = build_database_config("schema_paiement", BASE_DIR)
REST_FRAMEWORK = build_base_drf_settings()

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Douala"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
JWT_ISSUER = "okoktinent-auth"

BOUTIQUE_INTERNAL_URL = os.environ.get("BOUTIQUE_INTERNAL_URL", "http://boutique:8000/internal")
LIVRAISON_INTERNAL_URL = os.environ.get("LIVRAISON_INTERNAL_URL", "http://livraison:8000/internal")
PAYMENT_MODE = os.environ.get("PAYMENT_MODE", "SANDBOX")
OKOK_REDIS_BROKER = build_redis_client("REDIS_BROKER_URL")
OKOK_REDIS_CACHE = build_redis_client("REDIS_CACHE_URL")
LOGGING = build_logging_config()
globals().update(build_https_security_settings())
reload_drf_settings(SPECTACULAR_SETTINGS)
