import pytest

from apps.route_plans.domain.dto import GeocodeResult, GeoPoint, Route, RoutePlanQuery
from apps.route_plans.domain.errors import (
    NoFuelStationInRangeError,
    RouteNotFoundError,
    RoutingProviderError,
    SameStartAndFinishError,
)
from apps.route_plans.services.location_resolver import LocationResolver
from apps.route_plans.services.route_planner import RoutePlannerService
from tests.unit.route_plans.fakes import (
    EXECUTOR,
    FakeBoundary,
    FakeGeocoder,
    FakeRouting,
    FakeStations,
    FakeVersions,
    RendezvousGeocoder,
    match,
    straight_route,
)

START, FINISH = GeoPoint(40.0, -100.0), GeoPoint(40.0, -90.0)


def query(start_fuel: float = 50.0, corridor: float = 10.0) -> RoutePlanQuery:
    return RoutePlanQuery("40,-100", "40,-90", start_fuel, corridor)


def planner(
    route: Route | None,
    stations: FakeStations,
    routing: FakeRouting | None = None,
    geocoder: FakeGeocoder | None = None,
) -> RoutePlannerService:
    return RoutePlannerService(
        resolver=LocationResolver(geocoder or FakeGeocoder(), FakeBoundary(), EXECUTOR),
        routing=routing or FakeRouting(route),
        stations=stations,
        versions=FakeVersions(version=3),
    )


def test_plan_uses_true_mile_markers_and_the_optimizer() -> None:
    stations = FakeStations([match(1, fraction=0.1, price=4.0), match(2, fraction=0.5, price=3.0)])
    plan = planner(straight_route(600, START, FINISH), stations).plan(query())
    (stop,) = plan.stops
    assert stop.station.opis_id == 2
    assert stop.station.mile_marker == pytest.approx(300.0)
    assert stop.sequence == 1
    assert stop.gallons == pytest.approx(10.0)
    assert stop.cost == pytest.approx(30.0)
    assert stop.fuel_on_arrival_gallons == pytest.approx(20.0)
    assert plan.total_gallons == pytest.approx(10.0)
    assert plan.total_cost == pytest.approx(30.0)
    assert plan.stations_considered == 2
    assert plan.dataset_version == 3
    assert plan.vehicle.start_fuel_gallons == 50.0


def test_short_trip_returns_plan_without_stops() -> None:
    plan = planner(straight_route(30, START, FINISH), FakeStations()).plan(query())
    assert plan.stops == ()
    assert plan.total_cost == 0.0


def test_routing_called_exactly_once() -> None:
    routing = FakeRouting(straight_route(30, START, FINISH))
    planner(None, FakeStations(), routing).plan(query())
    assert routing.calls == [(START, FINISH)]


def test_same_start_and_finish_rejected() -> None:
    service = planner(straight_route(1, START, START), FakeStations())
    with pytest.raises(SameStartAndFinishError):
        service.plan(RoutePlanQuery("40,-100", "40.0001,-100", 50, 10))


def test_route_none_raises_route_not_found() -> None:
    with pytest.raises(RouteNotFoundError):
        planner(None, FakeStations()).plan(query())


def test_gap_beyond_range_raises_no_fuel_station_in_range() -> None:
    with pytest.raises(NoFuelStationInRangeError):
        planner(straight_route(1200, START, FINISH), FakeStations()).plan(query())


def test_corrupt_polyline_becomes_routing_provider_error() -> None:
    broken = Route(polyline="_p~iF", distance_miles=100, duration_hours=2, bbox=(0, 0, 1, 1))
    with pytest.raises(RoutingProviderError):
        planner(broken, FakeStations()).plan(query())


def test_candidates_are_ordered_by_mile_then_price() -> None:
    stations = FakeStations([match(3, 0.5, 3.0), match(1, 0.2, 3.5), match(2, 0.5, 2.9)])
    plan = planner(straight_route(1000, START, FINISH), stations).plan(
        query(start_fuel=0, corridor=250)
    )
    assert next(s.station.opis_id for s in plan.stops) == 1


def test_plan_keeps_every_candidate_for_the_map() -> None:
    stations = FakeStations([match(1, fraction=0.1, price=4.0), match(2, fraction=0.5, price=3.0)])
    plan = planner(straight_route(600, START, FINISH), stations).plan(query())
    assert [c.opis_id for c in plan.candidates] == [1, 2]
    assert len(plan.candidates) == plan.stations_considered


def test_plan_geocodes_start_and_finish_concurrently() -> None:
    geocoder = RendezvousGeocoder(
        {
            "start town, ne": GeocodeResult(START, "Start Town, NE, USA", "USA", "NE"),
            "finish town, il": GeocodeResult(FINISH, "Finish Town, IL, USA", "USA", "IL"),
        }
    )
    places = RoutePlanQuery("start town, ne", "finish town, il", 50.0, 10.0)
    plan = planner(straight_route(30, START, FINISH), FakeStations(), geocoder=geocoder).plan(
        places
    )
    assert (plan.start.point, plan.finish.point) == (START, FINISH)
