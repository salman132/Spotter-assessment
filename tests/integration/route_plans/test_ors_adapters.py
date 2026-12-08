from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import respx

from apps.core.http import KEEPALIVE_EXPIRY_S, OutboundHostNotAllowedError, build_http_client
from apps.core.resilience import CircuitBreaker
from apps.route_plans.domain.dto import GeoPoint
from apps.route_plans.domain.errors import (
    RoutingProviderError,
    RoutingProviderTimeoutError,
    RoutingProviderUnavailableError,
)
from apps.route_plans.infrastructure.ors import OrsGeocodingProvider, OrsRoutingProvider

BASE = "https://api.heigit.org"
DIRECTIONS = f"{BASE}/openrouteservice/v2/directions/driving-hgv"
GEOCODE = f"{BASE}/pelias/v1/search"
CHICAGO, MILWAUKEE = GeoPoint(41.8781, -87.6298), GeoPoint(43.0389, -87.9065)
ROUTE_OK: dict[str, Any] = {
    "routes": [
        {
            "summary": {"distance": 143683.9, "duration": 6541.6},
            "bbox": [-87.954041, 41.875632, -87.629742, 43.038896],
            "geometry": "cir~F`ezuOtBARAdBA@",
        }
    ]
}


def make_routing(
    breaker: CircuitBreaker | None = None, sleeps: list[float] | None = None
) -> OrsRoutingProvider:
    return OrsRoutingProvider(
        client=build_http_client(allowed_hosts={"api.heigit.org"}),
        api_key="test-key",
        base_url=BASE,
        profile="driving-hgv",
        breaker=breaker or CircuitBreaker(failure_threshold=5, reset_after_s=30.0),
        sleep=(sleeps.append if sleeps is not None else lambda _: None),
    )


def make_geocoder() -> OrsGeocodingProvider:
    return OrsGeocodingProvider(
        client=build_http_client(allowed_hosts={"api.heigit.org"}),
        api_key="test-key",
        base_url=BASE,
        breaker=CircuitBreaker(failure_threshold=5, reset_after_s=30.0),
        sleep=lambda _: None,
    )


@respx.mock
def test_route_maps_distance_duration_bbox_and_polyline() -> None:
    respx.post(DIRECTIONS).mock(return_value=httpx.Response(200, json=ROUTE_OK))
    route = make_routing().route(CHICAGO, MILWAUKEE)
    assert route is not None
    assert route.distance_miles == pytest.approx(89.28, abs=0.01)
    assert route.duration_hours == pytest.approx(1.817, abs=0.001)
    assert route.bbox == (-87.954041, 41.875632, -87.629742, 43.038896)
    assert route.polyline == "cir~F`ezuOtBARAdBA@"


@respx.mock
def test_route_request_sends_lng_lat_and_key_in_authorization_header() -> None:
    call = respx.post(DIRECTIONS).mock(return_value=httpx.Response(200, json=ROUTE_OK))
    make_routing().route(CHICAGO, MILWAUKEE)
    request = call.calls.last.request
    assert request.headers["Authorization"] == "test-key"
    assert "test-key" not in str(request.url)
    assert (
        request.content
        == b'{"coordinates":[[-87.6298,41.8781],[-87.9065,43.0389]],"instructions":false}'
    )


@pytest.mark.parametrize("code", [2004, 2009, 2010])
@respx.mock
def test_no_route_error_codes_return_none(code: int) -> None:
    respx.post(DIRECTIONS).mock(
        return_value=httpx.Response(
            400 if code == 2004 else 404, json={"error": {"code": code, "message": "x"}}
        )
    )
    assert make_routing().route(CHICAGO, MILWAUKEE) is None


@respx.mock
def test_retries_once_on_503_then_succeeds() -> None:
    sleeps: list[float] = []
    route = respx.post(DIRECTIONS).mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=ROUTE_OK)]
    )
    assert make_routing(sleeps=sleeps).route(CHICAGO, MILWAUKEE) is not None
    assert route.call_count == 2
    assert len(sleeps) == 1
    assert 0.16 <= sleeps[0] <= 0.24


@respx.mock
def test_two_503s_raise_unavailable() -> None:
    respx.post(DIRECTIONS).mock(return_value=httpx.Response(503))
    with pytest.raises(RoutingProviderUnavailableError):
        make_routing().route(CHICAGO, MILWAUKEE)


@respx.mock
def test_does_not_retry_400_and_raises_provider_error() -> None:
    route = respx.post(DIRECTIONS).mock(
        return_value=httpx.Response(401, json={"error": "Authorization field missing"})
    )
    with pytest.raises(RoutingProviderError):
        make_routing().route(CHICAGO, MILWAUKEE)
    assert route.call_count == 1


@respx.mock
def test_malformed_success_body_raises_provider_error() -> None:
    respx.post(DIRECTIONS).mock(return_value=httpx.Response(200, json={"routes": []}))
    with pytest.raises(RoutingProviderError):
        make_routing().route(CHICAGO, MILWAUKEE)


@respx.mock
def test_read_timeout_raises_timeout_without_retry() -> None:
    route = respx.post(DIRECTIONS).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(RoutingProviderTimeoutError):
        make_routing().route(CHICAGO, MILWAUKEE)
    assert route.call_count == 1


@respx.mock
def test_connect_error_is_retried_then_unavailable() -> None:
    route = respx.post(DIRECTIONS).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(RoutingProviderUnavailableError):
        make_routing().route(CHICAGO, MILWAUKEE)
    assert route.call_count == 2


@respx.mock
def test_breaker_opens_after_five_failures_and_rejects_without_calling() -> None:
    breaker = CircuitBreaker(failure_threshold=5, reset_after_s=30.0)
    route = respx.post(DIRECTIONS).mock(return_value=httpx.Response(503))
    provider = make_routing(breaker=breaker)
    for _ in range(5):  # each failed request counts once, whatever its retries
        with pytest.raises(RoutingProviderUnavailableError):
            provider.route(CHICAGO, MILWAUKEE)
    calls_before = route.call_count
    with pytest.raises(RoutingProviderUnavailableError):
        provider.route(CHICAGO, MILWAUKEE)
    assert route.call_count == calls_before
    assert breaker.state == "open"


def test_disallowed_host_is_rejected() -> None:
    client = build_http_client(allowed_hosts={"api.heigit.org"})
    with pytest.raises(OutboundHostNotAllowedError):
        client.get("https://example.com/")


def test_idle_provider_connections_are_kept_alive_for_reuse() -> None:
    # httpx closes idle connections after 5 s by default, so most cold requests paid a new
    # TLS handshake (~400 ms) to the provider; it keeps idle connections open for 60 s.
    client = build_http_client(allowed_hosts={"api.heigit.org"})
    pool = client._transport._pool  # type: ignore[attr-defined]  # httpx exposes no public accessor
    assert pool._keepalive_expiry == KEEPALIVE_EXPIRY_S == 50.0


@respx.mock
def test_geocode_returns_point_label_country() -> None:
    call = respx.get(GEOCODE).mock(
        return_value=httpx.Response(
            200,
            json={
                "features": [
                    {
                        "geometry": {"coordinates": [-87.66063, 41.87897]},
                        "properties": {"label": "Chicago, IL, USA", "country_a": "USA"},
                    }
                ]
            },
        )
    )
    result = make_geocoder().geocode("chicago, il")
    assert result is not None
    assert result.point == GeoPoint(41.87897, -87.66063)
    assert result.label == "Chicago, IL, USA"
    assert result.country_code == "USA"
    params = call.calls.last.request.url.params
    assert params["text"] == "chicago, il"
    assert params["boundary.country"] == "US"
    assert params["size"] == "1"


@respx.mock
def test_geocode_with_no_features_returns_none() -> None:
    respx.get(GEOCODE).mock(return_value=httpx.Response(200, json={"features": []}))
    assert make_geocoder().geocode("qwzxqv") is None


@respx.mock
def test_locate_town_returns_lat_lng_only_for_us_results() -> None:
    respx.get(GEOCODE).mock(
        return_value=httpx.Response(
            200,
            json={
                "features": [
                    {
                        "geometry": {"coordinates": [-96.1, 36.3]},
                        "properties": {
                            "label": "Big Cabin, OK, USA",
                            "country_a": "USA",
                            "region_a": "OK",
                        },
                    }
                ]
            },
        )
    )
    assert make_geocoder().locate_town("Big Cabin", "OK") == (36.3, -96.1)


def test_httpx_does_not_log_request_urls_at_info() -> None:
    import logging

    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


class SteppingClock:
    def __init__(self, step: float) -> None:
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


@respx.mock
def test_unexpected_exception_during_half_open_trial_does_not_lock_the_breaker() -> None:
    now = [0.0]
    breaker = CircuitBreaker(failure_threshold=1, reset_after_s=30.0, clock=lambda: now[0])
    breaker.record_failure()
    now[0] = 31.0
    respx.post(DIRECTIONS).mock(side_effect=httpx.DecodingError("bad gzip"))
    with pytest.raises(RoutingProviderUnavailableError):
        make_routing(breaker=breaker).route(CHICAGO, MILWAUKEE)
    now[0] = 62.0
    assert breaker.allow()  # a new trial is possible once the reset period passes again


@respx.mock
def test_decoding_error_maps_to_unavailable() -> None:
    respx.post(DIRECTIONS).mock(side_effect=httpx.DecodingError("bad gzip"))
    with pytest.raises(RoutingProviderUnavailableError):
        make_routing().route(CHICAGO, MILWAUKEE)


@respx.mock
def test_slow_body_past_the_wall_clock_deadline_times_out() -> None:
    class Drip(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            yield from (b'{"routes":', b"[]", b"}")

    respx.post(DIRECTIONS).mock(return_value=httpx.Response(200, stream=Drip()))
    provider = make_routing()
    provider._clock = SteppingClock(step=4.0)  # each clock read is 4 s later
    with pytest.raises(RoutingProviderTimeoutError):
        provider.route(CHICAGO, MILWAUKEE)


@respx.mock
def test_gateway_timeout_from_provider_maps_to_timeout() -> None:
    respx.post(DIRECTIONS).mock(return_value=httpx.Response(504))
    with pytest.raises(RoutingProviderTimeoutError):
        make_routing().route(CHICAGO, MILWAUKEE)


def _town_response(region: str, lng: float, lat: float) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "features": [
                {
                    "geometry": {"coordinates": [lng, lat]},
                    "properties": {"label": "Newport", "country_a": "USA", "region_a": region},
                }
            ]
        },
    )


@respx.mock
def test_locate_town_rejects_a_result_in_another_state() -> None:
    respx.get(GEOCODE).mock(return_value=_town_response("CA", -123.775, 39.577))
    assert make_geocoder().locate_town("Newport", "MI") is None


@respx.mock
def test_locate_town_accepts_a_result_in_the_same_state() -> None:
    respx.get(GEOCODE).mock(return_value=_town_response("MI", -83.31, 41.98))
    assert make_geocoder().locate_town("Newport", "MI") == (41.98, -83.31)


@respx.mock
def test_geocode_returns_region_code() -> None:
    respx.get(GEOCODE).mock(return_value=_town_response("MI", -83.31, 41.98))
    result = make_geocoder().geocode("newport, mi")
    assert result is not None
    assert result.region_code == "MI"
