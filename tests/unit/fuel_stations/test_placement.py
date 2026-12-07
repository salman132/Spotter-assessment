from decimal import Decimal
from pathlib import Path

import pytest

from apps.fuel_stations.parsing import StationRecord
from apps.fuel_stations.placement import (
    GazetteerPoint,
    gazetteer_keys,
    load_gazetteer,
    normalize_town,
    place_stations,
    town_keys,
)

HEADER = "USPS|GEOID|GEOIDFQ|ANSICODE|NAME|LSAD|FUNCSTAT|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI|INTPTLAT|INTPTLONG"


def rec(opis_id: int, city: str, state: str) -> StationRecord:
    return StationRecord(opis_id, "S", "I-1", city, state, 1, Decimal("3.1"), 1)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Indianapolis city (balance)", "INDIANAPOLIS"),
        ("Nashville-Davidson metropolitan government (balance)", "NASHVILLE"),
        ("Augusta-Richmond County consolidated government (balance)", "AUGUSTA"),
        ("Saint Albans town", "ST ALBANS"),
        ("Fort Worth city", "FT WORTH"),
        ("Big Cabin town", "BIG CABIN"),
        ("Abanda CDP", "ABANDA"),
        ("Española city", "ESPANOLA"),
    ],
)
def test_gazetteer_names_produce_the_expected_key(raw: str, expected: str) -> None:
    assert expected in gazetteer_keys(raw)


def test_gazetteer_keeps_names_that_really_end_in_city() -> None:
    assert "CARSON CITY" in gazetteer_keys("Carson City")


def test_station_town_is_normalized_without_suffix_stripping() -> None:
    assert normalize_town(" carson city ") == "CARSON CITY"
    assert normalize_town("St. Johns") == "ST JOHNS"
    assert normalize_town("Mount Nebo") == "MT NEBO"


def test_space_free_key_matches_mc_calla() -> None:
    assert "MCCALLA" in town_keys("Mc Calla")
    assert "MCCALLA" in gazetteer_keys("McCalla CDP")


def write_gazetteer(path: Path, rows: list[tuple[str, str, float, float]]) -> Path:
    lines = [HEADER] + [
        f"{state}|1|x|1|{name}|25|A|1|1|1|1|{lat}|{lng}" for state, name, lat, lng in rows
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_places_take_priority_over_county_subdivisions(tmp_path: Path) -> None:
    places = write_gazetteer(tmp_path / "p.txt", [("TX", "Dallas city", 32.7, -96.8)])
    cousubs = write_gazetteer(
        tmp_path / "c.txt", [("TX", "Dallas CCD", 1.0, 1.0), ("VT", "Barre town", 44.2, -72.5)]
    )
    gazetteer = load_gazetteer(places, cousubs)
    assert gazetteer[("DALLAS", "TX")] == GazetteerPoint(32.7, -96.8, "gazetteer-place")
    assert gazetteer[("BARRE", "VT")].source == "gazetteer-cousub"


class FakeGeocoder:
    def __init__(self, known: dict[tuple[str, str], tuple[float, float]]) -> None:
        self.known = known
        self.calls: list[tuple[str, str]] = []

    def locate_town(self, town: str, state: str) -> tuple[float, float] | None:
        self.calls.append((town, state))
        return self.known.get((town, state))


def test_unmatched_town_uses_fallback_once_per_town_then_reports_unmatched() -> None:
    geocoder = FakeGeocoder({("Nowhere", "TX"): (31.0, -99.0)})
    stations = [rec(1, "Nowhere", "TX"), rec(3, "Nowhere", "TX"), rec(2, "Ghost", "TX")]
    result = place_stations(stations, {}, geocoder)
    assert result.locations[1].source == "geocoder"
    assert result.locations[3].latitude == 31.0
    assert result.unmatched_opis_ids == (2,)
    assert geocoder.calls == [("Nowhere", "TX"), ("Ghost", "TX")]


def test_gazetteer_match_skips_the_fallback() -> None:
    geocoder = FakeGeocoder({})
    gazetteer = {("DALLAS", "TX"): GazetteerPoint(32.7, -96.8, "gazetteer-place")}
    result = place_stations([rec(1, "Dallas", "TX")], gazetteer, geocoder)
    assert result.locations[1].source == "gazetteer-place"
    assert geocoder.calls == []


def test_without_fallback_unmatched_are_reported() -> None:
    assert place_stations([rec(1, "Ghost", "TX")], {}, None).unmatched_opis_ids == (1,)


def test_suffix_stripped_name_beats_an_unstripped_variant(tmp_path: Path) -> None:
    places = write_gazetteer(
        tmp_path / "p.txt",
        [
            ("IA", "Webster city", 41.0, -94.0),  # "Webster city" → unstripped key WEBSTER CITY
            ("IA", "Webster City city", 42.47, -93.82),  # the real Webster City
        ],
    )
    gazetteer = load_gazetteer(places, write_gazetteer(tmp_path / "c.txt", []))
    assert gazetteer[("WEBSTER CITY", "IA")].latitude == 42.47


def test_incorporated_place_beats_a_cdp_with_the_same_name(tmp_path: Path) -> None:
    places = write_gazetteer(
        tmp_path / "p.txt",
        [
            ("IN", "Middlebury CDP", 39.26, -87.12),
            ("IN", "Middlebury town", 41.67, -85.71),
        ],
    )
    gazetteer = load_gazetteer(places, write_gazetteer(tmp_path / "c.txt", []))
    assert gazetteer[("MIDDLEBURY", "IN")].latitude == 41.67


def test_far_apart_places_of_equal_rank_are_ambiguous_and_left_out(tmp_path: Path) -> None:
    places = write_gazetteer(
        tmp_path / "p.txt",
        [
            ("IL", "Wilmington village", 39.3, -90.3),
            ("IL", "Wilmington city", 41.31, -88.15),
        ],
    )
    gazetteer = load_gazetteer(places, write_gazetteer(tmp_path / "c.txt", []))
    assert ("WILMINGTON", "IL") not in gazetteer


def test_nearby_places_of_equal_rank_are_not_ambiguous(tmp_path: Path) -> None:
    places = write_gazetteer(
        tmp_path / "p.txt",
        [
            ("TX", "Twin city", 30.00, -97.00),
            ("TX", "Twin town", 30.05, -97.05),
        ],
    )
    gazetteer = load_gazetteer(places, write_gazetteer(tmp_path / "c.txt", []))
    assert ("TWIN", "TX") in gazetteer
