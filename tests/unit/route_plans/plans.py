"""A ready-made RoutePlan for renderer and representation tests."""

from apps.route_plans.domain.dto import (
    FuelStop,
    GeoPoint,
    ResolvedLocation,
    Route,
    RoutePlan,
    RoutePlanQuery,
    StationCandidate,
    Vehicle,
)

QUERY = RoutePlanQuery(
    start="chicago, il", finish="39.7392,-104.9903", start_fuel_gallons=50.0, corridor_miles=10.0
)


def sample_plan(version: int = 3) -> RoutePlan:
    station = StationCandidate(
        opis_id=20,
        name="PILOT TRAVEL CENTER #1243",
        address="I-80, EXIT 27",
        city="Joliet",
        state="IL",
        price=3.18949,
        latitude=41.525031,
        longitude=-88.081725,
        location_precision="town",
        mile_marker=403.2149,
        off_route_miles=0.84,
    )
    return RoutePlan(
        start=ResolvedLocation(
            "chicago, il", "Chicago, IL, USA", GeoPoint(41.87897, -87.66063), "geocoder"
        ),
        finish=ResolvedLocation(
            "39.7392,-104.9903", "39.73920,-104.99030", GeoPoint(39.7392, -104.9903), "coordinates"
        ),
        route=Route(
            "a~l~Fjk~uO", 1004.123, 19.1234, (-105.018372, 39.738459, -87.629742, 41.905652)
        ),
        map_line=(
            GeoPoint(41.87897, -87.66063),
            GeoPoint(40.8, -96.7),
            GeoPoint(39.7392, -104.9903),
        ),
        vehicle=Vehicle(start_fuel_gallons=50.0),
        stops=(FuelStop(1, station, 50.412, 160.79, 9.678),),
        total_gallons=50.412,
        total_cost=160.79,
        stations_considered=87,
        dataset_version=version,
    )
