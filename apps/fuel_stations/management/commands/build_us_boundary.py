"""Build data/us_boundary.geojson from the Census cartographic boundary file."""

from argparse import ArgumentParser
from pathlib import Path
from typing import Any

import orjson
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.core.http import get_http_client
from apps.fuel_stations.boundary import download_boundary_kml, kml_to_multipolygon

DATA_DIR = Path(settings.BASE_DIR) / "data"


class Command(BaseCommand):
    help = "Convert the Census US boundary (1:20M KML) into data/us_boundary.geojson."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--cache-dir", type=Path, default=DATA_DIR / ".cache")
        parser.add_argument("--output", type=Path, default=DATA_DIR / "us_boundary.geojson")

    def handle(self, *args: Any, **options: Any) -> None:
        geometry = kml_to_multipolygon(
            download_boundary_kml(options["cache_dir"], get_http_client())
        )
        options["output"].write_bytes(orjson.dumps(geometry))
        polygons = len(geometry["coordinates"])  # type: ignore[arg-type]
        self.stdout.write(f"wrote {options['output']} with {polygons} polygons")
