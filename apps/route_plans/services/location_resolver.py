"""Turn a start/finish parameter into a point inside the USA (spec §4.3)."""

import re
from typing import Final

from apps.core.timing import timed
from apps.route_plans.domain.dto import GeoPoint, ResolvedLocation
from apps.route_plans.domain.errors import (
    LocationField,
    LocationNotFoundError,
    LocationOutsideUsaError,
)
from apps.route_plans.domain.ports import BoundaryRepository, GeocodingProvider

COORDINATES: Final = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
COORDINATE_DECIMALS: Final = 5
US_COUNTRY_CODE: Final = "USA"
# "City, ST" or "City, ST, USA": the two-letter code the user typed after the place name.
REGION_SUFFIX: Final = re.compile(r",\s*([a-z]{2})\s*(?:,\s*[a-z .]+)?\s*$", re.IGNORECASE)
US_STATE_CODES: Final = frozenset(
    [
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "DC",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
    ]
)


def typed_region(query: str) -> str | None:
    """The upper-cased region code after the place name ("toronto, on" -> "ON"), if any."""
    match = REGION_SUFFIX.search(query)
    return match.group(1).upper() if match else None


def parse_coordinates(value: str) -> GeoPoint | None:
    """`lat,lng` in decimal degrees, rounded to 5 decimals (~1 m); None if not coordinates."""
    match = COORDINATES.match(value)
    if match is None:
        return None
    lat, lng = (round(float(part), COORDINATE_DECIMALS) for part in match.groups())
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    return GeoPoint(lat, lng)


class LocationResolver:
    def __init__(self, geocoder: GeocodingProvider, boundary: BoundaryRepository) -> None:
        self._geocoder = geocoder
        self._boundary = boundary

    def resolve(self, query: str, field: LocationField) -> ResolvedLocation:
        point = parse_coordinates(query)
        if point is not None:
            location = ResolvedLocation(
                query=query,
                label=f"{point.lat:.{COORDINATE_DECIMALS}f},{point.lng:.{COORDINATE_DECIMALS}f}",
                point=point,
                resolved_by="coordinates",
            )
        else:
            region = typed_region(query)
            # The geocoder only searches the USA, so "Toronto, ON" would quietly become
            # Toronto, OH: reject a non-US region code before calling it.
            if region is not None and region not in US_STATE_CODES:
                raise LocationOutsideUsaError(field)
            with timed("geocode"):
                result = self._geocoder.geocode(query)
            if result is None:
                raise LocationNotFoundError(field)
            if result.country_code != US_COUNTRY_CODE:
                raise LocationOutsideUsaError(field)
            if region is not None and result.region_code and result.region_code != region:
                raise LocationNotFoundError(field)  # a same-named place in another state
            location = ResolvedLocation(query, result.label, result.point, "geocoder")
        with timed("db"):
            inside = self._boundary.covers(location.point)
        if not inside:
            raise LocationOutsideUsaError(field)
        return location
