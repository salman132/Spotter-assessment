"""Documentation-only serializers that describe the contract in OpenAPI (01 §16).

They mirror RoutePlanRenderer and the error envelope exactly; API tests validate real
responses against the generated document, so drift fails the build.
"""

from typing import Any

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers

from apps.core.errors import ErrorCode, FieldErrorCode


class LocationSchema(serializers.Serializer[Any]):
    query = serializers.CharField()
    label = serializers.CharField()  # type: ignore[assignment]  # contract key; DRF pops declared fields
    lat = serializers.FloatField()
    lng = serializers.FloatField()
    resolved_by = serializers.ChoiceField(choices=["coordinates", "geocoder"])


class RouteSchema(serializers.Serializer[Any]):
    distance_miles = serializers.FloatField()
    duration_hours = serializers.FloatField()
    bbox = serializers.ListField(
        child=serializers.FloatField(),
        min_length=4,
        max_length=4,
        help_text="[west, south, east, north] in decimal degrees.",
    )
    polyline = serializers.CharField(help_text="Encoded polyline, precision 5.")


class VehicleSchema(serializers.Serializer[Any]):
    range_miles = serializers.FloatField()
    mpg = serializers.FloatField()
    tank_gallons = serializers.FloatField()
    start_fuel_gallons = serializers.FloatField()


class StationSchema(serializers.Serializer[Any]):
    id = serializers.IntegerField(help_text="OPIS truckstop ID.")
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    lat = serializers.FloatField()
    lng = serializers.FloatField()
    location_precision = serializers.ChoiceField(choices=["town"])


class FuelStopSchema(serializers.Serializer[Any]):
    sequence = serializers.IntegerField()
    station = StationSchema()
    mile_marker = serializers.FloatField()
    off_route_miles = serializers.FloatField()
    price_per_gallon = serializers.FloatField()
    gallons = serializers.FloatField()
    cost = serializers.FloatField()
    fuel_on_arrival_gallons = serializers.FloatField()


class SummarySchema(serializers.Serializer[Any]):
    total_gallons = serializers.FloatField()
    total_fuel_cost = serializers.FloatField()
    average_price_per_gallon = serializers.FloatField(allow_null=True)
    stops = serializers.IntegerField()
    stations_considered = serializers.IntegerField()


class MapSchema(serializers.Serializer[Any]):
    geojson = serializers.JSONField(
        help_text="GeoJSON FeatureCollection: route, start, finish, stops."
    )
    view_url = serializers.CharField()


class RoutePlanDataSchema(serializers.Serializer[Any]):
    start = LocationSchema()
    finish = LocationSchema()
    route = RouteSchema()
    vehicle = VehicleSchema()
    fuel_stops = FuelStopSchema(many=True)
    summary = SummarySchema()
    map = MapSchema()


class UnitsSchema(serializers.Serializer[Any]):
    distance = serializers.CharField()
    volume = serializers.CharField()
    currency = serializers.CharField()


class MetaSchema(serializers.Serializer[Any]):
    dataset_version = serializers.IntegerField()
    algorithm = serializers.CharField()
    routing_provider = serializers.CharField()
    units = UnitsSchema()
    trace = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        help_text="Only with X-Debug-Trace: true where enabled.",
    )


class LinksSchema(serializers.Serializer[Any]):
    self = serializers.CharField()


class RoutePlanResponseSerializer(serializers.Serializer[Any]):
    success = serializers.BooleanField()
    message = serializers.CharField()
    data = RoutePlanDataSchema()  # type: ignore[assignment]  # contract key; DRF pops declared fields
    meta = MetaSchema()
    links = LinksSchema()

    class Meta:
        ref_name = "RoutePlanResponse"


class FieldErrorSchema(serializers.Serializer[Any]):
    field = serializers.CharField()
    code = serializers.ChoiceField(choices=[code.value for code in FieldErrorCode])
    message = serializers.CharField()


class ErrorResponseSerializer(serializers.Serializer[Any]):
    success = serializers.BooleanField()
    code = serializers.ChoiceField(choices=[code.value for code in ErrorCode])
    message = serializers.CharField()
    errors = FieldErrorSchema(many=True, required=False)  # type: ignore[assignment]  # contract key
    request_id = serializers.CharField()

    class Meta:
        ref_name = "ErrorResponse"


def _error(description: str) -> OpenApiResponse:
    return OpenApiResponse(ErrorResponseSerializer, description=description)


ROUTE_PLAN_SCHEMA = extend_schema(
    operation_id="getRoutePlan",
    summary="Plan a route with cost-optimal fuel stops",
    description=(
        "Returns the driving route between two US locations, the cheapest fuel stops for a "
        "500-mile, 10-MPG vehicle (50-gallon tank) and the total fuel cost. "
        "Cache classification: cacheable-public. Bodies are deterministic; ETag is a hash of "
        "the body; If-None-Match / If-Modified-Since return 304 without recomputing. "
        "Rate limited per client IP (RateLimit-* headers)."
    ),
    tags=["route-plans"],
    parameters=[
        OpenApiParameter(
            "start",
            str,
            required=True,
            description="'lat,lng' in decimal degrees or a US place name (1-200 chars).",
        ),
        OpenApiParameter("finish", str, required=True, description="Same format as start."),
        OpenApiParameter(
            "start_fuel_gallons",
            float,
            description="Fuel in the tank at departure, 0-50. Default 50 (full).",
        ),
        OpenApiParameter(
            "corridor_miles",
            float,
            description="Maximum station distance from the route, 1-25. Default 10.",
        ),
        OpenApiParameter(
            "cv", int, description="Optional positive integer cache-version hint; ignored."
        ),
    ],
    responses={
        200: RoutePlanResponseSerializer,
        304: OpenApiResponse(description="Not modified (empty body)."),
        404: _error("Unknown URL."),
        405: _error("Method not allowed."),
        406: _error("Accept excludes application/json."),
        422: _error(
            "VALIDATION_FAILED, LOCATION_NOT_FOUND, LOCATION_OUTSIDE_USA, SAME_START_AND_FINISH, "
            "ROUTE_NOT_FOUND or NO_FUEL_STATION_IN_RANGE."
        ),
        429: _error("RATE_LIMIT_EXCEEDED (Retry-After header)."),
        500: _error("INTERNAL_ERROR."),
        502: _error("ROUTING_PROVIDER_ERROR."),
        503: _error("ROUTING_PROVIDER_UNAVAILABLE or SERVICE_UNAVAILABLE."),
        504: _error("ROUTING_PROVIDER_TIMEOUT."),
    },
    extensions={"x-cache-classification": "cacheable-public"},
)
