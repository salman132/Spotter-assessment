"""Composition root: the only place adapters are wired to ports (02 §3)."""

from concurrent.futures import ThreadPoolExecutor
from functools import cache

from django.conf import settings
from django.utils import timezone

from apps.core.cache import CacheGuard, SingleFlight
from apps.core.http import get_http_client
from apps.core.resilience import CircuitBreaker
from apps.fuel_stations.read_repositories import (
    PostgisBoundaryRepository,
    PostgisFuelStationRepository,
)
from apps.fuel_stations.repositories import DatasetVersionRepository
from apps.fuel_stations.version_store import DatasetVersionStore
from apps.route_plans.api.representation import RoutePlanRenderer, RoutePlanRepresentationService
from apps.route_plans.infrastructure.caching import (
    CachingGeocodingProvider,
    CachingRepresentationStore,
    CachingRoutingProvider,
)
from apps.route_plans.infrastructure.ors import OrsGeocodingProvider, OrsRoutingProvider
from apps.route_plans.services.location_resolver import LocationResolver
from apps.route_plans.services.route_planner import RoutePlannerService

BREAKER_FAILURES = 5
BREAKER_RESET_S = 30.0
CACHE_BREAKER_FAILURES = 3
CACHE_BREAKER_RESET_S = 15.0
# Start and finish are geocoded concurrently; gunicorn serves at most WEB_THREADS requests
# per process, each needing one extra worker for the duration of a geocode.
GEOCODE_WORKERS = 8


@cache
def build_representation_service() -> RoutePlanRepresentationService:
    client = get_http_client()
    geocoder = OrsGeocodingProvider(
        client=client,
        api_key=settings.ORS_API_KEY,
        base_url=settings.ORS_BASE_URL,
        breaker=CircuitBreaker(BREAKER_FAILURES, BREAKER_RESET_S),
    )
    routing = OrsRoutingProvider(
        profile=settings.ORS_PROFILE,
        client=client,
        api_key=settings.ORS_API_KEY,
        base_url=settings.ORS_BASE_URL,
        breaker=CircuitBreaker(BREAKER_FAILURES, BREAKER_RESET_S),
    )
    guard = CacheGuard(CircuitBreaker(CACHE_BREAKER_FAILURES, CACHE_BREAKER_RESET_S))
    flight = SingleFlight(guard)
    versions = DatasetVersionStore(DatasetVersionRepository())
    planner = RoutePlannerService(
        resolver=LocationResolver(
            CachingGeocodingProvider(geocoder, guard),
            PostgisBoundaryRepository(),
            ThreadPoolExecutor(max_workers=GEOCODE_WORKERS, thread_name_prefix="geocode"),
        ),
        routing=CachingRoutingProvider(routing, guard, flight),
        stations=PostgisFuelStationRepository(),
        versions=versions,
    )
    return RoutePlanRepresentationService(
        planner=planner,
        store=CachingRepresentationStore(guard),
        versions=versions,
        renderer=RoutePlanRenderer(),
        clock=timezone.now,
        coalescer=flight,
    )
