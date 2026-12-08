"""Request validation and normalization for route plans (01 §4.2). The only place for it."""

import re
import unicodedata
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Final

from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail

from apps.route_plans.domain.dto import RoutePlanQuery
from apps.route_plans.domain.vehicle import VEHICLE_TANK_GALLONS
from apps.route_plans.services.location_resolver import COORDINATES, parse_coordinates

MAX_LOCATION_LENGTH: Final = 200
UNKNOWN_PARAMETER: Final = "unknown_parameter"


def _fixed(value: float) -> str:
    """Fixed-point with up to 5 decimals: never scientific notation (1e-05 is not a coordinate)."""
    text = f"{value:.5f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def normalize_location(value: str) -> str:
    """Coordinates → `lat,lng` rounded to 5 decimals; place names → NFC, casefolded,
    single spaces, `", "` between parts. Equivalent inputs share one cache entry."""
    if COORDINATES.match(value):
        point = parse_coordinates(value)
        if point is None:
            raise serializers.ValidationError(
                "Coordinates must be 'latitude,longitude' in decimal degrees.", code="invalid"
            )
        return f"{_fixed(point.lat)},{_fixed(point.lng)}"
    text = unicodedata.normalize("NFC", value).casefold()
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s*,\s*", ", ", text)


class RoutePlanQuerySerializer(serializers.Serializer[RoutePlanQuery]):
    start = serializers.CharField(max_length=MAX_LOCATION_LENGTH)
    finish = serializers.CharField(max_length=MAX_LOCATION_LENGTH)
    start_fuel_gallons = serializers.DecimalField(
        max_digits=4,
        decimal_places=2,
        min_value=Decimal(0),
        max_value=Decimal(str(VEHICLE_TANK_GALLONS)),
        default=Decimal(str(VEHICLE_TANK_GALLONS)),
    )
    corridor_miles = serializers.DecimalField(
        max_digits=4,
        decimal_places=2,
        min_value=Decimal(1),
        max_value=Decimal(25),
        default=Decimal(10),
    )
    include = serializers.ChoiceField(choices=["stations"], required=False)
    cv = serializers.IntegerField(min_value=1, required=False)

    def to_internal_value(self, data: Mapping[str, Any]) -> Any:
        unknown = sorted(set(data) - set(self.fields))
        if unknown:
            raise serializers.ValidationError(
                {
                    name: [ErrorDetail("Unknown parameter.", code=UNKNOWN_PARAMETER)]
                    for name in unknown
                }
            )
        return super().to_internal_value(data)

    def validate_start(self, value: str) -> str:
        return normalize_location(value)

    def validate_finish(self, value: str) -> str:
        return normalize_location(value)

    def to_query(self) -> RoutePlanQuery:
        data = self.validated_data
        return RoutePlanQuery(
            start=data["start"],
            finish=data["finish"],
            start_fuel_gallons=float(data["start_fuel_gallons"]),
            corridor_miles=float(data["corridor_miles"]),
            include_stations=data.get("include") == "stations",
        )
