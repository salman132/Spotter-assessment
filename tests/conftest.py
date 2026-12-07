"""Shared pytest configuration."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest

from apps.core.redis_client import get_redis

TEST_KEY_PREFIX = f"test-{uuid.uuid4().hex[:8]}"


@pytest.fixture(autouse=True)
def _test_urls(settings: Any) -> None:
    settings.ROOT_URLCONF = "tests.urls"


@pytest.fixture(autouse=True)
def _generous_rate_limit(settings: Any) -> None:
    """The suite sends many requests from one IP; rate-limit tests lower this explicitly."""
    settings.RATE_LIMIT_PER_MINUTE = 100_000


@pytest.fixture(autouse=True)
def _isolated_redis_namespace(settings: Any) -> Iterator[None]:
    """Each test run writes under its own key prefix; only those keys are removed (04 §9.5)."""
    settings.CACHE_KEY_PREFIX = TEST_KEY_PREFIX
    yield
    try:
        client = get_redis()
        keys = list(client.scan_iter(match=f"{TEST_KEY_PREFIX}:*", count=500))
        keys += list(client.scan_iter(match=f"lock:{TEST_KEY_PREFIX}:*", count=500))
        if keys:
            client.delete(*keys)
    except Exception:  # noqa: S110  # Redis may be intentionally unavailable in a test
        pass
