"""Place stations at Census town centroids (ADR 0004).

Census names carry legal suffixes ("Big Cabin town", "Indianapolis city (balance)"), so
each Census name yields several candidate keys. Station towns are only normalized: some
genuinely end in "City" (Carson City) and must not be stripped.
"""

import csv
import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from apps.fuel_stations.parsing import StationRecord

LocationSource = Literal["gazetteer-place", "gazetteer-cousub", "geocoder"]

_LEGAL_SUFFIX = re.compile(
    r"\s+(city and borough|consolidated government|metropolitan government|unified government"
    r"|urban county|metro government|charter township|city|town|township|village|borough"
    r"|cdp|ccd|municipality|plantation|gore|grant|location|purchase|unorganized territory"
    r"|comunidad|zona urbana|corporation)$",
    re.IGNORECASE,
)
_BALANCE = re.compile(r"\s*\(balance\)\s*$", re.IGNORECASE)
_INCORPORATED = re.compile(
    r"\s(city|town|village|borough|municipality|city and borough|government)$|\(balance\)$",
    re.IGNORECASE,
)
AMBIGUOUS_SPREAD_MILES = 20.0
_ABBREVIATIONS = (("SAINT ", "ST "), ("ST. ", "ST "), ("FORT ", "FT "), ("MOUNT ", "MT "))


@dataclass(frozen=True, slots=True)
class GazetteerPoint:
    latitude: float
    longitude: float
    source: LocationSource


@dataclass(frozen=True, slots=True)
class StationLocation:
    latitude: float
    longitude: float
    source: LocationSource


@dataclass(frozen=True, slots=True)
class PlacementResult:
    locations: dict[int, StationLocation]
    unmatched_opis_ids: tuple[int, ...]


class TownGeocoder(Protocol):
    def locate_town(self, town: str, state: str) -> tuple[float, float] | None: ...


def normalize_town(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    text = f"{folded.upper().strip()} "
    for long_form, short_form in _ABBREVIATIONS:
        if text.startswith(long_form):
            text = short_form + text[len(long_form) :]
        text = text.replace(f" {long_form}", f" {short_form}")
    text = re.sub(r"[^A-Z0-9 ]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def town_keys(name: str) -> tuple[str, ...]:
    """Keys for a station's town: the normalized form, then a space-free form."""
    normalized = normalize_town(name)
    compact = normalized.replace(" ", "")
    return (normalized, compact) if compact != normalized else (normalized,)


def ranked_gazetteer_keys(raw_name: str) -> list[tuple[str, int]]:
    """Candidate keys for a Census name with their rank: 0 suffix-stripped, 1 unstripped,
    2 first part of a consolidated or hyphenated name."""
    without_balance = _BALANCE.sub("", raw_name).strip()
    candidates = [_LEGAL_SUFFIX.sub("", without_balance).strip(), without_balance]
    if without_balance != raw_name.strip() or "-" in candidates[0]:
        candidates.append(candidates[0].split("-")[0])
    ranked: list[tuple[str, int]] = []
    seen: set[str] = set()
    for rank, candidate in enumerate(candidates):
        for key in town_keys(candidate):
            if key and key not in seen:
                seen.add(key)
                ranked.append((key, rank))
    return ranked


def gazetteer_keys(raw_name: str) -> tuple[str, ...]:
    """Candidate keys for a Census name, most specific first."""
    return tuple(key for key, _ in ranked_gazetteer_keys(raw_name))


def _miles_apart(a: GazetteerPoint, b: GazetteerPoint) -> float:
    lat1, lat2 = math.radians(a.latitude), math.radians(b.latitude)
    d_lat, d_lng = lat2 - lat1, math.radians(b.longitude - a.longitude)
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 2 * 3958.7613 * math.asin(min(1.0, math.sqrt(h)))


def _read_rows(path: Path) -> list[dict[str, str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="latin-1")
    reader = csv.DictReader(text.splitlines(), delimiter="|")
    return [{key.strip(): (value or "").strip() for key, value in row.items()} for row in reader]


def load_gazetteer(
    places: Path, county_subdivisions: Path
) -> dict[tuple[str, str], GazetteerPoint]:
    """Map (town key, state) to a point.

    For each key the best candidate wins by (key rank, place class): an exact suffix-stripped
    name beats an unstripped variant, and an incorporated place beats a census-designated
    place, which beats a county subdivision. If the best candidates are more than
    AMBIGUOUS_SPREAD_MILES apart, the key is ambiguous and left out (the geocoder decides).
    """
    best: dict[tuple[str, str], tuple[tuple[int, int], list[GazetteerPoint]]] = {}
    sources: tuple[tuple[Path, LocationSource], ...] = (
        (places, "gazetteer-place"),
        (county_subdivisions, "gazetteer-cousub"),
    )
    for path, source in sources:
        for row in _read_rows(path):
            point = GazetteerPoint(float(row["INTPTLAT"]), float(row["INTPTLONG"]), source)
            place_class = (
                2
                if source == "gazetteer-cousub"
                else (0 if _INCORPORATED.search(row["NAME"]) else 1)
            )
            for key, key_rank in ranked_gazetteer_keys(row["NAME"]):
                slot = (key, row["USPS"])
                rank = (key_rank, place_class)
                current = best.get(slot)
                if current is None or rank < current[0]:
                    best[slot] = (rank, [point])
                elif rank == current[0]:
                    current[1].append(point)
    gazetteer: dict[tuple[str, str], GazetteerPoint] = {}
    for slot, (_, points) in best.items():
        if all(_miles_apart(points[0], other) <= AMBIGUOUS_SPREAD_MILES for other in points[1:]):
            gazetteer[slot] = points[0]
    return gazetteer


def place_stations(
    stations: Sequence[StationRecord],
    gazetteer: Mapping[tuple[str, str], GazetteerPoint],
    fallback: TownGeocoder | None,
) -> PlacementResult:
    locations: dict[int, StationLocation] = {}
    unmatched: list[int] = []
    fallback_cache: dict[tuple[str, str], tuple[float, float] | None] = {}
    for station in stations:
        point = next(
            (
                gazetteer[(key, station.state)]
                for key in town_keys(station.city)
                if (key, station.state) in gazetteer
            ),
            None,
        )
        if point is not None:
            locations[station.opis_id] = StationLocation(
                point.latitude, point.longitude, point.source
            )
            continue
        town = (station.city, station.state)
        if fallback is not None and town not in fallback_cache:
            fallback_cache[town] = fallback.locate_town(*town)
        found = fallback_cache.get(town)
        if found is None:
            unmatched.append(station.opis_id)
        else:
            locations[station.opis_id] = StationLocation(found[0], found[1], "geocoder")
    return PlacementResult(locations, tuple(unmatched))
