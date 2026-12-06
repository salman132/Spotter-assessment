"""Census Gazetteer download and a rate-limited town geocoder (ADR 0004)."""

import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Final

import httpx

from apps.fuel_stations.placement import TownGeocoder

GAZETTEER_YEAR: Final = 2025
GAZETTEER_BASE_URL: Final = (
    f"https://www2.census.gov/geo/docs/maps-data/data/gazetteer/{GAZETTEER_YEAR}_Gazetteer"
)
PLACES_FILE: Final = f"{GAZETTEER_YEAR}_Gaz_place_national.txt"
COUNTY_SUBDIVISIONS_FILE: Final = f"{GAZETTEER_YEAR}_Gaz_cousubs_national.txt"


def ensure_gazetteer_files(directory: Path, client: httpx.Client) -> tuple[Path, Path]:
    """Return the places and county-subdivision files, downloading any that are missing."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in (PLACES_FILE, COUNTY_SUBDIVISIONS_FILE):
        target = directory / name
        if not target.exists():
            archive = directory / name.replace(".txt", ".zip")
            response = client.get(f"{GAZETTEER_BASE_URL}/{archive.name}")
            response.raise_for_status()
            archive.write_bytes(response.content)
            with zipfile.ZipFile(archive) as bundle:
                bundle.extract(name, directory)
        paths.append(target)
    return paths[0], paths[1]


class ThrottledTownGeocoder:
    """Keeps at least `min_interval_s` between calls to respect the provider's rate limit."""

    def __init__(
        self,
        inner: TownGeocoder,
        *,
        min_interval_s: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._inner = inner
        self._min_interval_s = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._last_call: float | None = None

    def locate_town(self, town: str, state: str) -> tuple[float, float] | None:
        if self._last_call is not None:
            wait = self._min_interval_s - (self._clock() - self._last_call)
            if wait > 0:
                self._sleep(wait)
        self._last_call = self._clock()
        return self._inner.locate_town(town, state)
