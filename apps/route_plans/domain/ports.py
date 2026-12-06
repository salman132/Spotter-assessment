"""Interfaces the domain depends on; adapters implement them (02 §3)."""

from collections.abc import Sequence
from typing import Protocol

from apps.route_plans.domain.dto import (
    DatasetVersion,
    GeocodeResult,
    GeoPoint,
    Route,
    SegmentMatch,
)


class GeocodingProvider(Protocol):
    def geocode(self, query: str) -> GeocodeResult | None: ...


class RoutingProvider(Protocol):
    def route(self, start: GeoPoint, finish: GeoPoint) -> Route | None: ...


class FuelStationRepository(Protocol):
    def find_along_route(
        self, line: Sequence[GeoPoint], corridor_miles: float
    ) -> list[SegmentMatch]: ...


class BoundaryRepository(Protocol):
    def covers(self, point: GeoPoint) -> bool: ...


class DatasetVersionReader(Protocol):
    def current(self) -> DatasetVersion: ...
