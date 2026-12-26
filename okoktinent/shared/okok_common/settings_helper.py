"""Common Django settings helpers, PostgreSQL schema routing, logging, and health endpoints."""
from __future__ import annotations

import os
from typing import Any

from django.core.exceptions import ImproperlyConfigured
from django.db import connections
from django.http import JsonResponse


def reload_drf_settings(spectacular_settings_dict: dict[str, Any] | None = None) -> None:
    """Force DRF api_settings to re-read Django REST_FRAMEWORK after module load.

    Workaround for DRF's api_settings lazily caching an empty user_settings when
    accessed during Django setup before the service settings module finishes
    executing. Call once at the end of config/settings.py.
    """
    from rest_framework.settings import api_settings
    if hasattr(api_settings, "_user_settings"):
        delattr(api_settings, "_user_settings")
    try:
        from drf_spectacular.settings import spectacular_settings
    except ImportError:
        return
    spectacular_settings.reload()
    # APISettings.reload() relit 'REST_FRAMEWORK' : on reinjecte explicitement SPECTACULAR_SETTINGS.
    if spectacular_settings_dict is not None:
        spectacular_settings._user_settings = spectacular_settings_dict


def build_base_drf_settings(extra_auth: list[str] | None = None) -> dict[str, Any]:
    auth_classes = ["okok_common.auth.RS256JWTAuthentication"]
    if extra_auth:
        auth_classes.extend(extra_auth)
    cfg: dict[str, Any] = {
        "DEFAULT_AUTHENTICATION_CLASSES": auth_classes,
        # R06 : refus par defaut. Chaque vue declare explicitement qui peut l'appeler (permission_classes).
        "DEFAULT_PERMISSION_CLASSES": ["okok_common.permissions.RefusParDefaut"],
        "EXCEPTION_HANDLER": "okok_common.exceptions.rfc7807_exception_handler",
        "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
        "UNAUTHENTICATED_USER": None,
        "UNAUTHENTICATED_TOKEN": None,
    }
    import importlib.util

    if importlib.util.find_spec("drf_spectacular") is not None:
        cfg["DEFAULT_SCHEMA_CLASS"] = "drf_spectacular.openapi.AutoSchema"
    return cfg


def build_https_security_settings() -> dict[str, Any]:
    """Return HTTPS proxy, HSTS, and secure cookie settings when HTTPS_ENABLED=true."""
    if os.environ.get("HTTPS_ENABLED", "false").lower() != "true":
        return {}
    return {
        "SECURE_PROXY_SSL_HEADER": ("HTTP_X_FORWARDED_PROTO", "https"),
        "SECURE_HSTS_SECONDS": 31536000,
        "SECURE_HSTS_INCLUDE_SUBDOMAINS": True,
        "SECURE_CONTENT_TYPE_NOSNIFF": True,
        "X_FRAME_OPTIONS": "DENY",
        "SESSION_COOKIE_SECURE": True,
        "CSRF_COOKIE_SECURE": True,
    }


def resolve_secret_and_hosts(default_dev_secret: str) -> tuple[str, list[str]]:
    """Enforce explicit SECRET_KEY and ALLOWED_HOSTS in production while staying ergonomic locally."""
    env = os.environ.get("DJANGO_ENV", "development").lower()
    secret = os.environ.get("DJANGO_SECRET_KEY", "")
    hosts_raw = os.environ.get("DJANGO_ALLOWED_HOSTS", "")
    if env == "production":
        if not secret or secret.startswith("dev-insecure"):
            raise ImproperlyConfigured("DJANGO_SECRET_KEY sécurisée requise en production.")
        if not hosts_raw or "*" in hosts_raw:
            raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS explicite (sans '*') requis en production.")
    return (
        secret or default_dev_secret,
        [h.strip() for h in (hosts_raw or "localhost,127.0.0.1,*").split(",") if h.strip()],
    )


def build_logging_config() -> dict[str, Any]:
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {
            "pii_redaction": {"()": "okok_common.middleware.PIIRedactionFilter"},
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "filters": ["pii_redaction"],
            }
        },
        "root": {"handlers": ["console"], "level": "INFO"},
    }


def build_database_config(default_schema: str, base_dir: Any) -> dict[str, Any]:
    """Use isolated PostgreSQL schema when POSTGRES_HOST is set, else isolated SQLite for unit tests."""
    pg_host = os.environ.get("POSTGRES_HOST", "")
    if pg_host and os.environ.get("USE_SQLITE_FOR_TESTS", "0") != "1":
        schema = os.environ.get("DB_SCHEMA", default_schema)
        return {
            "default": {
                "ENGINE": "django.db.backends.postgresql",
                "NAME": os.environ.get("POSTGRES_DB", "okoktinent"),
                "USER": os.environ.get("POSTGRES_USER", "postgres"),
                "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
                "HOST": pg_host,
                "PORT": os.environ.get("POSTGRES_PORT", "5432"),
                "OPTIONS": {
                    "options": f"-c search_path={schema},public",
                },
                "CONN_MAX_AGE": 60,
            }
        }
    return {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": base_dir / "db_test.sqlite3" if os.environ.get("DJANGO_ENV") != "test" else ":memory:",
        }
    }


def build_redis_client(env_var: str):
    url = os.environ.get(env_var, "")
    if not url:
        return None
    try:
        import redis

        return redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=1.5, socket_timeout=1.5)
    except Exception:
        return None


def health_live(_request):
    return JsonResponse({"status": "alive"})


def health_ready(_request):
    try:
        connections["default"].ensure_connection()
        return JsonResponse({"status": "ready"})
    except Exception as exc:
        return JsonResponse({"status": "not_ready", "error": str(exc)}, status=503)
