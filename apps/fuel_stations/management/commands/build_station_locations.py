"""Build data/station_locations.csv from the fuel CSV and the Census Gazetteer (ADR 0004)."""

import csv
from argparse import ArgumentParser
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.core.http import get_http_client
from apps.core.resilience import CircuitBreaker
from apps.fuel_stations.gazetteer import ThrottledTownGeocoder, ensure_gazetteer_files
from apps.fuel_stations.parsing import parse_fuel_prices
from apps.fuel_stations.placement import TownGeocoder, load_gazetteer, place_stations
from apps.route_plans.infrastructure.ors import OrsGeocodingProvider

DATA_DIR = Path(settings.BASE_DIR) / "data"


class Command(BaseCommand):
    help = "Place every US station at its Census town centroid and write station_locations.csv."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--csv", type=Path, default=DATA_DIR / "fuel-prices-for-be-assessment.csv"
        )
        parser.add_argument("--gazetteer-dir", type=Path, default=DATA_DIR / ".cache")
        parser.add_argument("--output", type=Path, default=DATA_DIR / "station_locations.csv")
        parser.add_argument("--offline", action="store_true", help="Skip the geocoder fallback.")

    def handle(self, *args: Any, **options: Any) -> None:
        with options["csv"].open(newline="", encoding="utf-8-sig") as handle:
            stations = parse_fuel_prices(csv.DictReader(handle)).stations
        places, county_subdivisions = ensure_gazetteer_files(
            options["gazetteer_dir"], get_http_client()
        )
        result = place_stations(
            stations, load_gazetteer(places, county_subdivisions), self._fallback(options)
        )
        self._write(options["output"], result.locations)

        sources: dict[str, int] = {}
        for location in result.locations.values():
            sources[location.source] = sources.get(location.source, 0) + 1
        self.stdout.write(f"matched {len(result.locations)}/{len(stations)} stations")
        self.stdout.write(f"by source: {dict(sorted(sources.items()))}")
        unmatched = ", ".join(str(opis_id) for opis_id in result.unmatched_opis_ids)
        self.stdout.write(f"unmatched opis ids: {unmatched or 'none'}")

    def _fallback(self, options: dict[str, Any]) -> TownGeocoder | None:
        if options["offline"] or not settings.ORS_API_KEY:
            return None
        geocoder = OrsGeocodingProvider(
            client=get_http_client(),
            api_key=settings.ORS_API_KEY,
            base_url=settings.ORS_BASE_URL,
            breaker=CircuitBreaker(failure_threshold=5, reset_after_s=30.0),
        )
        return ThrottledTownGeocoder(geocoder, min_interval_s=1.0)

    @staticmethod
    def _write(path: Path, locations: dict[int, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["opis_id", "latitude", "longitude", "location_source"])
            for opis_id in sorted(locations):
                location = locations[opis_id]
                writer.writerow(
                    [
                        opis_id,
                        round(location.latitude, 6),
                        round(location.longitude, 6),
                        location.source,
                    ]
                )
