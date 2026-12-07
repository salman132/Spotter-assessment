import threading
import time
from datetime import UTC, datetime
from typing import Any

import pytest
import redis
from django.conf import settings

from apps.core.cache import CacheGuard, CacheUnavailableError, SingleFlight
from apps.core.redis_client import get_redis
from apps.core.resilience import CircuitBreaker
from apps.route_plans.api.representation import Representation
from apps.route_plans.domain.dto import GeocodeResult, GeoPoint
from apps.route_plans.infrastructure.caching import (
    CachingGeocodingProvider,
    CachingRepresentationStore,
    CachingRoutingProvider,
)
from tests.unit.route_plans.fakes import FakeGeocoder, FakeRouting, straight_route

pytestmark = pytest.mark.integration

CHICAGO, DENVER = GeoPoint(41.87897, -87.66063), GeoPoint(39.7392, -104.9903)


def guard(**kwargs: Any) -> CacheGuard:
    return CacheGuard(CircuitBreaker(3, 15.0), **kwargs)


def broken_redis() -> redis.Redis:
    raise redis.ConnectionError("down")


def prefixed_keys() -> list[bytes]:
    return list(get_redis().scan_iter(match=f"{settings.CACHE_KEY_PREFIX}:*", count=500))


def test_geocode_result_is_cached() -> None:
    inner = FakeGeocoder({"chicago, il": GeocodeResult(CHICAGO, "Chicago, IL, USA", "USA", "IL")})
    cached = CachingGeocodingProvider(inner, guard())
    first = cached.geocode("chicago, il")
    second = cached.geocode("chicago, il")
    assert first == second == GeocodeResult(CHICAGO, "Chicago, IL, USA", "USA", "IL")
    assert inner.calls == ["chicago, il"]


def test_negative_geocode_is_cached_briefly_and_superseded_by_a_version_bump(settings: Any) -> None:
    inner = FakeGeocoder()
    cached = CachingGeocodingProvider(inner, guard())
    assert cached.geocode("qwzxqv") is None
    assert cached.geocode("qwzxqv") is None
    assert inner.calls == ["qwzxqv"]
    (key,) = prefixed_keys()
    assert 0 < get_redis().ttl(key) <= 66
    settings.GEOCODER_CACHE_VERSION = 2
    cached.geocode("qwzxqv")
    assert inner.calls == ["qwzxqv", "qwzxqv"]


def test_route_and_no_route_are_cached() -> None:
    routing = FakeRouting(straight_route(1004.1, CHICAGO, DENVER))
    cached = CachingRoutingProvider(routing, guard(), SingleFlight(guard()))
    assert cached.route(CHICAGO, DENVER) == cached.route(CHICAGO, DENVER)
    assert len(routing.calls) == 1
    none_routing = FakeRouting(None)
    no_route = CachingRoutingProvider(none_routing, guard(), SingleFlight(guard()))
    assert no_route.route(DENVER, CHICAGO) is None
    assert no_route.route(DENVER, CHICAGO) is None
    assert len(none_routing.calls) == 1


def test_every_cache_entry_has_a_ttl() -> None:
    CachingGeocodingProvider(FakeGeocoder(), guard()).geocode("x")
    CachingRoutingProvider(
        FakeRouting(straight_route(10, CHICAGO, DENVER)), guard(), SingleFlight(guard())
    ).route(CHICAGO, DENVER)
    store = CachingRepresentationStore(guard())
    store.put(
        f"{settings.CACHE_KEY_PREFIX}:v1:route-plans:1:public:abc",
        Representation(b"{}", '"e"', datetime(2026, 12, 7, tzinfo=UTC)),
    )
    keys = prefixed_keys()
    assert len(keys) == 3
    assert all(get_redis().ttl(key) > 0 for key in keys)


def test_representation_store_round_trip() -> None:
    store = CachingRepresentationStore(guard())
    key = f"{settings.CACHE_KEY_PREFIX}:v1:route-plans:1:public:roundtrip"
    value = Representation(b'{"a":1}', '"etag"', datetime(2026, 12, 7, 10, tzinfo=UTC))
    assert store.get(key) is None
    store.put(key, value)
    assert store.get(key) == value


def test_redis_down_bypasses_adapters_but_still_answers() -> None:
    inner = FakeGeocoder({"chicago, il": GeocodeResult(CHICAGO, "Chicago, IL, USA", "USA", "IL")})
    assert (
        CachingGeocodingProvider(inner, guard(client_factory=broken_redis)).geocode("chicago, il")
        is not None
    )
    routing = FakeRouting(straight_route(10, CHICAGO, DENVER))
    down = guard(client_factory=broken_redis)
    assert (
        CachingRoutingProvider(routing, down, SingleFlight(down)).route(CHICAGO, DENVER) is not None
    )
    with pytest.raises(CacheUnavailableError):
        CachingRepresentationStore(guard(client_factory=broken_redis)).get("k")


def test_single_flight_computes_once_for_concurrent_callers() -> None:
    flight = SingleFlight(guard(), poll_s=0.01)
    key = f"{settings.CACHE_KEY_PREFIX}:v1:test:1:public:flight"
    computed: list[int] = []
    results: list[str] = []
    store: dict[str, str] = {}

    def compute() -> str:
        computed.append(1)
        time.sleep(0.2)
        store[key] = "value"
        return "value"

    def worker() -> None:
        results.append(flight.run(key, read=lambda: store.get(key), compute=compute))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert computed == [1]
    assert results == ["value"] * 4
