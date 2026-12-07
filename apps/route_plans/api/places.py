"""`GET /api/v1/places/`: towns with fuel stations, for search suggestions (cacheable-public)."""

import contextlib
from typing import Any, Final

from django.conf import settings
from django.http import HttpResponse
from django.utils import timezone
from django.utils.http import http_date
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail, ValidationError
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.core.cache import CacheGuard, CacheUnavailableError, cache_key
from apps.core.context import set_cache_outcome
from apps.core.envelope import dumps, success_body
from apps.core.resilience import CircuitBreaker
from apps.fuel_stations.read_repositories import StationTownRepository
from apps.fuel_stations.repositories import DatasetVersionRepository
from apps.fuel_stations.version_store import DatasetVersionStore
from apps.route_plans.api.representation import Representation, make_etag
from apps.route_plans.api.schema import ErrorResponseSerializer
from apps.route_plans.api.views import CACHE_CONTROL, VARY
from apps.route_plans.infrastructure.caching import CachingRepresentationStore

PATH: Final = "/api/v1/places/"
MESSAGE: Final = "Places listed."
_store = CachingRepresentationStore(CacheGuard(CircuitBreaker(3, 15.0)))


class PlacesDataSchema(serializers.Serializer[Any]):
    places = serializers.ListField(child=serializers.CharField(), help_text='"City, ST" names.')


class PlacesMetaSchema(serializers.Serializer[Any]):
    count = serializers.IntegerField()
    dataset_version = serializers.IntegerField()


class PlacesLinksSchema(serializers.Serializer[Any]):
    self = serializers.CharField()


class PlacesResponseSerializer(serializers.Serializer[Any]):
    success = serializers.BooleanField()
    message = serializers.CharField()
    data = PlacesDataSchema()  # type: ignore[assignment]  # contract key; DRF pops declared fields
    meta = PlacesMetaSchema()
    links = PlacesLinksSchema()

    class Meta:
        ref_name = "PlacesResponse"


def _build(dataset_version: int) -> Representation:
    towns = StationTownRepository().towns()
    body = dumps(
        success_body(
            MESSAGE,
            {"places": towns},
            {"count": len(towns), "dataset_version": dataset_version},
            {"self": PATH},
        )
    )
    return Representation(body, make_etag(body), timezone.now().replace(microsecond=0))


class PlacesView(APIView):
    @extend_schema(
        operation_id="listPlaces",
        summary="Towns that have fuel stations",
        description="Distinct 'City, ST' names from the fuel price dataset, sorted; used for "
        "search suggestions. Any US place is accepted by route-plans, not only these. "
        "Cache classification: cacheable-public; ETag and 304 as for route plans.",
        tags=["route-plans"],
        responses={
            200: PlacesResponseSerializer,
            304: OpenApiResponse(description="Not modified (empty body)."),
            422: OpenApiResponse(ErrorResponseSerializer, description="UNKNOWN_PARAMETER."),
        },
        extensions={"x-cache-classification": "cacheable-public"},
    )
    def get(self, request: Request) -> HttpResponse:
        if request.query_params:
            raise ValidationError(
                {
                    name: [ErrorDetail("Unknown parameter.", code="unknown_parameter")]
                    for name in sorted(request.query_params)
                }
            )
        version = DatasetVersionStore(DatasetVersionRepository()).current().version
        key = cache_key(
            "places", version, [("representation", str(settings.REPRESENTATION_VERSION))]
        )
        try:
            representation = _store.get(key)
            outcome = "HIT"
        except CacheUnavailableError:
            representation, outcome = None, "BYPASS"
        if representation is None:
            representation = _build(version)
            if outcome != "BYPASS":
                outcome = "MISS"
                with contextlib.suppress(CacheUnavailableError):
                    _store.put(key, representation)
        set_cache_outcome(outcome)

        etag_header = request.headers.get("If-None-Match", "")
        not_modified = any(
            tag.strip().removeprefix("W/") in (representation.etag, "*")
            for tag in etag_header.split(",")
            if tag.strip()
        )
        response = (
            HttpResponse(status=304)
            if not_modified
            else HttpResponse(representation.body, content_type="application/json")
        )
        response["ETag"] = representation.etag
        response["Last-Modified"] = http_date(representation.last_modified.timestamp())
        response["Cache-Control"] = CACHE_CONTROL
        response["Vary"] = VARY
        response["X-Resource-Version"] = str(version)
        response["X-Cache"] = outcome
        return response
