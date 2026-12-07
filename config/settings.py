"""Settings for the route planner.

Every value comes from the environment, with safe defaults for local development.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def env_bool(name: str, default: bool) -> bool:
    return env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


SERVICE_NAME = "route-planner"
ENVIRONMENT = env("ENVIRONMENT", "development")
DEBUG = ENVIRONMENT == "development"

DEVELOPMENT_SECRET_KEY = "development-only-secret-key-change-me"  # noqa: S105  # dev only
SECRET_KEY = env("DJANGO_SECRET_KEY", DEVELOPMENT_SECRET_KEY)
if ENVIRONMENT == "production" and SECRET_KEY == DEVELOPMENT_SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in production.")
ALLOWED_HOSTS = [host.strip() for host in env("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "django_prometheus",
    "apps.core",
    "apps.fuel_stations",
    "apps.route_plans",
]

MIDDLEWARE = [
    "django_prometheus.middleware.PrometheusBeforeMiddleware",
    "apps.core.middleware.CorrelationMiddleware",
    "apps.core.middleware.RequestRecordMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "apps.core.ratelimit.RateLimitMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django_prometheus.middleware.PrometheusAfterMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "NAME": env("POSTGRES_DB", "route_planner"),
        "USER": env("POSTGRES_USER", "route_planner"),
        "PASSWORD": env("POSTGRES_PASSWORD", "route_planner"),
        "OPTIONS": {
            "pool": True,
            "connect_timeout": 3,
            "options": "-c statement_timeout=2000 -c jit=off",
        },
    }
}

REDIS_URL = env("REDIS_URL", "redis://:route_planner@localhost:6379/0")
# Every Redis key starts with this prefix (04 §1.3); tests use a unique prefix per run.
CACHE_KEY_PREFIX = env("CACHE_KEY_PREFIX", SERVICE_NAME)

ORS_API_KEY = env("ORS_API_KEY", "")
ORS_BASE_URL = env("ORS_BASE_URL", "https://api.heigit.org")
ORS_PROFILE = env("ORS_PROFILE", "driving-hgv")
CENSUS_ALLOWED_HOSTS = ("www2.census.gov",)

# Debug traces are for development and staging only (01 §12.2); production forces them off.
DEBUG_TRACE_ENABLED = env_bool("DEBUG_TRACE_ENABLED", default=DEBUG) and ENVIRONMENT != "production"
RATE_LIMIT_PER_MINUTE = int(env("RATE_LIMIT_PER_MINUTE", "60"))

# Integer versions that are part of cache keys (docs/standards/04-caching.md §4.3).
ALGORITHM_VERSION = 1
VEHICLE_CONFIG_VERSION = 1
GEOCODER_CACHE_VERSION = 1
ROUTING_CACHE_VERSION = 1
# Bump whenever the response body format changes, so cached bodies from an older format
# become unreachable after a deploy (the Redis volume is persistent).
REPRESENTATION_VERSION = 1

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DATA_UPLOAD_MAX_MEMORY_SIZE = 2048

SPECTACULAR_SETTINGS = {
    "OAS_VERSION": "3.1.0",
    "TITLE": "Fuel Route Planner API",
    "DESCRIPTION": "Plans US truck routes with cost-optimal fuel stops.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": False,
    "ENUM_NAME_OVERRIDES": {
        "ErrorCodeEnum": "apps.core.errors.ErrorCode",
        "FieldErrorCodeEnum": "apps.core.errors.FieldErrorCode",
    },
}

SECURE_REFERRER_POLICY = "no-referrer"
SECURE_CONTENT_TYPE_NOSNIFF = True

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["apps.core.renderers.JsonRenderer"],
    "DEFAULT_PARSER_CLASSES": [],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_METADATA_CLASS": None,
    "EXCEPTION_HANDLER": "apps.core.exception_handler.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "apps.core.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {
        "route_planner.request": {"level": "INFO"},
        "django.request": {"level": "ERROR"},
        # httpx logs full request URLs at INFO; geocoding URLs contain place names (01 §6.5).
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}
