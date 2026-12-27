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
SECRET_KEY, ALLOWED_HOSTS = resolve_secret_and_hosts("dev-insecure-boutique-secret-change-in-prod-002")
DEBUG = os.environ.get("DJANGO_DEBUG", "False").lower() == "true"

INSTALLED_APPS = build_installed_apps("shop")
SPECTACULAR_SETTINGS = build_spectacular_settings(
    "OkokTinent — Boutique API",
    "Menus, produits, promotions, panier hybride, commandes, avis et tableaux de bord.",
)

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "okok_common.middleware.CorrelationIdMiddleware",
    "okok_common.audit.AuditEcrituresMiddleware",
    "django.middleware.common.CommonMiddleware",
]

# R21 : journal d'audit des ecritures du personnel (et des appels internes listes ci-dessous).
AUDIT_MODEL = "shop.JournalAudit"
AUDIT_INTERNES = []

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES = build_database_config("schema_boutique", BASE_DIR)
REST_FRAMEWORK = build_base_drf_settings()

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Douala"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
JWT_ISSUER = "okoktinent-auth"

AUTH_INTERNAL_URL = os.environ.get("AUTH_INTERNAL_URL", "http://auth:8000/internal")
# Adresse publique du site (ex. https://okoktinent.cm) : sert au lien de suivi envoye au client. Vide : pas de lien.
FRONTEND_BASE_URL = os.environ.get("FRONTEND_BASE_URL", "")
LIVRAISON_INTERNAL_URL = os.environ.get("LIVRAISON_INTERNAL_URL", "http://livraison:8000/internal")
PAIEMENT_INTERNAL_URL = os.environ.get("PAIEMENT_INTERNAL_URL", "http://paiement:8000/internal")
ORDER_WINDOW_ENABLED = os.environ.get("ORDER_WINDOW_ENABLED", "false").lower() == "true"
OKOK_REDIS_BROKER = build_redis_client("REDIS_BROKER_URL")
OKOK_REDIS_CACHE = build_redis_client("REDIS_CACHE_URL")
LOGGING = build_logging_config()

# Images (voir okok_common/media.py) : volume Docker dedie, servi directement par Nginx sous /media/produits.
MEDIA_ROOT = os.environ.get("MEDIA_ROOT") or str(BASE_DIR / "media")
MEDIA_URL_PREFIX = "/media/produits"
# Microservice IA (cellule IA, heberge hors de notre reseau). Voir shop/ia.py.
OKOK_IA_BASE_URL = os.environ.get("OKOK_IA_BASE_URL", "https://okok-ia-kjab.onrender.com").rstrip("/")
IA_TIMEOUT_SEC = float(os.environ.get("IA_TIMEOUT_SEC", "1.5"))
# Jeton que NOUS presentons a l'IA (historique client, evenements). Fourni par la cellule IA.
# Vide : pas d'envoi d'evenements, recommandations non personnalisees.
AI_SERVICE_TOKEN = os.environ.get("AI_SERVICE_TOKEN", "")
# Jeton que l'IA presente pour lire GET /api/v1/ia/catalogue. Vide : catalogue ferme.
IA_CATALOGUE_TOKEN = os.environ.get("IA_CATALOGUE_TOKEN", "")
globals().update(build_https_security_settings())
reload_drf_settings(SPECTACULAR_SETTINGS)

# R37 / R38 : bornes anti-abus (quantites, panier, commandes non payees, commandes par IP sur 15 min).
QUANTITE_MAX_PAR_ARTICLE = int(os.environ.get("QUANTITE_MAX_PAR_ARTICLE", "20"))
PANIER_LIGNES_MAX = int(os.environ.get("PANIER_LIGNES_MAX", "30"))
COMMANDES_EN_ATTENTE_MAX = int(os.environ.get("COMMANDES_EN_ATTENTE_MAX", "3"))
COMMANDES_PAR_IP_MAX_15MIN = int(os.environ.get("COMMANDES_PAR_IP_MAX_15MIN", "10"))
