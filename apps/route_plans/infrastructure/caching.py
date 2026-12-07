"""Read-through caching adapters (04 §2-§10). Each implements the same port it wraps.

Domain exceptions are never cached; "not found" / "no route" are cached briefly as the
NULL sentinel; every write has a jittered TTL; Redis failures bypass to the source.
"""

import contextlib
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Final

import orjson
from django.conf import settings

from apps.core.cache import (
    CACHE_EVENTS,
    NULL_SENTINEL,
    CacheEntryError,
    CacheGuard,
    CacheUnavailableError,
    SingleFlight,
    cache_key,
    jittered_ttl,
)
from apps.route_plans.api.representation import Representation
from apps.route_plans.domain.dto import GeocodeResult, GeoPoint, Route
from apps.route_plans.domain.ports import GeocodingProvider, RoutingProvider

logger = logging.getLogger(__name__)
CORRUPT_VALUE_ERRORS: Final = (orjson.JSONDecodeError, KeyError, ValueError, TypeError)

REFERENCE_TTL_S: Final = 24 * 3600
REPRESENTATION_TTL_S: Final = 12 * 3600
NEGATIVE_TTL_S: Final = 60


@dataclass(frozen=True, slots=True)
class _Hit[T]:
    value: T


def _coordinates(point: GeoPoint) -> str:
    return f"{point.lat:.5f},{point.lng:.5f}"


class CachingGeocodingProvider:
    family = "geocodes"

    def __init__(self, inner: GeocodingProvider, guard: CacheGuard) -> None:
        self._inner = inner
        self._guard = guard

    def geocode(self, query: str) -> GeocodeResult | None:
        key = cache_key(self.family, settings.GEOCODER_CACHE_VERSION, [("query", query)])
        try:
            raw = self._guard.run(self.family, lambda r: r.get(key))
        except CacheUnavailableError:
            return self._inner.geocode(query)
        except CacheEntryError:
            raw = None
        if isinstance(raw, bytes):
            if raw == NULL_SENTINEL:
                CACHE_EVENTS.labels(self.family, "hit").inc()
                return None
            try:
                decoded = _decode_geocode(raw)
            except CORRUPT_VALUE_ERRORS:
                _corrupt(self.family, key)
            else:
                CACHE_EVENTS.labels(self.family, "hit").inc()
                return decoded
        CACHE_EVENTS.labels(self.family, "miss").inc()
        result = self._inner.geocode(query)
        payload, ttl = (
            (NULL_SENTINEL, NEGATIVE_TTL_S)
            if result is None
            else (_encode_geocode(result), jittered_ttl(REFERENCE_TTL_S))
        )
        with contextlib.suppress(CacheUnavailableError):
            self._guard.run(self.family, lambda r: r.set(key, payload, ex=ttl))
        return result


class CachingRoutingProvider:
    family = "routes"

    def __init__(self, inner: RoutingProvider, guard: CacheGuard, flight: SingleFlight) -> None:
        self._inner = inner
        self._guard = guard
        self._flight = flight

    def route(self, start: GeoPoint, finish: GeoPoint) -> Route | None:
        key = cache_key(
            self.family,
            settings.ROUTING_CACHE_VERSION,
            [
                ("start", _coordinates(start)),
                ("finish", _coordinates(finish)),
                ("profile", settings.ORS_PROFILE),
            ],
        )
        try:
            cached = self._read(key)
        except CacheUnavailableError:
            return self._inner.route(start, finish)
        if cached is not None:
            CACHE_EVENTS.labels(self.family, "hit").inc()
            return cached.value
        CACHE_EVENTS.labels(self.family, "miss").inc()
        return self._flight.run(
            key,
            read=lambda: self._read_quietly(key),
            compute=lambda: self._fetch(key, start, finish),
        ).value

    def _read(self, key: str) -> _Hit[Route | None] | None:
        try:
            raw = self._guard.run(self.family, lambda r: r.get(key))
        except CacheEntryError:
            return None
        if not isinstance(raw, bytes):
            return None
        if raw == NULL_SENTINEL:
            return _Hit(None)
        try:
            return _Hit(_decode_route(raw))
        except CORRUPT_VALUE_ERRORS:
            _corrupt(self.family, key)
            return None

    def _read_quietly(self, key: str) -> _Hit[Route | None] | None:
        try:
            return self._read(key)
        except CacheUnavailableError:
            return None

    def _fetch(self, key: str, start: GeoPoint, finish: GeoPoint) -> _Hit[Route | None]:
        route = self._inner.route(start, finish)
        payload, ttl = (
            (NULL_SENTINEL, NEGATIVE_TTL_S)
            if route is None
            else (_encode_route(route), jittered_ttl(REFERENCE_TTL_S))
        )
        with contextlib.suppress(CacheUnavailableError):
            self._guard.run(self.family, lambda r: r.set(key, payload, ex=ttl))
        return _Hit(route)


class CachingRepresentationStore:
    """Stores the exact response bytes with their ETag and Last-Modified (04 §5)."""

    family = "route-plans"

    def __init__(self, guard: CacheGuard) -> None:
        self._guard = guard

    def get(self, key: str) -> Representation | None:
        """None on a miss; raises CacheUnavailableError when Redis cannot be used."""
        representation = self.peek(key)
        CACHE_EVENTS.labels(self.family, "hit" if representation else "miss").inc()
        return representation

    def peek(self, key: str) -> Representation | None:
        """Like get, without counting a hit or miss (used while waiting on another request)."""
        try:
            fields = self._guard.run(self.family, lambda r: r.hgetall(key))
        except CacheEntryError:
            return None
        if not fields:
            return None
        try:
            return Representation(
                body=_as_bytes(fields[b"body"]),
                etag=_as_bytes(fields[b"etag"]).decode(),
                last_modified=datetime.fromisoformat(_as_bytes(fields[b"last_modified"]).decode()),
            )
        except CORRUPT_VALUE_ERRORS:
            _corrupt(self.family, key)
            return None

    def put(self, key: str, value: Representation) -> None:
        mapping = {
            "body": value.body,
            "etag": value.etag,
            "last_modified": value.last_modified.isoformat(),
        }
        ttl = jittered_ttl(REPRESENTATION_TTL_S)

        def write(client: object) -> None:
            pipeline = client.pipeline(transaction=True)  # type: ignore[attr-defined]
            pipeline.hset(key, mapping=mapping)
            pipeline.expire(key, ttl)  # never without a TTL (04 §6.1)
            pipeline.execute()

        self._guard.run(self.family, write)


def _corrupt(family: str, key: str) -> None:
    """A stored value cannot be decoded: count it and serve from the source; the next write
    overwrites it (the TTL bounds it in any case)."""
    CACHE_EVENTS.labels(family, "error").inc()
    logger.warning("Cache %s entry could not be decoded; treating it as a miss", family)


def _as_bytes(value: bytes | str) -> bytes:
    return value if isinstance(value, bytes) else value.encode()


def _encode_geocode(result: GeocodeResult) -> bytes:
    return orjson.dumps(
        {
            "lat": result.point.lat,
            "lng": result.point.lng,
            "label": result.label,
            "country": result.country_code,
            "region": result.region_code,
        }
    )


def _decode_geocode(raw: bytes) -> GeocodeResult:
    data = orjson.loads(raw)
    return GeocodeResult(
        GeoPoint(data["lat"], data["lng"]), data["label"], data["country"], data["region"]
    )


def _encode_route(route: Route) -> bytes:
    return orjson.dumps(
        {
            "polyline": route.polyline,
            "distance_miles": route.distance_miles,
            "duration_hours": route.duration_hours,
            "bbox": list(route.bbox),
        }
    )


def _decode_route(raw: bytes) -> Route:
    data = orjson.loads(raw)
    west, south, east, north = data["bbox"]
    return Route(
        data["polyline"], data["distance_miles"], data["duration_hours"], (west, south, east, north)
    )
