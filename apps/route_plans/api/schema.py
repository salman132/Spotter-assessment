"""Documentation-only serializers that describe the contract in OpenAPI (01 §16).

They mirror RoutePlanRenderer and the error envelope exactly; API tests validate real
responses against the generated document, so drift fails the build.
"""

from typing import Any

from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
)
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
        help_text=(
            "GeoJSON FeatureCollection: route, start, finish and fuel_stop features; with "
            "include=stations, also a station feature for every other station considered."
        )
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


def _header(name: str, description: str, statuses: list[int], kind: type = str) -> OpenApiParameter:
    return OpenApiParameter(
        name, kind, OpenApiParameter.HEADER, description=description, response=statuses
    )


ANY_STATUS = [200, 304, 400, 404, 405, 406, 422, 429, 500, 502, 503, 504]
RESPONSE_HEADERS = [
    _header("X-Request-ID", "Echoed or generated request ID.", ANY_STATUS),
    _header("X-Trace-ID", "32-hex W3C trace ID.", ANY_STATUS),
    _header("X-Service", "Always route-planner.", ANY_STATUS),
    _header("ETag", "Strong ETag: first 32 hex of SHA-256 of the body, quoted.", [200, 304]),
    _header("Last-Modified", "When this representation was generated (HTTP-date).", [200, 304]),
    _header(
        "Cache-Control",
        "public, max-age=300, must-revalidate; no-store with X-Debug-Trace.",
        [200, 304],
    ),
    _header("Vary", "Accept, Accept-Encoding.", [200, 304]),
    _header("X-Resource-Version", "Fuel dataset version.", [200, 304], int),
    _header("X-Cache", "HIT, MISS or BYPASS.", [200, 304]),
    _header("Server-Timing", "cache, geocode, routing, db, optimize, total (ms).", [200]),
    _header("RateLimit-Limit", "Requests allowed per minute.", [200, 429], int),
    _header("RateLimit-Remaining", "Requests left in the current window.", [200, 429], int),
    _header("RateLimit-Reset", "Unix time when the window resets.", [200, 429], int),
    _header("Retry-After", "Seconds until a new request is accepted.", [429], int),
]

EXAMPLE_QUERY = (
    "?corridor_miles=10.00&finish=39.7392%2C-104.9903&start=chicago%2C+il&start_fuel_gallons=50.00"
)
EXAMPLE_SELF_URL = "/api/v1/route-plans/" + EXAMPLE_QUERY
EXAMPLE_MAP_URL = "/map/" + EXAMPLE_QUERY

SUCCESS_EXAMPLE = OpenApiExample(
    "Chicago to Denver",
    value={
        "success": True,
        "message": "Route plan computed successfully.",
        "data": {
            "start": {
                "query": "chicago, il",
                "label": "Chicago, IL, USA",
                "lat": 41.87897,
                "lng": -87.66063,
                "resolved_by": "geocoder",
            },
            "finish": {
                "query": "39.7392,-104.9903",
                "label": "39.73920,-104.99030",
                "lat": 39.7392,
                "lng": -104.9903,
                "resolved_by": "coordinates",
            },
            "route": {
                "distance_miles": 1002.5,
                "duration_hours": 19.1,
                "bbox": [-105.01837, 39.73846, -87.62974, 41.90565],
                "polyline": "a~l~Fjk~uO...",
            },
            "vehicle": {
                "range_miles": 500.0,
                "mpg": 10.0,
                "tank_gallons": 50.0,
                "start_fuel_gallons": 50.0,
            },
            "fuel_stops": [
                {
                    "sequence": 1,
                    "station": {
                        "id": 1234,
                        "name": "AKAL TRAVEL CENTER",
                        "address": "I-80, EXIT 420",
                        "city": "Waco",
                        "state": "NE",
                        "lat": 40.89611,
                        "lng": -97.46205,
                        "location_precision": "town",
                    },
                    "mile_marker": 556.7,
                    "off_route_miles": 0.6,
                    "price_per_gallon": 2.799,
                    "gallons": 44.59,
                    "cost": 124.8,
                    "fuel_on_arrival_gallons": 5.67,
                }
            ],
            "summary": {
                "total_gallons": 50.26,
                "total_fuel_cost": 141.35,
                "average_price_per_gallon": 2.812,
                "stops": 2,
                "stations_considered": 200,
            },
            "map": {
                "geojson": {"type": "FeatureCollection", "features": []},
                "view_url": EXAMPLE_MAP_URL,
            },
        },
        "meta": {
            "dataset_version": 2,
            "algorithm": "greedy-min-cost-v1",
            "routing_provider": "openrouteservice",
            "units": {"distance": "mile", "volume": "gallon", "currency": "USD"},
        },
        "links": {"self": EXAMPLE_SELF_URL},
    },
    response_only=True,
    status_codes=["200"],
)
VALIDATION_EXAMPLE = OpenApiExample(
    "Missing start",
    value={
        "success": False,
        "code": "VALIDATION_FAILED",
        "message": "One or more validation errors occurred.",
        "errors": [
            {"field": "start", "code": "REQUIRED", "message": "This parameter is required."}
        ],
        "request_id": "6ef61d68-f86b-46b5-a4dd-b90b42dcb8a7",
    },
    response_only=True,
    status_codes=["422"],
)


def _error(description: str) -> OpenApiResponse:
    return OpenApiResponse(
        ErrorResponseSerializer,
        description=description,
        examples=[VALIDATION_EXAMPLE] if "VALIDATION_FAILED" in description else None,
    )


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
            {"type": "string", "minLength": 1, "maxLength": 200},
            required=True,
            description="'lat,lng' in decimal degrees or a US place name.",
        ),
        OpenApiParameter(
            "finish",
            {"type": "string", "minLength": 1, "maxLength": 200},
            required=True,
            description="Same format as start.",
        ),
        OpenApiParameter(
            "start_fuel_gallons",
            {"type": "number", "minimum": 0, "maximum": 50, "default": 50},
            description="Fuel in the tank at departure (gallons); 50 is a full tank.",
        ),
        OpenApiParameter(
            "corridor_miles",
            {"type": "number", "minimum": 1, "maximum": 25, "default": 10},
            description="Maximum distance of a station from the route (miles).",
        ),
        OpenApiParameter(
            "include",
            {"type": "string", "enum": ["stations"]},
            description=(
                "Opt-in extras. `stations` adds a `station` GeoJSON feature for every other "
                "station considered (name, city, state, price, mile marker) so a map can show "
                "the alternatives; it roughly doubles the body, so leave it out otherwise."
            ),
        ),
        OpenApiParameter(
            "cv",
            {"type": "integer", "minimum": 1},
            description="Optional cache-version hint; ignored for caching.",
        ),
        *RESPONSE_HEADERS,
    ],
    responses={
        200: OpenApiResponse(
            RoutePlanResponseSerializer, description="Route plan.", examples=[SUCCESS_EXAMPLE]
        ),
        304: OpenApiResponse(description="Not modified (empty body)."),
        400: _error("BAD_REQUEST: malformed at the HTTP level (e.g. a disallowed Host)."),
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
