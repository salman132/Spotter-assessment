"""Load data/us_boundary.geojson into the us_boundary table (idempotent)."""

from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.fuel_stations.boundary import BOUNDARY_SOURCE
from apps.fuel_stations.repositories import BoundaryWriteRepository

DEFAULT_GEOJSON = Path(settings.BASE_DIR) / "data" / "us_boundary.geojson"


class Command(BaseCommand):
    help = "Load the US boundary polygon used to reject locations outside the USA."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--geojson", type=Path, default=DEFAULT_GEOJSON)

    def handle(self, *args: Any, **options: Any) -> None:
        BoundaryWriteRepository().replace(
            options["geojson"].read_text(encoding="utf-8"), BOUNDARY_SOURCE
        )
        self.stdout.write("US boundary loaded")
