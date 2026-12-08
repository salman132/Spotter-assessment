"""Route-plan endpoint wired with in-memory fakes (no network, no Redis)."""

from datetime import UTC, datetime

from apps.route_plans.api.representation import (
    InMemoryRepresentationStore,
    RoutePlanRenderer,
    RoutePlanRepresentationService,
)
from apps.route_plans.domain.dto import GeocodeResult, GeoPoint
from apps.route_plans.services.location_resolver import LocationResolver
from apps.route_plans.services.route_planner import RoutePlannerService
from tests.unit.route_plans.fakes import (
    EXECUTOR,
    FakeBoundary,
    FakeGeocoder,
    FakeRouting,
    FakeStations,
    FakeVersions,
    match,
    straight_route,
)

URL = "/api/v1/route-plans/"
CHICAGO = GeoPoint(41.87897, -87.66063)
DENVER = GeoPoint(39.7392, -104.9903)


class Wiring:
    def __init__(self) -> None:
        self.geocoder = FakeGeocoder(
            {"chicago, il": GeocodeResult(CHICAGO, "Chicago, IL, USA", "USA")}
        )
        self.boundary = FakeBoundary(outside=[GeoPoint(-87.6298, 41.87811)])
        self.routing = FakeRouting(straight_route(1004.1, CHICAGO, DENVER))
        self.stations = FakeStations([match(1, 0.1, 3.5), match(2, 0.45, 3.1), match(3, 0.9, 3.3)])
        self.store = InMemoryRepresentationStore()

    def service(self) -> RoutePlanRepresentationService:
        versions = FakeVersions(3)
        planner = RoutePlannerService(
            resolver=LocationResolver(self.geocoder, self.boundary, EXECUTOR),
            routing=self.routing,
            stations=self.stations,
            versions=versions,
        )
        return RoutePlanRepresentationService(
            planner=planner,
            store=self.store,
            versions=versions,
            renderer=RoutePlanRenderer(),
            clock=lambda: datetime(2026, 12, 7, 10, tzinfo=UTC),
        )
