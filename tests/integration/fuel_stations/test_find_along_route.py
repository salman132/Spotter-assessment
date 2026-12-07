from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import connection

from apps.fuel_stations.models import FuelStation
from apps.fuel_stations.read_repositories import (
    CANDIDATE_SQL,
    PostgisBoundaryRepository,
    PostgisFuelStationRepository,
    line_wkt,
)
from apps.route_plans.domain.dto import GeoPoint

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

# North along longitude -100 from 40N to 41N, then east along 41N to -99.
LINE = [GeoPoint(40.0, -100.0), GeoPoint(41.0, -100.0), GeoPoint(41.0, -99.0)]
MILES_PER_DEGREE_LNG_AT_40_5 = 52.6


def station(opis_id: int, lat: float, lng: float, price: str = "3.100") -> None:
    FuelStation.objects.create(
        opis_id=opis_id,
        name=f"S{opis_id}",
        address="I-1",
        city="Town",
        state="NE",
        rack_id=1,
        retail_price=Decimal(price),
        latitude=lat,
        longitude=lng,
        location_source="gazetteer-place",
        location_precision="town",
    )


def test_returns_only_stations_within_corridor() -> None:
    station(1, 40.5, -100.05)
    station(2, 41.05, -99.5)
    station(3, 45.0, -90.0)
    matches = PostgisFuelStationRepository().find_along_route(LINE, corridor_miles=10)
    assert sorted(m.opis_id for m in matches) == [1, 2]


def test_assigns_each_station_to_its_nearest_segment() -> None:
    station(1, 40.5, -100.05)
    station(2, 41.05, -99.5)
    by_id = {m.opis_id: m for m in PostgisFuelStationRepository().find_along_route(LINE, 10)}
    assert by_id[1].segment_index == 1
    assert by_id[2].segment_index == 2
    assert by_id[1].segment_fraction == pytest.approx(0.5, abs=0.01)
    assert by_id[2].segment_fraction == pytest.approx(0.5, abs=0.01)


def test_off_route_distance_in_miles() -> None:
    station(1, 40.5, -100.0 + 5 / MILES_PER_DEGREE_LNG_AT_40_5)
    (match,) = PostgisFuelStationRepository().find_along_route(LINE, corridor_miles=10)
    assert match.off_route_miles == pytest.approx(5.0, rel=0.02)


def test_price_is_returned_as_float_with_station_details() -> None:
    station(1, 40.5, -100.05, price="3.0073")
    (match,) = PostgisFuelStationRepository().find_along_route(LINE, corridor_miles=10)
    assert isinstance(match.price, float)
    assert match.price == pytest.approx(3.0073)
    assert (match.name, match.state, match.location_precision) == ("S1", "NE", "town")


def test_line_wkt_uses_lng_lat_order() -> None:
    assert line_wkt(LINE[:2]) == "LINESTRING(-100.0 40.0,-100.0 41.0)"


def test_line_needs_two_points() -> None:
    with pytest.raises(ValueError, match="two points"):
        line_wkt(LINE[:1])


def test_candidate_query_can_use_the_gist_index() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL enable_seqscan = off")
        cursor.execute(
            "EXPLAIN " + CANDIDATE_SQL, {"wkt": line_wkt(LINE), "corridor_metres": 16093.44}
        )
        plan = "\n".join(row[0] for row in cursor.fetchall())
    assert "fuel_stations_location_gist" in plan


@pytest.fixture
def boundary() -> PostgisBoundaryRepository:
    call_command("import_us_boundary")
    return PostgisBoundaryRepository()


@pytest.mark.parametrize(
    ("point", "inside"),
    [
        (GeoPoint(41.8781, -87.6298), True),  # Chicago
        (GeoPoint(61.2181, -149.9003), True),  # Anchorage
        (GeoPoint(43.6532, -79.3832), False),  # Toronto
        (GeoPoint(45.5019, -73.5674), False),  # Montreal
        (GeoPoint(25.6866, -100.3161), False),  # Monterrey
        (GeoPoint(51.5072, -0.1276), False),  # London
    ],
)
def test_boundary_covers_us_points_only(
    boundary: PostgisBoundaryRepository, point: GeoPoint, inside: bool
) -> None:
    assert boundary.covers(point) is inside


def test_database_sessions_disable_jit() -> None:
    # JIT compilation added ~7 ms to the coast-to-coast candidate query (ADR 0002).
    with connection.cursor() as cursor:
        cursor.execute("SHOW jit")
        assert cursor.fetchone() == ("off",)
