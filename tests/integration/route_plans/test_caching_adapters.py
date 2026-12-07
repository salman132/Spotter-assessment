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


def test_waiter_computes_promptly_when_the_holder_fails() -> None:
    flight = SingleFlight(guard(), poll_s=0.01, wait_s=2.0)
    key = f"{settings.CACHE_KEY_PREFIX}:v1:test:1:public:failing"
    holder_started = threading.Event()
    results: list[str] = []

    def failing() -> str:
        holder_started.set()
        time.sleep(0.05)
        raise RuntimeError("provider down")

    def holder() -> None:
        with pytest.raises(RuntimeError):
            flight.run(key, read=lambda: None, compute=failing)

    thread = threading.Thread(target=holder)
    thread.start()
    holder_started.wait()
    started = time.monotonic()
    results.append(flight.run(key, read=lambda: None, compute=lambda: "computed"))
    thread.join()
    assert results == ["computed"]
    assert time.monotonic() - started < 1.0  # well below the 2 s wait it used to take


def test_waiter_times_out_and_computes_itself() -> None:
    flight = SingleFlight(guard(), poll_s=0.01, wait_s=0.1)
    key = f"{settings.CACHE_KEY_PREFIX}:v1:test:1:public:stuck"
    get_redis().set(f"lock:{key}", "someone-else", px=5000)
    assert flight.run(key, read=lambda: None, compute=lambda: "mine") == "mine"
    assert get_redis().get(f"lock:{key}") == b"someone-else"  # never deletes another owner's lock


def test_corrupt_cached_route_is_treated_as_a_miss_and_replaced() -> None:
    routing = FakeRouting(straight_route(10, CHICAGO, DENVER))
    cached = CachingRoutingProvider(routing, guard(), SingleFlight(guard()))
    cached.route(CHICAGO, DENVER)
    (key,) = prefixed_keys()
    get_redis().set(key, b"{not json", ex=60)
    assert cached.route(CHICAGO, DENVER) is not None
    assert len(routing.calls) == 2
    assert cached.route(CHICAGO, DENVER) is not None
    assert len(routing.calls) == 2  # the corrupt entry was overwritten


def test_corrupt_representation_is_a_miss() -> None:
    store = CachingRepresentationStore(guard())
    key = f"{settings.CACHE_KEY_PREFIX}:v1:route-plans:1:public:corrupt"
    get_redis().hset(key, mapping={"body": b"{}"})  # missing etag and last_modified
    get_redis().expire(key, 60)
    assert store.get(key) is None


def test_wrong_type_errors_do_not_open_the_breaker() -> None:
    breaker = CircuitBreaker(3, 15.0)
    store = CachingRepresentationStore(CacheGuard(breaker))
    key = f"{settings.CACHE_KEY_PREFIX}:v1:route-plans:1:public:wrongtype"
    get_redis().set(key, "a string, not a hash", ex=60)
    for _ in range(5):
        assert store.get(key) is None
    assert breaker.state == "closed"


def test_unexpected_exception_during_trial_does_not_disable_the_cache() -> None:
    now = [0.0]
    breaker = CircuitBreaker(1, 15.0, clock=lambda: now[0])
    breaker.record_failure()
    now[0] = 16.0
    cache_guard = CacheGuard(breaker)
    with pytest.raises(ZeroDivisionError):
        cache_guard.run("x", lambda r: 1 / 0)
    now[0] = 32.0
    assert breaker.allow()


def test_polling_reads_are_not_counted_as_misses() -> None:
    from apps.core.cache import CACHE_EVENTS

    store = CachingRepresentationStore(guard())
    key = f"{settings.CACHE_KEY_PREFIX}:v1:route-plans:1:public:counting"
    misses = CACHE_EVENTS.labels("route-plans", "miss")
    before = misses._value.get()
    store.get(key)
    for _ in range(5):
        store.peek(key)
    assert misses._value.get() - before == 1


def test_representation_key_includes_the_representation_version(settings: Any) -> None:
    from apps.route_plans.api.representation import request_key
    from tests.unit.route_plans.plans import QUERY

    before = request_key(QUERY, 1)
    settings.REPRESENTATION_VERSION = 2
    assert request_key(QUERY, 1) != before


def test_waiter_returns_the_value_written_just_before_the_lock_was_released() -> None:
    # Race: the waiter reads (nothing yet), the holder writes and releases, then the waiter
    # sees no lock. It must re-read and return the value instead of computing again.
    flight = SingleFlight(guard(), poll_s=0.001, wait_s=1.0)
    key = f"{settings.CACHE_KEY_PREFIX}:v1:test:1:public:race"
    lock = f"lock:{key}"
    get_redis().set(lock, "holder", px=5000)
    reads: list[int] = []

    def read() -> str | None:
        reads.append(1)
        if len(reads) == 1:
            get_redis().delete(lock)  # the holder finishes right after this read
            return None
        return "value"

    computed: list[int] = []

    def compute() -> str:
        computed.append(1)
        return "again"

    assert flight.run(key, read=read, compute=compute) == "value"
    assert computed == []
