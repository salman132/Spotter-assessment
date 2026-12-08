"""Immutable data passed between layers (02 §2.3)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from apps.route_plans.domain.vehicle import (
    VEHICLE_MPG,
    VEHICLE_RANGE_MILES,
    VEHICLE_TANK_GALLONS,
)


@dataclass(frozen=True, slots=True)
class GeoPoint:
    lat: float
    lng: float


@dataclass(frozen=True, slots=True)
class Vehicle:
    start_fuel_gallons: float
    range_miles: float = VEHICLE_RANGE_MILES
    mpg: float = VEHICLE_MPG
    tank_gallons: float = VEHICLE_TANK_GALLONS


@dataclass(frozen=True, slots=True)
class RoutePlanQuery:
    """Validated, normalized request parameters."""

    start: str
    finish: str
    start_fuel_gallons: float
    corridor_miles: float
    # Opt-in: add every other station considered to the map GeoJSON (larger body).
    include_stations: bool = False


@dataclass(frozen=True, slots=True)
class ResolvedLocation:
    query: str
    label: str
    point: GeoPoint
    resolved_by: Literal["coordinates", "geocoder"]


@dataclass(frozen=True, slots=True)
class GeocodeResult:
    point: GeoPoint
    label: str
    country_code: str
    region_code: str = ""


@dataclass(frozen=True, slots=True)
class Route:
    polyline: str
    distance_miles: float
    duration_hours: float
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class SegmentMatch:
    """A station matched to its nearest segment of the simplified route line."""

    opis_id: int
    name: str
    address: str
    city: str
    state: str
    price: float
    latitude: float
    longitude: float
    location_precision: str
    segment_index: int
    segment_fraction: float
    off_route_miles: float


@dataclass(frozen=True, slots=True)
class StationCandidate:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    price: float
    latitude: float
    longitude: float
    location_precision: str
    mile_marker: float
    off_route_miles: float


@dataclass(frozen=True, slots=True)
class FuelStop:
    sequence: int
    station: StationCandidate
    gallons: float
    cost: float
    fuel_on_arrival_gallons: float


@dataclass(frozen=True, slots=True)
class DatasetVersion:
    version: int
    imported_at: datetime | None


@dataclass(frozen=True, slots=True)
class RoutePlan:
    start: ResolvedLocation
    finish: ResolvedLocation
    route: Route
    map_line: tuple[GeoPoint, ...]
    vehicle: Vehicle
    stops: tuple[FuelStop, ...]
    total_gallons: float
    total_cost: float
    stations_considered: int
    dataset_version: int
    # Every station within the corridor, chosen or not, ordered by mile marker (for the map).
    candidates: tuple[StationCandidate, ...] = ()
