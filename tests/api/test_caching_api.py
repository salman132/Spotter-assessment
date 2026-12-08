from datetime import UTC, datetime
from typing import Any

import pytest
import redis
from django.test import Client

from apps.core.cache import CacheGuard, SingleFlight
from apps.core.resilience import CircuitBreaker
from apps.route_plans.api import views
from apps.route_plans.api.representation import RoutePlanRenderer, RoutePlanRepresentationService
from apps.route_plans.infrastructure.caching import (
    CachingGeocodingProvider,
    CachingRepresentationStore,
    CachingRoutingProvider,
)
from apps.route_plans.services.location_resolver import LocationResolver
from apps.route_plans.services.route_planner import RoutePlannerService
from tests.api.wiring import URL, Wiring
from tests.unit.route_plans.fakes import EXECUTOR, FakeVersions

pytestmark = pytest.mark.integration

PARAMS = {"start": "chicago, il", "finish": "39.7392,-104.9903"}


def broken_redis() -> redis.Redis:
    raise redis.ConnectionError("down")


class CachedWiring(Wiring):
    def __init__(self, client_factory: Any = None) -> None:
        super().__init__()
        self.versions = FakeVersions(3)
        kwargs = {"client_factory": client_factory} if client_factory else {}
        self.guard = CacheGuard(CircuitBreaker(3, 15.0), **kwargs)
        self.flight = SingleFlight(self.guard)
        self.built: RoutePlanRepresentationService | None = None

    def service(self) -> RoutePlanRepresentationService:
        if self.built is None:
            planner = RoutePlannerService(
                resolver=LocationResolver(
                    CachingGeocodingProvider(self.geocoder, self.guard), self.boundary, EXECUTOR
                ),
                routing=CachingRoutingProvider(self.routing, self.guard, self.flight),
                stations=self.stations,
                versions=self.versions,
            )
            self.built = RoutePlanRepresentationService(
                planner=planner,
                store=CachingRepresentationStore(self.guard),
                versions=self.versions,
                renderer=RoutePlanRenderer(),
                clock=lambda: datetime(2026, 12, 7, 10, tzinfo=UTC),
                coalescer=self.flight,
            )
        return self.built


@pytest.fixture
def cached(monkeypatch: pytest.MonkeyPatch) -> CachedWiring:
    wiring = CachedWiring()
    monkeypatch.setattr(views, "build_representation_service", wiring.service)
    return wiring


def test_second_identical_request_does_not_reach_providers_or_the_database(
    client: Client, cached: CachedWiring
) -> None:
    first = client.get(URL, PARAMS)
    calls = (len(cached.geocoder.calls), len(cached.routing.calls), len(cached.stations.calls))
    second = client.get(URL, PARAMS)
    assert first["X-Cache"] == "MISS"
    assert second["X-Cache"] == "HIT"
    assert second.content == first.content
    assert (
        len(cached.geocoder.calls),
        len(cached.routing.calls),
        len(cached.stations.calls),
    ) == calls


def test_dataset_import_makes_the_previous_representation_unreachable(
    client: Client, cached: CachedWiring
) -> None:
    first = client.get(URL, PARAMS)
    cached.versions.version = 4
    second = client.get(URL, PARAMS)
    assert second["X-Cache"] == "MISS"
    assert second["X-Resource-Version"] == "4"
    assert second["ETag"] != first["ETag"]


def test_redis_down_degrades_to_bypass_with_an_identical_body(
    client: Client, cached: CachedWiring, monkeypatch: pytest.MonkeyPatch
) -> None:
    healthy = client.get(URL, PARAMS)
    down = CachedWiring(client_factory=broken_redis)
    monkeypatch.setattr(views, "build_representation_service", down.service)
    bypassed = client.get(URL, PARAMS)
    assert bypassed.status_code == 200
    assert bypassed["X-Cache"] == "BYPASS"
    assert bypassed.content == healthy.content


def test_volatile_inputs_do_not_change_key_or_etag(client: Client, cached: CachedWiring) -> None:
    first = client.get(
        URL,
        PARAMS,
        HTTP_X_REQUEST_ID="one",
        HTTP_TRACEPARENT="00-" + "a" * 32 + "-" + "b" * 16 + "-01",
    )
    second = client.get(URL, {**PARAMS, "cv": "7"}, HTTP_X_REQUEST_ID="two")
    assert second["X-Cache"] == "HIT"
    assert second["ETag"] == first["ETag"]
    revalidated = client.get(
        URL, PARAMS, HTTP_IF_NONE_MATCH=first["ETag"], HTTP_X_REQUEST_ID="three"
    )
    assert revalidated.status_code == 304


def test_cache_outcome_reaches_server_timing(client: Client, cached: CachedWiring) -> None:
    client.get(URL, PARAMS)
    assert "cache;dur=" in client.get(URL, PARAMS)["Server-Timing"]
