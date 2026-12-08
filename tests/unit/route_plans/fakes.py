"""In-memory implementations of the route-planning ports, for unit tests."""

import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from apps.core.context import current_request_id
from apps.route_plans.domain.dto import (
    DatasetVersion,
    GeocodeResult,
    GeoPoint,
    Route,
    SegmentMatch,
)
from apps.route_plans.domain.geometry import encode_polyline


class FakeGeocoder:
    def __init__(self, known: dict[str, GeocodeResult] | None = None) -> None:
        self.known = known or {}
        self.calls: list[str] = []

    def geocode(self, query: str) -> GeocodeResult | None:
        self.calls.append(query)
        return self.known.get(query)


# The resolver geocodes start and finish on this pool, as the composition root's does.
EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="test-geocode")


class RendezvousGeocoder(FakeGeocoder):
    """Answers only when both lookups are in flight at once, so a sequential caller fails."""

    def __init__(self, known: dict[str, GeocodeResult]) -> None:
        super().__init__(known)
        self.both_in_flight = threading.Barrier(2, timeout=2)
        self.request_ids: list[str] = []

    def geocode(self, query: str) -> GeocodeResult | None:
        self.request_ids.append(current_request_id())
        self.both_in_flight.wait()
        return super().geocode(query)


class FakeBoundary:
    def __init__(self, outside: Sequence[GeoPoint] = ()) -> None:
        self.outside = list(outside)

    def covers(self, point: GeoPoint) -> bool:
        return point not in self.outside


class FakeRouting:
    def __init__(self, route: Route | None) -> None:
        self.result = route
        self.calls: list[tuple[GeoPoint, GeoPoint]] = []

    def route(self, start: GeoPoint, finish: GeoPoint) -> Route | None:
        self.calls.append((start, finish))
        return self.result


class FakeStations:
    def __init__(self, matches: Sequence[SegmentMatch] = ()) -> None:
        self.matches = list(matches)
        self.calls: list[tuple[int, float]] = []

    def find_along_route(
        self, line: Sequence[GeoPoint], corridor_miles: float
    ) -> list[SegmentMatch]:
        self.calls.append((len(line), corridor_miles))
        return list(self.matches)


class FakeVersions:
    def __init__(self, version: int = 3) -> None:
        self.version = version

    def current(self) -> DatasetVersion:
        return DatasetVersion(self.version, datetime(2026, 12, 7, tzinfo=UTC))


def straight_route(distance_miles: float, start: GeoPoint, finish: GeoPoint) -> Route:
    """A straight provider route between two points with a stated road distance."""
    return Route(
        polyline=encode_polyline([start, finish]),
        distance_miles=distance_miles,
        duration_hours=distance_miles / 55,
        bbox=(
            min(start.lng, finish.lng),
            min(start.lat, finish.lat),
            max(start.lng, finish.lng),
            max(start.lat, finish.lat),
        ),
    )


def match(opis_id: int, fraction: float, price: float, segment_index: int = 1) -> SegmentMatch:
    return SegmentMatch(
        opis_id=opis_id,
        name=f"STATION {opis_id}",
        address="I-80, EXIT 1",
        city="Town",
        state="NE",
        price=price,
        latitude=40.0,
        longitude=-95.0,
        location_precision="town",
        segment_index=segment_index,
        segment_fraction=fraction,
        off_route_miles=1.25,
    )
