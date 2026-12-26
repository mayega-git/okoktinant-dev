"""Settings for Microservice Auth (schema_auth)."""
from __future__ import annotations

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

SECRET_KEY, ALLOWED_HOSTS = resolve_secret_and_hosts("dev-insecure-auth-secret-change-in-prod-please-001")
DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() == "true"

INSTALLED_APPS = build_installed_apps("accounts")
SPECTACULAR_SETTINGS = build_spectacular_settings(
    "OkokTinent — Auth API",
    "Authentification OTP, JWT RS256, gestion des comptes, staff et RBAC.",
)

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "okok_common.middleware.CorrelationIdMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = build_database_config("schema_auth", BASE_DIR)
REST_FRAMEWORK = build_base_drf_settings()

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Douala"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

# R31 : longueur minimale, mots de passe courants et uniquement numeriques refuses.
# R47 : version du texte d'information sur les donnees personnelles, enregistree avec chaque consentement.
# A changer a chaque modification du texte (frontend : features/legal/confidentialite.page.ts).
POLITIQUE_CONFIDENTIALITE_VERSION = os.environ.get("POLITIQUE_CONFIDENTIALITE_VERSION", "2026-12-v1")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

JWT_ISSUER = "okoktinent-auth"
JWT_ACCESS_TTL_MIN = 15
JWT_REFRESH_TTL_DAYS = 7
INACTIVITY_TIMEOUT_MIN = 30

BOUTIQUE_INTERNAL_URL = os.environ.get("BOUTIQUE_INTERNAL_URL", "http://boutique:8000/internal")
LIVRAISON_INTERNAL_URL = os.environ.get("LIVRAISON_INTERNAL_URL", "http://livraison:8000/internal")

OKOK_REDIS_BROKER = build_redis_client("REDIS_BROKER_URL")
OKOK_REDIS_CACHE = build_redis_client("REDIS_CACHE_URL")

LOGGING = build_logging_config()

# Images (voir okok_common/media.py) : volume Docker dedie, servi directement par Nginx sous /media/profils.
MEDIA_ROOT = os.environ.get("MEDIA_ROOT") or str(BASE_DIR / "media")
MEDIA_URL_PREFIX = "/media/profils"
globals().update(build_https_security_settings())
reload_drf_settings(SPECTACULAR_SETTINGS)
