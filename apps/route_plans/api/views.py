"""HTTP boundary for route plans: maps requests to the DTO and results to responses only."""

from datetime import UTC, datetime
from typing import Final

from django.conf import settings
from django.http import HttpResponse
from django.utils.http import http_date, parse_http_date_safe
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.core.context import set_cache_outcome
from apps.core.timing import current_timings
from apps.route_plans.api.representation import with_debug_trace
from apps.route_plans.api.schema import ROUTE_PLAN_SCHEMA
from apps.route_plans.api.serializers import RoutePlanQuerySerializer
from apps.route_plans.container import build_representation_service

CACHE_CONTROL: Final = "public, max-age=300, must-revalidate"
NO_STORE: Final = "no-store"
VARY: Final = "Accept, Accept-Encoding"


def _if_modified_since(value: str | None) -> datetime | None:
    timestamp = parse_http_date_safe(value) if value else None
    return datetime.fromtimestamp(timestamp, tz=UTC) if timestamp is not None else None


class RoutePlanView(APIView):
    @ROUTE_PLAN_SCHEMA
    def get(self, request: Request) -> HttpResponse:
        serializer = RoutePlanQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        result = build_representation_service().get(
            serializer.to_query(),
            if_none_match=request.headers.get("If-None-Match"),
            if_modified_since=_if_modified_since(request.headers.get("If-Modified-Since")),
        )
        set_cache_outcome(result.cache)

        representation = result.representation
        debug = settings.DEBUG_TRACE_ENABLED and request.headers.get("X-Debug-Trace") == "true"
        if result.not_modified and not debug:
            response = HttpResponse(status=304)
        elif debug:
            body = with_debug_trace(representation.body, current_timings().as_trace())
            response = HttpResponse(body, content_type="application/json")
        else:
            response = HttpResponse(representation.body, content_type="application/json")
        response["ETag"] = representation.etag
        response["Last-Modified"] = http_date(representation.last_modified.timestamp())
        response["Cache-Control"] = NO_STORE if debug else CACHE_CONTROL
        response["Vary"] = VARY
        response["X-Resource-Version"] = str(result.dataset_version)
        response["X-Cache"] = result.cache
        return response
