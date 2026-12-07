import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import orjson
import pytest
import redis
from django.core.management import CommandError, call_command
from django.db import connection

from apps.core.redis_client import get_redis
from apps.fuel_stations.import_service import FuelDatasetImportService
from apps.fuel_stations.models import FuelDataset, FuelStation
from apps.fuel_stations.repositories import DatasetVersionRepository, StationImportRepository
from apps.fuel_stations.signals import fuel_dataset_imported
from apps.fuel_stations.version_store import DatasetVersionStore, MirrorWriteFailedError

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

CSV_HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price"
LOC_HEADER = "opis_id,latitude,longitude,location_source"


def write_inputs(tmp_path: Path, rows: list[str], locations: list[str]) -> tuple[Path, Path]:
    prices = tmp_path / "prices.csv"
    prices.write_text("\n".join([CSV_HEADER, *rows]) + "\n", encoding="utf-8")
    locs = tmp_path / "locations.csv"
    locs.write_text("\n".join([LOC_HEADER, *locations]) + "\n", encoding="utf-8")
    return prices, locs


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path]:
    return write_inputs(
        tmp_path,
        [
            "7,A,I-44,Big Cabin,OK,307,3.0",
            "7,A,I-44,Big Cabin,OK,307,2.9",
            "9,B,I-94,Tomah,WI,420,3.2",
            "11,C,I-1,Nowhere,TX,1,3.3",
            "12,D,Hwy 1,Toronto,ON,1,3.4",
        ],
        ["7,36.5376,-95.2294,gazetteer-place", "9,43.9879,-90.5014,gazetteer-place"],
    )


@pytest.fixture
def announced() -> Iterator[list[int]]:
    versions: list[int] = []

    def capture(sender: object, version: Any, **kwargs: Any) -> None:
        versions.append(version.version)

    fuel_dataset_imported.connect(capture)
    yield versions
    fuel_dataset_imported.disconnect(capture)


def service() -> FuelDatasetImportService:
    return FuelDatasetImportService(StationImportRepository())


def test_first_import_creates_stations_and_version_1(
    inputs: tuple[Path, Path], announced: list[int]
) -> None:
    result = service().run(*inputs)
    assert result.changed is True
    assert result.version == 1
    assert result.station_count == 2
    assert result.excluded_count == 2  # one Canadian row, one station without a location
    assert FuelStation.objects.get(opis_id=7).retail_price == Decimal("2.9")
    assert announced == [1]
    dataset = FuelDataset.objects.get()
    assert dataset.version == 1
    assert dataset.imported_at is not None


def test_reimport_of_same_files_is_a_no_op(inputs: tuple[Path, Path], announced: list[int]) -> None:
    service().run(*inputs)
    result = service().run(*inputs)
    assert result.changed is False
    assert result.version == 1
    assert announced == [1, 1]  # re-announced (repairs a stale mirror), version unchanged


def test_changed_file_bumps_version_and_removes_missing_stations(tmp_path: Path) -> None:
    rows = [f"{i},S{i},I-1,Town,TX,1,3.{i:02d}" for i in range(1, 22)]
    locations = [f"{i},30.{i:02d},-97.0,gazetteer-place" for i in range(1, 22)]
    first_dir, second_dir = tmp_path / "v1", tmp_path / "v2"
    first_dir.mkdir()
    second_dir.mkdir()
    service().run(*write_inputs(first_dir, rows, locations))
    result = service().run(*write_inputs(second_dir, rows[:-1], locations[:-1]))  # 1 of 21 gone
    assert result.version == 2
    assert FuelStation.objects.count() == 20
    assert not FuelStation.objects.filter(opis_id=21).exists()


def test_version_and_data_change_in_one_transaction(
    inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise RuntimeError("crash after the upsert")

    monkeypatch.setattr(StationImportRepository, "_update_dataset", explode)
    with pytest.raises(RuntimeError):
        service().run(*inputs)
    assert announced_versions_after_failure() == 0
    assert FuelStation.objects.count() == 0
    assert FuelDataset.objects.get().version == 0


def announced_versions_after_failure() -> int:
    return FuelDataset.objects.get().version


def test_mirror_is_written_after_import(inputs: tuple[Path, Path]) -> None:
    store = DatasetVersionStore(DatasetVersionRepository())
    service().run(*inputs)
    raw = get_redis().get(store.key)
    assert raw is not None
    assert orjson.loads(raw)["version"] == 1


def test_current_falls_back_to_postgres_and_repopulates_mirror() -> None:
    FuelDataset.objects.filter(pk=1).update(version=4)
    store = DatasetVersionStore(DatasetVersionRepository())
    get_redis().delete(store.key)
    assert store.current().version == 4
    raw = get_redis().get(store.key)
    assert isinstance(raw, bytes)
    assert json.loads(raw)["version"] == 4


def test_current_uses_postgres_when_redis_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    FuelDataset.objects.filter(pk=1).update(version=3)

    def broken() -> redis.Redis:
        raise redis.ConnectionError("down")

    monkeypatch.setattr("apps.fuel_stations.version_store.get_redis", broken)
    assert DatasetVersionStore(DatasetVersionRepository()).current().version == 3


def test_mirror_write_failure_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> redis.Redis:
        raise redis.ConnectionError("down")

    monkeypatch.setattr("apps.fuel_stations.version_store.get_redis", broken)
    store = DatasetVersionStore(DatasetVersionRepository())
    with pytest.raises(MirrorWriteFailedError):
        store.reconcile()


def test_import_command_exits_non_zero_when_mirror_write_fails(
    inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> redis.Redis:
        raise redis.ConnectionError("down")

    monkeypatch.setattr("apps.fuel_stations.version_store.get_redis", broken)
    prices, locations = inputs
    with pytest.raises(CommandError, match="mirror"):
        call_command(
            "import_fuel_stations", f"--csv={prices}", f"--locations={locations}", "--skip-boundary"
        )
    assert FuelDataset.objects.get().version == 1  # data committed; only the mirror failed


def test_import_us_boundary_loads_one_multipolygon(tmp_path: Path) -> None:
    geojson = tmp_path / "boundary.geojson"
    geojson.write_text(
        json.dumps(
            {
                "type": "MultiPolygon",
                "coordinates": [
                    [[[-100.0, 30.0], [-90.0, 30.0], [-90.0, 40.0], [-100.0, 40.0], [-100.0, 30.0]]]
                ],
            }
        )
    )
    call_command("import_us_boundary", f"--geojson={geojson}")
    call_command("import_us_boundary", f"--geojson={geojson}")  # idempotent
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*), ST_GeometryType(max(geom)) FROM us_boundary")
        assert cursor.fetchone() == (1, "ST_MultiPolygon")


def test_committed_boundary_file_is_a_valid_multipolygon() -> None:
    data = json.loads(
        (Path(__file__).resolve().parents[3] / "data" / "us_boundary.geojson").read_text()
    )
    assert data["type"] == "MultiPolygon"
    assert len(data["coordinates"]) > 10


def test_empty_placement_is_rejected_and_keeps_existing_stations(
    inputs: tuple[Path, Path], tmp_path: Path
) -> None:
    from apps.fuel_stations.import_service import ImportRejectedError

    service().run(*inputs)
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    prices, _ = inputs
    locations = empty_dir / "locations.csv"
    locations.write_text(LOC_HEADER + "\n", encoding="utf-8")
    with pytest.raises(ImportRejectedError):
        service().run(prices, locations)
    assert FuelStation.objects.count() == 2
    assert FuelDataset.objects.get().version == 1


def test_large_drop_in_station_count_is_rejected(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    from apps.fuel_stations.import_service import ImportRejectedError

    service().run(*inputs)
    prices, _ = inputs
    locations = tmp_path / "half.csv"
    locations.write_text(LOC_HEADER + "\n7,36.5376,-95.2294,gazetteer-place\n", encoding="utf-8")
    with pytest.raises(ImportRejectedError):
        service().run(prices, locations)


def test_unchanged_import_repairs_a_stale_mirror(inputs: tuple[Path, Path]) -> None:
    store = DatasetVersionStore(DatasetVersionRepository())
    service().run(*inputs)
    get_redis().set(store.key, orjson.dumps({"version": 0, "imported_at": None}))
    service().run(*inputs)  # same files: no data change, but the mirror is reconciled
    assert store.current().version == 1


def test_import_locks_the_dataset_row(inputs: tuple[Path, Path]) -> None:
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as queries:
        service().run(*inputs)
    assert any(
        "FOR UPDATE" in q["sql"] and "fuel_dataset" in q["sql"] for q in queries.captured_queries
    )


def test_mirror_never_moves_backwards() -> None:
    from apps.route_plans.domain.dto import DatasetVersion

    store = DatasetVersionStore(DatasetVersionRepository())
    store.mirror(DatasetVersion(5, None))
    store.mirror(DatasetVersion(4, None))
    assert store.current().version == 5


def test_analyze_runs_even_when_the_mirror_write_fails(
    inputs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    analyzed: list[bool] = []
    monkeypatch.setattr(StationImportRepository, "analyze", lambda self: analyzed.append(True))

    def broken() -> redis.Redis:
        raise redis.ConnectionError("down")

    monkeypatch.setattr("apps.fuel_stations.version_store.get_redis", broken)
    with pytest.raises(MirrorWriteFailedError):
        service().run(*inputs)
    assert analyzed == [True]
