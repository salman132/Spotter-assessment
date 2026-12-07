import random
import re

import pytest

from apps.core.cache import cache_key, jittered_ttl


def test_key_format_and_hash_length(settings: object) -> None:
    settings.CACHE_KEY_PREFIX = "route-planner"  # type: ignore[attr-defined]
    key = cache_key("route-plans", 7, [("start", "a"), ("finish", "b")])
    assert re.fullmatch(r"route-planner:v1:route-plans:7:public:[0-9a-f]{32}", key)


def test_key_depends_on_field_values_and_version() -> None:
    base = cache_key("routes", 1, [("start", "a")])
    assert base != cache_key("routes", 1, [("start", "b")])
    assert base != cache_key("routes", 2, [("start", "a")])
    assert base == cache_key("routes", 1, [("start", "a")])


@pytest.mark.parametrize("seconds", [60, 3600, 86400])
def test_ttl_has_jitter_within_ten_percent(seconds: int) -> None:
    rng = random.Random(1)
    values = [jittered_ttl(seconds, rng) for _ in range(500)]
    assert min(values) >= int(seconds * 0.9)
    assert max(values) <= int(seconds * 1.1) + 1
    assert len(set(values)) > 10


def test_ttl_is_never_below_one_second() -> None:
    assert jittered_ttl(1, random.Random(3)) >= 1
