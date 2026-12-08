"""Plan a route with cost-optimal fuel stops (spec §6.1). Orchestration only (02 §2.4)."""

from typing import Final

from apps.core.timing import timed
from apps.route_plans.domain.dto import (
    FuelStop,
    RoutePlan,
    RoutePlanQuery,
    StationCandidate,
    Vehicle,
)
from apps.route_plans.domain.errors import (
    RouteNotFoundError,
    RoutingProviderError,
    SameStartAndFinishError,
)
from apps.route_plans.domain.geometry import (
    cumulative_miles,
    decode_polyline,
    haversine_miles,
    mile_marker,
    simplify,
)
from apps.route_plans.domain.optimizer import StationPoint, optimize_fuel
from apps.route_plans.domain.ports import (
    DatasetVersionReader,
    FuelStationRepository,
    RoutingProvider,
)
from apps.route_plans.services.location_resolver import LocationResolver

SAME_PLACE_MILES: Final = 0.1
SIMPLIFY_TOLERANCE_M: Final = 100.0
MONEY_DECIMALS: Final = 2


class RoutePlannerService:
    def __init__(
        self,
        *,
        resolver: LocationResolver,
        routing: RoutingProvider,
        stations: FuelStationRepository,
        versions: DatasetVersionReader,
    ) -> None:
        self._resolver = resolver
        self._routing = routing
        self._stations = stations
        self._versions = versions

    def plan(self, query: RoutePlanQuery) -> RoutePlan:
        dataset_version = self._versions.current().version
        start = self._resolver.resolve(query.start, "start")
        finish = self._resolver.resolve(query.finish, "finish")
        if haversine_miles(start.point, finish.point) < SAME_PLACE_MILES:
            raise SameStartAndFinishError

        with timed("routing"):
            route = self._routing.route(start.point, finish.point)
        if route is None:
            raise RouteNotFoundError

        try:
            points = decode_polyline(route.polyline)
        except (IndexError, ValueError) as exc:
            raise RoutingProviderError from exc
        line = (
            simplify(points, SIMPLIFY_TOLERANCE_M)
            if len(points) >= 2
            else [start.point, finish.point]
        )
        cumulative = cumulative_miles(line, route.distance_miles)

        with timed("db"):
            matches = self._stations.find_along_route(line, query.corridor_miles)
        candidates = sorted(
            (
                StationCandidate(
                    opis_id=m.opis_id,
                    name=m.name,
                    address=m.address,
                    city=m.city,
                    state=m.state,
                    price=m.price,
                    latitude=m.latitude,
                    longitude=m.longitude,
                    location_precision=m.location_precision,
                    mile_marker=mile_marker(cumulative, m.segment_index, m.segment_fraction),
                    off_route_miles=m.off_route_miles,
                )
                for m in matches
            ),
            key=lambda c: (c.mile_marker, c.price, c.opis_id),
        )

        vehicle = Vehicle(start_fuel_gallons=query.start_fuel_gallons)
        with timed("optimize"):
            purchases = optimize_fuel(
                route.distance_miles,
                [StationPoint(c.mile_marker, c.price) for c in candidates],
                range_miles=vehicle.range_miles,
                mpg=vehicle.mpg,
                tank_gallons=vehicle.tank_gallons,
                start_fuel_gallons=vehicle.start_fuel_gallons,
                near_start_miles=query.corridor_miles,
            )
        stops = tuple(
            FuelStop(
                sequence=sequence,
                station=candidates[p.station_index],
                gallons=p.gallons,
                cost=round(p.gallons * candidates[p.station_index].price, MONEY_DECIMALS),
                fuel_on_arrival_gallons=p.fuel_on_arrival,
            )
            for sequence, p in enumerate(purchases, start=1)
        )
        return RoutePlan(
            start=start,
            finish=finish,
            route=route,
            map_line=tuple(line),
            vehicle=vehicle,
            stops=stops,
            total_gallons=sum(stop.gallons for stop in stops),
            total_cost=round(sum(stop.cost for stop in stops), MONEY_DECIMALS),
            stations_considered=len(candidates),
            dataset_version=dataset_version,
            candidates=tuple(candidates),
        )
