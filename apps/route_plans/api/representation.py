"""HTTP representations of route plans: canonical bytes, ETag and validators (ADR 0006, 0007).

The planner knows nothing about bytes or caching; the view knows nothing about stores.
"""

import contextlib
import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Final, Literal, Protocol
from urllib.parse import urlencode

import orjson
from django.conf import settings

from apps.core.cache import CacheUnavailableError, cache_key
from apps.core.envelope import dumps, success_body
from apps.core.timing import timed
from apps.route_plans.domain.dto import (
    FuelStop,
    GeoPoint,
    ResolvedLocation,
    RoutePlan,
    RoutePlanQuery,
)
from apps.route_plans.domain.ports import DatasetVersionReader

API_PATH: Final = "/api/v1/route-plans/"
MAP_PATH: Final = "/map/"
SUCCESS_MESSAGE: Final = "Route plan computed successfully."
ROUTING_PROVIDER: Final = "openrouteservice"
UNITS: Final = {"distance": "mile", "volume": "gallon", "currency": "USD"}
ETAG_LENGTH: Final = 32

CacheOutcome = Literal["HIT", "MISS", "BYPASS"]


class RoutePlanner(Protocol):
    def plan(self, query: RoutePlanQuery) -> RoutePlan: ...


@dataclass(frozen=True, slots=True)
class Representation:
    body: bytes
    etag: str
    last_modified: datetime


@dataclass(frozen=True, slots=True)
class RepresentationResult:
    representation: Representation
    not_modified: bool
    cache: CacheOutcome
    dataset_version: int


class RepresentationStore(Protocol):
    def get(self, key: str) -> Representation | None:
        """None on a miss; raises CacheUnavailableError when the store cannot be used."""
        ...

    def put(self, key: str, value: Representation) -> None: ...

    def peek(self, key: str) -> Representation | None:
        """Like get, but not counted in hit/miss metrics (polling while another computes)."""
        ...


class Coalescer(Protocol):
    """Lets one caller compute a missing representation while concurrent callers wait."""

    def run(
        self,
        key: str,
        read: Callable[[], Representation | None],
        compute: Callable[[], Representation],
    ) -> Representation: ...


class PassThroughCoalescer:
    def run(
        self,
        key: str,
        read: Callable[[], Representation | None],
        compute: Callable[[], Representation],
    ) -> Representation:
        return compute()


class NullRepresentationStore:
    """Always misses; used where no cache is wired."""

    def get(self, key: str) -> Representation | None:
        return None

    def peek(self, key: str) -> Representation | None:
        return None

    def put(self, key: str, value: Representation) -> None:
        return None


class InMemoryRepresentationStore:
    def __init__(self) -> None:
        self._items: dict[str, Representation] = {}

    def get(self, key: str) -> Representation | None:
        return self._items.get(key)

    def peek(self, key: str) -> Representation | None:
        return self._items.get(key)

    def put(self, key: str, value: Representation) -> None:
        self._items[key] = value


def _number(value: float) -> str:
    return f"{value:.2f}"


def canonical_params(query: RoutePlanQuery) -> list[tuple[str, str]]:
    """Normalized parameters (links and cache keys). `include` comes last and only when set,
    so plain requests keep the keys, links and ETags they had before it existed."""
    params = [
        ("corridor_miles", _number(query.corridor_miles)),
        ("finish", query.finish),
        ("start", query.start),
        ("start_fuel_gallons", _number(query.start_fuel_gallons)),
    ]
    if query.include_stations:
        params.append(("include", "stations"))
    return params


def request_key(query: RoutePlanQuery, dataset_version: int) -> str:
    """04 §4.3 route-plans family: every input and version the body depends on."""
    fields = [
        *canonical_params(query),
        ("algorithm", str(settings.ALGORITHM_VERSION)),
        ("vehicle", str(settings.VEHICLE_CONFIG_VERSION)),
        ("routing", str(settings.ROUTING_CACHE_VERSION)),
        ("geocoder", str(settings.GEOCODER_CACHE_VERSION)),
        ("representation", str(settings.REPRESENTATION_VERSION)),
    ]
    return cache_key("route-plans", dataset_version, fields)


def make_etag(body: bytes) -> str:
    return '"' + hashlib.sha256(body).hexdigest()[:ETAG_LENGTH] + '"'


def _r(value: float, digits: int) -> float:
    return round(value, digits)


def _location(location: ResolvedLocation) -> dict[str, object]:
    return {
        "query": location.query,
        "label": location.label,
        "lat": _r(location.point.lat, 5),
        "lng": _r(location.point.lng, 5),
        "resolved_by": location.resolved_by,
    }


def _stop(stop: FuelStop) -> dict[str, object]:
    station = stop.station
    return {
        "sequence": stop.sequence,
        "station": {
            "id": station.opis_id,
            "name": station.name,
            "address": station.address,
            "city": station.city,
            "state": station.state,
            "lat": _r(station.latitude, 5),
            "lng": _r(station.longitude, 5),
            "location_precision": station.location_precision,
        },
        "mile_marker": _r(station.mile_marker, 1),
        "off_route_miles": _r(station.off_route_miles, 1),
        "price_per_gallon": _r(station.price, 3),
        "gallons": _r(stop.gallons, 2),
        "cost": _r(stop.cost, 2),
        "fuel_on_arrival_gallons": _r(stop.fuel_on_arrival_gallons, 2),
    }


def _point(point: GeoPoint, properties: dict[str, object]) -> dict[str, object]:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [_r(point.lng, 5), _r(point.lat, 5)]},
        "properties": properties,
    }


def _geojson(plan: RoutePlan, include_stations: bool) -> dict[str, object]:
    route_feature = {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": [[_r(p.lng, 5), _r(p.lat, 5)] for p in plan.map_line],
        },
        "properties": {"role": "route"},
    }
    stops = [
        _point(
            GeoPoint(stop.station.latitude, stop.station.longitude),
            {
                "role": "fuel_stop",
                "sequence": stop.sequence,
                "name": stop.station.name,
                "price_per_gallon": _r(stop.station.price, 3),
                "gallons": _r(stop.gallons, 2),
                "cost": _r(stop.cost, 2),
            },
        )
        for stop in plan.stops
    ]
    chosen = {stop.station.opis_id for stop in plan.stops}
    stations = [
        _point(
            GeoPoint(candidate.latitude, candidate.longitude),
            {
                "role": "station",
                "name": candidate.name,
                "city": candidate.city,
                "state": candidate.state,
                "price_per_gallon": _r(candidate.price, 3),
                "mile_marker": _r(candidate.mile_marker, 1),
            },
        )
        for candidate in (plan.candidates if include_stations else ())
        if candidate.opis_id not in chosen
    ]
    return {
        "type": "FeatureCollection",
        "features": [
            route_feature,
            _point(plan.start.point, {"role": "start", "label": plan.start.label}),
            _point(plan.finish.point, {"role": "finish", "label": plan.finish.label}),
            *stops,
            *stations,
        ],
    }


class RoutePlanRenderer:
    """RoutePlan → canonical JSON bytes. Deterministic: no volatile values (01 §7.3)."""

    def render(
        self,
        plan: RoutePlan,
        query: RoutePlanQuery,
        trace: Sequence[dict[str, object]] | None = None,
    ) -> bytes:
        query_string = urlencode(canonical_params(query))
        # The map page requests stations itself, so its link is always the plain route.
        view_query = urlencode(canonical_params(replace(query, include_stations=False)))
        average = plan.total_cost / plan.total_gallons if plan.total_gallons > 0 else None
        data: dict[str, object] = {
            "start": _location(plan.start),
            "finish": _location(plan.finish),
            "route": {
                "distance_miles": _r(plan.route.distance_miles, 1),
                "duration_hours": _r(plan.route.duration_hours, 1),
                "bbox": [_r(value, 5) for value in plan.route.bbox],
                "polyline": plan.route.polyline,
            },
            "vehicle": {
                "range_miles": plan.vehicle.range_miles,
                "mpg": plan.vehicle.mpg,
                "tank_gallons": plan.vehicle.tank_gallons,
                "start_fuel_gallons": _r(plan.vehicle.start_fuel_gallons, 2),
            },
            "fuel_stops": [_stop(stop) for stop in plan.stops],
            "summary": {
                "total_gallons": _r(plan.total_gallons, 2),
                "total_fuel_cost": _r(plan.total_cost, 2),
                "average_price_per_gallon": None if average is None else _r(average, 3),
                "stops": len(plan.stops),
                "stations_considered": plan.stations_considered,
            },
            "map": {
                "geojson": _geojson(plan, query.include_stations),
                "view_url": f"{MAP_PATH}?{view_query}",
            },
        }
        meta: dict[str, object] = {
            "dataset_version": plan.dataset_version,
            "algorithm": f"greedy-min-cost-v{settings.ALGORITHM_VERSION}",
            "routing_provider": ROUTING_PROVIDER,
            "units": UNITS,
        }
        if trace is not None:
            meta["trace"] = list(trace)
        return dumps(
            success_body(SUCCESS_MESSAGE, data, meta, {"self": f"{API_PATH}?{query_string}"})
        )


def with_debug_trace(body: bytes, trace: Sequence[dict[str, object]]) -> bytes:
    """The same representation with meta.trace added (01 §12). Data and key order unchanged."""
    document = orjson.loads(body)
    document["meta"]["trace"] = list(trace)
    return dumps(document)


def _etag_matches(header: str, etag: str) -> bool:
    candidates = [part.strip() for part in header.split(",")]
    return any(c == "*" or c.removeprefix("W/") == etag for c in candidates)


class RoutePlanRepresentationService:
    def __init__(
        self,
        *,
        planner: RoutePlanner,
        store: RepresentationStore,
        versions: DatasetVersionReader,
        renderer: RoutePlanRenderer,
        clock: Callable[[], datetime],
        coalescer: Coalescer | None = None,
    ) -> None:
        self._planner = planner
        self._store = store
        self._versions = versions
        self._renderer = renderer
        self._clock = clock
        self._coalescer = coalescer or PassThroughCoalescer()

    def get(
        self,
        query: RoutePlanQuery,
        *,
        if_none_match: str | None,
        if_modified_since: datetime | None,
    ) -> RepresentationResult:
        version = self._versions.current().version
        key = request_key(query, version)
        cache: CacheOutcome
        try:
            with timed("cache"):
                representation = self._store.get(key)
        except CacheUnavailableError:
            cache, representation = "BYPASS", self._build(query)
        else:
            if representation is not None:
                cache = "HIT"
            else:
                cache = "MISS"
                representation = self._coalescer.run(
                    key,
                    read=lambda: self._read_quietly(key),
                    compute=lambda: self._build_and_store(key, query),
                )
        return RepresentationResult(
            representation=representation,
            not_modified=_not_modified(representation, if_none_match, if_modified_since),
            cache=cache,
            dataset_version=version,
        )

    def _build(self, query: RoutePlanQuery) -> Representation:
        body = self._renderer.render(self._planner.plan(query), query)
        return Representation(
            body=body,
            etag=make_etag(body),
            last_modified=self._clock().replace(microsecond=0),
        )

    def _build_and_store(self, key: str, query: RoutePlanQuery) -> Representation:
        representation = self._build(query)
        with contextlib.suppress(CacheUnavailableError):
            self._store.put(key, representation)
        return representation

    def _read_quietly(self, key: str) -> Representation | None:
        try:
            return self._store.peek(key)
        except CacheUnavailableError:
            return None


def _not_modified(
    representation: Representation, if_none_match: str | None, if_modified_since: datetime | None
) -> bool:
    if if_none_match is not None:  # takes precedence over If-Modified-Since (RFC 9110 §13.2.2)
        return _etag_matches(if_none_match, representation.etag)
    if if_modified_since is not None:
        return representation.last_modified <= if_modified_since
    return False
