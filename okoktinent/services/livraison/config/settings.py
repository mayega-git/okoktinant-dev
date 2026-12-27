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
SECRET_KEY, ALLOWED_HOSTS = resolve_secret_and_hosts("dev-insecure-livraison-secret-change-in-prod-004")
DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() == "true"

INSTALLED_APPS = build_installed_apps("delivery")
SPECTACULAR_SETTINGS = build_spectacular_settings(
    "OkokTinent — Livraison API",
    "Zones tarifaires, créneaux horaires, suivi GPS temps réel, tournées livreurs et incidents.",
)

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "okok_common.middleware.CorrelationIdMiddleware",
    "okok_common.audit.AuditEcrituresMiddleware",
    "django.middleware.common.CommonMiddleware",
]

# R21 : journal d'audit des ecritures du personnel (et des appels internes listes ci-dessous).
AUDIT_MODEL = "delivery.JournalAudit"
AUDIT_INTERNES = []

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = build_database_config("schema_livraison", BASE_DIR)
REST_FRAMEWORK = build_base_drf_settings()

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Douala"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
JWT_ISSUER = "okoktinent-auth"

BOUTIQUE_INTERNAL_URL = os.environ.get("BOUTIQUE_INTERNAL_URL", "http://boutique:8000/internal")
# R39 : une commande sur le creneau du jour est refusee a partir de (debut du creneau - ce delai), heure du serveur.
CRENEAU_DELAI_COMMANDE_MIN = int(os.environ.get("CRENEAU_DELAI_COMMANDE_MIN", "0"))
PAIEMENT_INTERNAL_URL = os.environ.get("PAIEMENT_INTERNAL_URL", "http://paiement:8000/internal")
OKOK_REDIS_BROKER = build_redis_client("REDIS_BROKER_URL")
OKOK_REDIS_CACHE = build_redis_client("REDIS_CACHE_URL")
LOGGING = build_logging_config()
globals().update(build_https_security_settings())
reload_drf_settings(SPECTACULAR_SETTINGS)
