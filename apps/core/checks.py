"""System checks that make misconfiguration fail at startup (01 §6.1.4)."""

from collections.abc import Sequence
from typing import Any

from django.apps import AppConfig
from django.conf import settings
from django.core import checks
from django.core.exceptions import ImproperlyConfigured

from apps.core.logging import ensure_request_record_logger


@checks.register()
def request_record_logger_check(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[checks.CheckMessage]:
    try:
        ensure_request_record_logger()
    except ImproperlyConfigured as exc:
        return [checks.Error(str(exc), id="core.E001")]
    return []


@checks.register()
def routing_key_check(
    app_configs: Sequence[AppConfig] | None, **kwargs: Any
) -> list[checks.CheckMessage]:
    """Without a key the hosted provider answers 401 and every route plan fails with 502."""
    uses_hosted_provider = (
        "openrouteservice" in settings.ORS_BASE_URL or "heigit" in settings.ORS_BASE_URL
    )
    if uses_hosted_provider and not settings.ORS_API_KEY:
        return [
            checks.Warning(
                "ORS_API_KEY is not set: route plans will fail with ROUTING_PROVIDER_ERROR (502).",
                hint="Set ORS_API_KEY in .env (free key, see README), or run the offline stub.",
                id="core.W001",
            )
        ]
    return []
