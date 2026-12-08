from datetime import UTC, datetime

import pytest
from django.test import Client
from django.utils.http import http_date

from apps.route_plans.domain.dto import GeoPoint, Route
from apps.route_plans.domain.errors import RoutingProviderTimeoutError
from tests.api.wiring import URL, Wiring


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


def test_include_stations_is_opt_in_with_its_own_cache_entry(
    client: Client, wiring: Wiring
) -> None:
    base = {"start": "chicago, il", "finish": "39.7392,-104.9903"}
    plain = client.get(URL, base)
    wide = client.get(URL, {**base, "include": "stations"})
    assert wide.status_code == 200
    assert wide["X-Cache"] == "MISS"
    assert wide["ETag"] != plain["ETag"]
    assert wide.json()["links"]["self"].endswith("&include=stations")
    assert "include" not in plain.json()["links"]["self"]


def test_include_rejects_unknown_values(client: Client, wiring: Wiring) -> None:
    base = {"start": "chicago, il", "finish": "39.7392,-104.9903"}
    response = client.get(URL, {**base, "include": "everything"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "include"
