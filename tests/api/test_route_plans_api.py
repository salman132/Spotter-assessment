from datetime import UTC, datetime

import pytest
from django.test import Client
from django.utils.http import http_date

from apps.route_plans.api import views
from apps.route_plans.api.representation import (
    InMemoryRepresentationStore,
    RoutePlanRenderer,
    RoutePlanRepresentationService,
)
from apps.route_plans.domain.dto import GeocodeResult, GeoPoint, Route
from apps.route_plans.domain.errors import RoutingProviderTimeoutError
from apps.route_plans.services.location_resolver import LocationResolver
from apps.route_plans.services.route_planner import RoutePlannerService
from tests.unit.route_plans.fakes import (
    FakeBoundary,
    FakeGeocoder,
    FakeRouting,
    FakeStations,
    FakeVersions,
    match,
    straight_route,
)

URL = "/api/v1/route-plans/"
CHICAGO = GeoPoint(41.87897, -87.66063)
DENVER = GeoPoint(39.7392, -104.9903)


class Wiring:
    def __init__(self) -> None:
        self.geocoder = FakeGeocoder(
            {"chicago, il": GeocodeResult(CHICAGO, "Chicago, IL, USA", "USA")}
        )
        self.boundary = FakeBoundary(outside=[GeoPoint(-87.6298, 41.87811)])
        self.routing = FakeRouting(straight_route(1004.1, CHICAGO, DENVER))
        self.stations = FakeStations([match(1, 0.1, 3.5), match(2, 0.45, 3.1), match(3, 0.9, 3.3)])
        self.store = InMemoryRepresentationStore()

    def service(self) -> RoutePlanRepresentationService:
        versions = FakeVersions(3)
        planner = RoutePlannerService(
            resolver=LocationResolver(self.geocoder, self.boundary),
            routing=self.routing,
            stations=self.stations,
            versions=versions,
        )
        return RoutePlanRepresentationService(
            planner=planner,
            store=self.store,
            versions=versions,
            renderer=RoutePlanRenderer(),
            clock=lambda: datetime(2026, 12, 7, 10, tzinfo=UTC),
        )


@pytest.fixture
def wiring(monkeypatch: pytest.MonkeyPatch) -> Wiring:
    wiring = Wiring()
    monkeypatch.setattr(views, "build_representation_service", wiring.service)
    return wiring


def test_valid_request_returns_enveloped_plan_with_headers(client: Client, wiring: Wiring) -> None:
    response = client.get(URL, {"start": "Chicago, IL", "finish": "39.7392,-104.9903"})
    body = response.json()
    assert response.status_code == 200
    assert body["success"] is True
    assert body["data"]["start"]["label"] == "Chicago, IL, USA"
    assert body["data"]["summary"]["stops"] >= 1
    assert response["ETag"].startswith('"')
    assert response["Cache-Control"] == "public, max-age=300, must-revalidate"
    assert response["Vary"] == "Accept, Accept-Encoding"
    assert response["X-Resource-Version"] == "3"
    assert response["X-Cache"] == "MISS"
    assert response["Last-Modified"] == http_date(datetime(2026, 12, 7, 10, tzinfo=UTC).timestamp())
    assert "routing;dur=" in response["Server-Timing"]


def test_second_identical_request_is_a_cache_hit(client: Client, wiring: Wiring) -> None:
    params = {"start": "chicago, il", "finish": "39.7392,-104.9903"}
    first = client.get(URL, params)
    second = client.get(URL, params)
    assert second["X-Cache"] == "HIT"
    assert second.content == first.content
    assert len(wiring.routing.calls) == 1


def test_if_none_match_returns_304_with_headers_and_empty_body(
    client: Client, wiring: Wiring
) -> None:
    params = {"start": "chicago, il", "finish": "39.7392,-104.9903"}
    etag = client.get(URL, params)["ETag"]
    response = client.get(URL, params, HTTP_IF_NONE_MATCH=etag)
    assert response.status_code == 304
    assert response.content == b""
    assert response["ETag"] == etag
    assert response["X-Resource-Version"] == "3"
    assert response["X-Request-ID"]


def test_equivalent_place_names_share_one_representation(client: Client, wiring: Wiring) -> None:
    a = client.get(URL, {"start": "  Chicago ,IL ", "finish": "39.7392,-104.9903"})
    b = client.get(URL, {"start": "CHICAGO, il", "finish": "39.73920, -104.99030"})
    assert a["ETag"] == b["ETag"]
    assert b["X-Cache"] == "HIT"


def test_missing_start_returns_422_required(client: Client, wiring: Wiring) -> None:
    response = client.get(URL, {"finish": "39.7392,-104.9903"})
    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"field": "start", "code": "REQUIRED", "message": "This parameter is required."}
    ]


@pytest.mark.parametrize(
    "extra", [{"geometry": "geojson"}, {"_": "1733550000"}, {"v": "1733550000"}]
)
def test_unknown_parameter_returns_422(
    client: Client, wiring: Wiring, extra: dict[str, str]
) -> None:
    response = client.get(URL, {"start": "chicago, il", "finish": "39.7392,-104.9903", **extra})
    (error,) = response.json()["errors"]
    assert response.status_code == 422
    assert error["code"] == "UNKNOWN_PARAMETER"
    assert error["field"] == next(iter(extra))


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"start_fuel_gallons": "51"}, "start_fuel_gallons"),
        ({"corridor_miles": "0.5"}, "corridor_miles"),
        ({"cv": "0"}, "cv"),
        ({"start": "95,10"}, "start"),
        ({"start": "x" * 201}, "start"),
    ],
)
def test_out_of_range_values_return_422(
    client: Client, wiring: Wiring, params: dict[str, str], field: str
) -> None:
    base = {"start": "chicago, il", "finish": "39.7392,-104.9903"}
    response = client.get(URL, {**base, **params})
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == field


def test_reversed_coordinates_are_rejected_with_422(client: Client, wiring: Wiring) -> None:
    response = client.get(URL, {"start": "-87.6298,41.87811", "finish": "39.7392,-104.9903"})
    assert response.status_code == 422
    assert response.json()["code"] == "LOCATION_OUTSIDE_USA"


def test_no_station_in_range_returns_422(client: Client, wiring: Wiring) -> None:
    wiring.stations.matches = []
    response = client.get(URL, {"start": "chicago, il", "finish": "39.7392,-104.9903"})
    assert response.status_code == 422
    assert response.json()["code"] == "NO_FUEL_STATION_IN_RANGE"


def test_routing_timeout_returns_504(
    client: Client, wiring: Wiring, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(start: GeoPoint, finish: GeoPoint) -> Route | None:
        raise RoutingProviderTimeoutError

    monkeypatch.setattr(wiring.routing, "route", slow)
    response = client.get(URL, {"start": "chicago, il", "finish": "39.7392,-104.9903"})
    assert response.status_code == 504
    assert response.json()["code"] == "ROUTING_PROVIDER_TIMEOUT"


def test_missing_trailing_slash_redirects(client: Client, wiring: Wiring) -> None:
    response = client.get("/api/v1/route-plans", {"start": "a", "finish": "b"})
    assert response.status_code == 301
