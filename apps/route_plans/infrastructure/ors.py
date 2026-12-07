"""OpenRouteService (HeiGIT) adapters for routing and geocoding (spec §6.4)."""

import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from apps.core.resilience import CircuitBreaker, send_with_one_retry
from apps.route_plans.domain.dto import GeocodeResult, GeoPoint, Route
from apps.route_plans.domain.errors import (
    RoutingProviderError,
    RoutingProviderTimeoutError,
    RoutingProviderUnavailableError,
)

logger = logging.getLogger(__name__)

METRES_PER_MILE = 1609.344
SECONDS_PER_HOUR = 3600.0
DEADLINE_S = 10.0
DIRECTIONS_PATH = "/openrouteservice/v2/directions/{profile}"
GEOCODE_PATH = "/pelias/v1/search"
# ORS error codes meaning "no drivable route": 2004 exceeds the 6,000 km limit,
# 2009 route not found, 2010 no routable point near a coordinate.
NO_ROUTE_ERROR_CODES = frozenset({2004, 2009, 2010})
US_COUNTRY_CODE = "USA"


class _OrsClient:
    def __init__(
        self,
        *,
        client: httpx.Client,
        api_key: str,
        base_url: str,
        breaker: CircuitBreaker,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._clock = clock
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._breaker = breaker
        self._sleep = sleep

    def _send(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        if not self._breaker.allow():
            raise RoutingProviderUnavailableError
        try:
            response = send_with_one_retry(
                lambda remaining: self._attempt(method, path, remaining, **kwargs),
                deadline_s=DEADLINE_S,
                clock=self._clock,
                sleep=self._sleep,
            )
        except httpx.TimeoutException as exc:
            self._breaker.record_failure()
            raise RoutingProviderTimeoutError from exc
        except httpx.HTTPError as exc:
            self._breaker.record_failure()
            raise RoutingProviderUnavailableError from exc
        except Exception:
            self._breaker.record_failure()  # never leave a half-open trial unresolved
            raise

        if response.status_code == 504:
            self._breaker.record_failure()
            raise RoutingProviderTimeoutError
        if response.status_code == 429 or response.status_code >= 500:
            self._breaker.record_failure()
            raise RoutingProviderUnavailableError
        self._breaker.record_success()
        return response

    def _attempt(self, method: str, path: str, remaining_s: float, **kwargs: Any) -> httpx.Response:
        """One HTTP attempt whose total duration, body included, stays within `remaining_s`."""
        deadline = self._clock() + remaining_s
        timeout = httpx.Timeout(
            connect=min(2.0, remaining_s),
            read=min(8.0, remaining_s),
            write=min(2.0, remaining_s),
            pool=min(1.0, remaining_s),
        )
        headers = {"Authorization": self._api_key, "Accept": "application/json"}
        request = self._client.build_request(
            method, self._base_url + path, headers=headers, timeout=timeout, **kwargs
        )
        response = self._client.send(request, stream=True)
        try:
            chunks: list[bytes] = []
            for chunk in response.iter_bytes():
                chunks.append(chunk)
                if self._clock() > deadline:
                    raise httpx.ReadTimeout("request deadline exceeded", request=request)
        finally:
            response.close()
        return httpx.Response(
            response.status_code,
            headers={"content-type": response.headers.get("content-type", "")},
            content=b"".join(chunks),
            request=request,
        )


def _json(response: httpx.Response) -> Mapping[str, Any]:
    try:
        body = response.json()
    except ValueError as exc:
        raise RoutingProviderError from exc
    if not isinstance(body, dict):
        raise RoutingProviderError
    return body


class OrsRoutingProvider(_OrsClient):
    def __init__(self, *, profile: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._path = DIRECTIONS_PATH.format(profile=profile)

    def route(self, start: GeoPoint, finish: GeoPoint) -> Route | None:
        payload = {
            "coordinates": [[start.lng, start.lat], [finish.lng, finish.lat]],
            "instructions": False,
        }
        response = self._send("POST", self._path, json=payload)
        body = _json(response)
        if response.status_code != 200:
            error = body.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            if code in NO_ROUTE_ERROR_CODES:
                return None
            logger.error(
                "Routing provider rejected the request with status %s", response.status_code
            )
            raise RoutingProviderError
        try:
            route = body["routes"][0]
            summary = route["summary"]
            west, south, east, north = (float(v) for v in route["bbox"][:4])
            return Route(
                polyline=str(route["geometry"]),
                distance_miles=float(summary.get("distance", 0.0)) / METRES_PER_MILE,
                duration_hours=float(summary.get("duration", 0.0)) / SECONDS_PER_HOUR,
                bbox=(west, south, east, north),
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RoutingProviderError from exc


class OrsGeocodingProvider(_OrsClient):
    def geocode(self, query: str) -> GeocodeResult | None:
        params = {"text": query, "boundary.country": "US", "size": "1"}
        response = self._send("GET", GEOCODE_PATH, params=params)
        if response.status_code != 200:
            logger.error("Geocoder rejected the request with status %s", response.status_code)
            raise RoutingProviderError
        features = _json(response).get("features")
        if not features:
            return None
        try:
            feature = features[0]
            lng, lat = (float(v) for v in feature["geometry"]["coordinates"][:2])
            properties = feature["properties"]
            return GeocodeResult(
                point=GeoPoint(lat, lng),
                label=str(properties.get("label", query)),
                country_code=str(properties.get("country_a", "")),
                region_code=str(properties.get("region_a", "")).upper(),
            )
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise RoutingProviderError from exc

    def locate_town(self, town: str, state: str) -> tuple[float, float] | None:
        result = self.geocode(f"{town}, {state}, USA")
        if result is None or result.country_code != US_COUNTRY_CODE:
            return None
        if result.region_code != state.upper():  # a same-named town in another state
            return None
        return (result.point.lat, result.point.lng)
