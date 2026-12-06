"""Liveness, readiness and health endpoints (02 §11)."""

import logging
from collections.abc import Callable

from django.db import connection
from django.http import HttpRequest, HttpResponse

from apps.core.context import current_request_id
from apps.core.envelope import dumps, error_body, success_body
from apps.core.errors import HTTP_STATUS, ErrorCode
from apps.core.redis_client import get_redis
from apps.core.views import allow_methods

logger = logging.getLogger(__name__)

REQUIRED_EVICTION_POLICY = "volatile-lru"
OK = "ok"
UNAVAILABLE = "unavailable"
MISCONFIGURED = "misconfigured"

ReadinessCheck = Callable[[], str]
_extra_checks: dict[str, ReadinessCheck] = {}


def register_readiness_check(name: str, check: ReadinessCheck) -> None:
    _extra_checks[name] = check


def _database() -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return OK


def _redis() -> str:
    get_redis().ping()
    return OK


def _eviction_policy() -> str:
    policy = get_redis().info("memory").get("maxmemory_policy")
    return OK if policy == REQUIRED_EVICTION_POLICY else MISCONFIGURED


def run_checks() -> dict[str, str]:
    checks: dict[str, ReadinessCheck] = {
        "database": _database,
        "redis": _redis,
        "redis_eviction_policy": _eviction_policy,
        **_extra_checks,
    }
    results: dict[str, str] = {}
    for name, check in checks.items():
        try:
            results[name] = check()
        except Exception as exc:  # any failure is reported as unavailable, never raised
            logger.warning("Readiness check %s failed: %s", name, type(exc).__name__)
            results[name] = UNAVAILABLE
    return results


def _json(body: dict[str, object], status: int = 200) -> HttpResponse:
    response = HttpResponse(dumps(body), status=status, content_type="application/json")
    response["Cache-Control"] = "no-store"
    return response


@allow_methods("GET", "HEAD")
def live(request: HttpRequest) -> HttpResponse:
    return _json(success_body("Service is live.", {"status": "live"}, {}, {}))


@allow_methods("GET", "HEAD")
def ready(request: HttpRequest) -> HttpResponse:
    checks = run_checks()
    if all(result == OK for result in checks.values()):
        return _json(
            success_body("Service is ready.", {"status": "ready", "checks": checks}, {}, {})
        )
    failing = ", ".join(name for name, result in checks.items() if result != OK)
    code = ErrorCode.SERVICE_UNAVAILABLE
    body = error_body(code, f"Service is not ready: {failing}.", current_request_id())
    return _json(body, HTTP_STATUS[code])


@allow_methods("GET", "HEAD")
def health(request: HttpRequest) -> HttpResponse:
    checks = run_checks()
    status = "ok" if all(result == OK for result in checks.values()) else "degraded"
    return _json(success_body("Health report.", {"status": status, "checks": checks}, {}, {}))
