from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction

from apps.fuel_stations.models import FuelDataset, FuelStation

pytestmark = [pytest.mark.integration, pytest.mark.django_db]


def make_station(**overrides: object) -> FuelStation:
    values: dict[str, object] = {
        "opis_id": 7,
        "name": "WOODSHED OF BIG CABIN",
        "address": "I-44, EXIT 283 & US-69",
        "city": "Big Cabin",
        "state": "OK",
        "rack_id": 307,
        "retail_price": Decimal("3.0073"),
        "price_observations": 1,
        "latitude": 36.537,
        "longitude": -95.222,
        "location_source": "gazetteer-place",
        "location_precision": "town",
    }
    values.update(overrides)
    return FuelStation.objects.create(**values)


def test_location_is_generated_from_lat_lng() -> None:
    station = make_station()
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT ST_Y(location::geometry), ST_X(location::geometry) "
            "FROM fuel_stations WHERE id = %s",
            [station.pk],
        )
        assert cursor.fetchone() == pytest.approx((36.537, -95.222))


def test_gist_index_exists() -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'fuel_stations_location_gist'"
        )
        (definition,) = cursor.fetchone()
    assert "USING gist (location)" in definition


def test_price_must_be_positive() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        make_station(retail_price=Decimal(0))


def test_latitude_must_be_valid() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        make_station(latitude=95.0)


def test_opis_id_is_unique() -> None:
    make_station()
    with pytest.raises(IntegrityError), transaction.atomic():
        make_station()


def test_dataset_singleton_starts_at_version_zero() -> None:
    dataset = FuelDataset.objects.get()
    assert dataset.pk == 1
    assert dataset.version == 0


def test_second_dataset_row_is_rejected() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        FuelDataset.objects.create(id=2, version=0)


def test_us_boundary_has_spatial_column_and_index() -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT type FROM geometry_columns "
            "WHERE f_table_name = 'us_boundary' AND f_geometry_column = 'geom'"
        )
        assert cursor.fetchone() == ("MULTIPOLYGON",)
        cursor.execute("SELECT 1 FROM pg_indexes WHERE indexname = 'us_boundary_geom_gist'")
        assert cursor.fetchone() == (1,)
