from typing import Any

import pytest
import redis
from django.test import Client

from tests.api.wiring import URL, Wiring

pytestmark = pytest.mark.integration
PARAMS = {"start": "chicago, il", "finish": "39.7392,-104.9903"}
FROZEN_NOW = 1_795_999_990.0  # 10 s into a window, so a test can never straddle two windows


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("apps.core.ratelimit.time.time", lambda: FROZEN_NOW)


def test_requests_over_the_limit_get_429_with_headers(
    client: Client, wiring: Wiring, settings: Any
) -> None:
    settings.RATE_LIMIT_PER_MINUTE = 2
    first = client.get(URL, PARAMS)
    second = client.get(URL, PARAMS)
    third = client.get(URL, PARAMS)
    assert first["RateLimit-Limit"] == "2"
    assert first["RateLimit-Remaining"] == "1"
    assert second["RateLimit-Remaining"] == "0"
    assert third.status_code == 429
    body = third.json()
    assert body["code"] == "RATE_LIMIT_EXCEEDED"
    assert "errors" not in body
    assert int(third["Retry-After"]) == 50
    assert int(third["RateLimit-Reset"]) > 0
    assert third["X-Request-ID"]


@pytest.mark.parametrize("path", ["/live", "/ready", "/health", "/metrics"])
def test_operational_endpoints_are_exempt(client: Client, settings: Any, path: str) -> None:
    settings.RATE_LIMIT_PER_MINUTE = 1
    for _ in range(3):
        response = client.get(path)
        assert response.status_code != 429
        assert "RateLimit-Limit" not in response


def test_rate_limiter_fails_closed_when_redis_is_down(
    client: Client, wiring: Wiring, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> redis.Redis:
        raise redis.ConnectionError("down")

    monkeypatch.setattr("apps.core.ratelimit.get_redis", broken)
    response = client.get(URL, PARAMS)
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


def test_rate_limited_responses_carry_security_headers(
    client: Client, wiring: Wiring, settings: Any
) -> None:
    settings.RATE_LIMIT_PER_MINUTE = 1
    client.get(URL, PARAMS)
    limited = client.get(URL, PARAMS)
    assert limited.status_code == 429
    assert limited["X-Content-Type-Options"] == "nosniff"
    assert limited["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
