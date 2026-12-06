import csv
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.fuel_stations.gazetteer import ThrottledTownGeocoder

HEADER = "USPS|GEOID|GEOIDFQ|ANSICODE|NAME|LSAD|FUNCSTAT|ALAND|AWATER|ALAND_SQMI|AWATER_SQMI|INTPTLAT|INTPTLONG"
CSV_HEADER = "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price"


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path]:
    gazetteer_dir = tmp_path / "gaz"
    gazetteer_dir.mkdir()
    (gazetteer_dir / "2025_Gaz_place_national.txt").write_text(
        f"{HEADER}\nOK|1|x|1|Big Cabin town|43|A|1|1|1|1|36.537|-95.222\n", encoding="utf-8"
    )
    (gazetteer_dir / "2025_Gaz_cousubs_national.txt").write_text(f"{HEADER}\n", encoding="utf-8")
    prices = tmp_path / "prices.csv"
    prices.write_text(
        f"{CSV_HEADER}\n9,B,I-1,Nowhere,TX,1,3.1\n7,A,I-44,Big Cabin,OK,307,3.0\n7,A,I-44,Big Cabin,OK,307,2.9\n",
        encoding="utf-8",
    )
    return gazetteer_dir, prices


def test_offline_build_writes_sorted_locations_and_reports(
    inputs: tuple[Path, Path], tmp_path: Path
) -> None:
    gazetteer_dir, prices = inputs
    output = tmp_path / "out.csv"
    stdout = StringIO()
    call_command(
        "build_station_locations",
        "--offline",
        f"--csv={prices}",
        f"--gazetteer-dir={gazetteer_dir}",
        f"--output={output}",
        stdout=stdout,
    )
    rows = list(csv.DictReader(output.open()))
    assert rows == [
        {
            "opis_id": "7",
            "latitude": "36.537",
            "longitude": "-95.222",
            "location_source": "gazetteer-place",
        }
    ]
    report = stdout.getvalue()
    assert "matched 1/2" in report
    assert "unmatched opis ids: 9" in report


def test_throttled_geocoder_waits_between_calls() -> None:
    sleeps: list[float] = []
    now = [0.0]

    class Inner:
        def locate_town(self, town: str, state: str) -> tuple[float, float] | None:
            now[0] += 0.2
            return None

    throttled = ThrottledTownGeocoder(
        Inner(), min_interval_s=1.0, clock=lambda: now[0], sleep=sleeps.append
    )
    throttled.locate_town("A", "TX")
    throttled.locate_town("B", "TX")
    assert sleeps == [pytest.approx(0.8)]
