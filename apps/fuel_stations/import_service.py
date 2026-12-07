"""Import the fuel dataset atomically and version it (spec §5.3, 04 §9.2)."""

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path

from django.db import transaction

from apps.fuel_stations.parsing import parse_fuel_prices
from apps.fuel_stations.placement import LocationSource, StationLocation
from apps.fuel_stations.repositories import DatasetVersionRepository, StationImportRepository
from apps.fuel_stations.signals import fuel_dataset_imported


@dataclass(frozen=True, slots=True)
class ImportResult:
    changed: bool
    version: int
    station_count: int
    excluded_count: int


def _checksum(*paths: Path) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def read_locations(path: Path) -> dict[int, StationLocation]:
    with path.open(newline="", encoding="utf-8") as handle:
        return {
            int(row["opis_id"]): StationLocation(
                float(row["latitude"]), float(row["longitude"]), _source(row["location_source"])
            )
            for row in csv.DictReader(handle)
        }


def _source(value: str) -> LocationSource:
    if value not in ("gazetteer-place", "gazetteer-cousub", "geocoder"):
        raise ValueError(f"unknown location source {value!r}")
    return value  # type: ignore[return-value]  # narrowed by the membership check above


MAX_STATION_DROP = 0.05


class ImportRejectedError(Exception):
    """The new dataset looks wrong (e.g. empty, or far fewer stations); nothing was changed."""


class FuelDatasetImportService:
    def __init__(self, repository: StationImportRepository) -> None:
        self._repository = repository

    def run(self, csv_path: Path, locations_path: Path) -> ImportResult:
        checksum = _checksum(csv_path, locations_path)
        with csv_path.open(newline="", encoding="utf-8-sig") as handle:
            parsed = parse_fuel_prices(csv.DictReader(handle))
        locations = read_locations(locations_path)
        placed = [record for record in parsed.stations if record.opis_id in locations]
        excluded = parsed.excluded_non_us_rows + len(parsed.stations) - len(placed)

        with transaction.atomic():
            current_checksum, current_count = self._repository.lock_dataset()
            if current_checksum == checksum:
                version = DatasetVersionRepository().current()
                changed = False
            else:
                _guard(len(placed), current_count)
                version = self._repository.replace_all(placed, locations, checksum, excluded)
                changed = True
        # The transaction has committed: data and version are durable together.
        if changed:
            self._repository.analyze()
        # Announce the version even when unchanged, so a stale Redis mirror is repaired.
        fuel_dataset_imported.send(sender=FuelDatasetImportService, version=version)
        return ImportResult(changed, version.version, len(placed), excluded)


def _guard(new_count: int, current_count: int) -> None:
    if new_count == 0:
        raise ImportRejectedError("no station has a location; refusing to empty the dataset")
    if current_count and new_count < current_count * (1 - MAX_STATION_DROP):
        raise ImportRejectedError(
            f"station count would drop from {current_count} to {new_count} "
            f"(more than {MAX_STATION_DROP:.0%}); refusing the import"
        )
