"""Write-side and version repositories for fuel station data (02 §6)."""

from collections.abc import Mapping, Sequence

from django.db import connection
from django.db.models import F
from django.utils import timezone

from apps.fuel_stations.models import FuelDataset, FuelStation
from apps.fuel_stations.parsing import StationRecord
from apps.fuel_stations.placement import StationLocation
from apps.route_plans.domain.dto import DatasetVersion

BATCH_SIZE = 1000
UPDATE_FIELDS = [
    "name",
    "address",
    "city",
    "state",
    "rack_id",
    "retail_price",
    "price_observations",
    "latitude",
    "longitude",
    "location_source",
    "location_precision",
    "updated_at",
]


class DatasetVersionRepository:
    def current(self) -> DatasetVersion:
        dataset = FuelDataset.objects.only("version", "imported_at").get(pk=1)
        return DatasetVersion(version=dataset.version, imported_at=dataset.imported_at)


class StationImportRepository:
    def lock_dataset(self) -> tuple[str, int]:
        """Lock the dataset row for the rest of the transaction (serializes imports) and
        return its checksum and current station count."""
        dataset = (
            FuelDataset.objects.select_for_update().only("source_sha256", "station_count").get(pk=1)
        )
        return dataset.source_sha256, dataset.station_count

    def replace_all(
        self,
        records: Sequence[StationRecord],
        locations: Mapping[int, StationLocation],
        checksum: str,
        excluded_count: int,
    ) -> DatasetVersion:
        """Upsert stations, delete the ones no longer present and bump the dataset version.

        Must run inside the caller's transaction (the service owns it, 02 §2.4).
        """
        now = timezone.now()
        stations = [
            FuelStation(
                opis_id=record.opis_id,
                name=record.name,
                address=record.address,
                city=record.city,
                state=record.state,
                rack_id=record.rack_id,
                retail_price=record.retail_price,
                price_observations=record.price_observations,
                latitude=locations[record.opis_id].latitude,
                longitude=locations[record.opis_id].longitude,
                location_source=locations[record.opis_id].source,
                location_precision="town",
                created_at=now,
                updated_at=now,
            )
            for record in records
        ]
        FuelStation.objects.bulk_create(
            stations,
            batch_size=BATCH_SIZE,
            update_conflicts=True,
            unique_fields=["opis_id"],
            update_fields=UPDATE_FIELDS,
        )
        FuelStation.objects.exclude(opis_id__in=[record.opis_id for record in records]).delete()
        return self._update_dataset(checksum, len(stations), excluded_count, now)

    def _update_dataset(
        self, checksum: str, station_count: int, excluded_count: int, now: object
    ) -> DatasetVersion:
        FuelDataset.objects.filter(pk=1).update(
            version=F("version") + 1,
            source_sha256=checksum,
            station_count=station_count,
            excluded_count=excluded_count,
            imported_at=now,
            updated_at=now,
        )
        return DatasetVersionRepository().current()

    def analyze(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE fuel_stations")


class ReferenceDataRepository:
    def is_loaded(self) -> bool:
        """True when the US boundary and at least one station are present."""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM us_boundary WHERE geom IS NOT NULL) "
                "AND EXISTS (SELECT 1 FROM fuel_stations)"
            )
            row = cursor.fetchone()
        return bool(row and row[0])


class BoundaryWriteRepository:
    def replace(self, geojson: str, source: str) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO us_boundary (id, source, geom, created_at, updated_at)
                VALUES (1, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)), now(), now())
                ON CONFLICT (id) DO UPDATE
                SET source = EXCLUDED.source, geom = EXCLUDED.geom, updated_at = now()
                """,
                [source, geojson],
            )
