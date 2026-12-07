from decimal import Decimal

import pytest

from apps.fuel_stations.models import FuelStation
from apps.fuel_stations.read_repositories import StationTownRepository

pytestmark = [pytest.mark.integration, pytest.mark.django_db]


def station(opis_id: int, city: str, state: str) -> None:
    FuelStation.objects.create(
        opis_id=opis_id,
        name="S",
        address="I-1",
        city=city,
        state=state,
        rack_id=1,
        retail_price=Decimal("3.1"),
        latitude=30.0,
        longitude=-97.0,
        location_source="gazetteer-place",
        location_precision="town",
    )


def test_towns_are_distinct_sorted_and_formatted() -> None:
    station(1, "Waco", "TX")
    station(2, "Waco", "TX")
    station(3, "Waco", "NE")
    station(4, "Big Cabin", "OK")
    station(5, "BIG CABIN", "OK")
    assert StationTownRepository().towns() == ["Big Cabin, OK", "Waco, NE", "Waco, TX"]
