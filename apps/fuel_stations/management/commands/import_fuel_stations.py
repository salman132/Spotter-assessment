"""Import the US boundary and the fuel station dataset (run by the Docker entrypoint)."""

from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.fuel_stations.import_service import FuelDatasetImportService, ImportRejectedError
from apps.fuel_stations.repositories import StationImportRepository
from apps.fuel_stations.version_store import MirrorWriteFailedError

DATA_DIR = Path(settings.BASE_DIR) / "data"


class Command(BaseCommand):
    help = "Import fuel stations atomically; bumps the dataset version only when data changed."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--csv", type=Path, default=DATA_DIR / "fuel-prices-for-be-assessment.csv"
        )
        parser.add_argument("--locations", type=Path, default=DATA_DIR / "station_locations.csv")
        parser.add_argument("--skip-boundary", action="store_true")

    def handle(self, *args: Any, **options: Any) -> None:
        if not options["skip_boundary"]:
            call_command("import_us_boundary", stdout=self.stdout)
        try:
            result = FuelDatasetImportService(StationImportRepository()).run(
                options["csv"], options["locations"]
            )
        except ImportRejectedError as exc:
            raise CommandError(f"Import rejected, nothing changed: {exc}") from exc
        except MirrorWriteFailedError as exc:
            raise CommandError(
                "The station data is committed, but the Redis dataset version mirror could not "
                "be written. Re-run this command once Redis is reachable to repair it."
            ) from exc
        state = "imported" if result.changed else "unchanged"
        self.stdout.write(
            f"fuel dataset {state}: version {result.version}, "
            f"{result.station_count} stations, {result.excluded_count} excluded"
        )
