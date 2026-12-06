import csv
from decimal import Decimal
from pathlib import Path

import pytest

from apps.fuel_stations.parsing import parse_fuel_prices

DATA_CSV = Path(__file__).resolve().parents[3] / "data" / "fuel-prices-for-be-assessment.csv"


def row(
    opis_id: int,
    name: str = "STATION",
    price: str = "3.5",
    state: str = "TX",
    city: str = " Dallas ",
) -> dict[str, str]:
    return {
        "OPIS Truckstop ID": str(opis_id),
        "Truckstop Name": f" {name} ",
        "Address": "I-35, EXIT 1",
        "City": city,
        "State": state,
        "Rack ID": "100",
        "Retail Price": price,
    }


def test_keeps_lowest_price_and_first_seen_details() -> None:
    rows = [row(20, "PILOT TRAVEL CENTER #1243", "3.899"), row(20, "PILOT #1243", "3.799")]
    (station,) = parse_fuel_prices(rows).stations
    assert station.retail_price == Decimal("3.799")
    assert station.name == "PILOT TRAVEL CENTER #1243"
    assert station.city == "Dallas"
    assert station.price_observations == 2


def test_counts_merged_duplicate_rows() -> None:
    assert parse_fuel_prices([row(1), row(1), row(1), row(2)]).merged_duplicate_rows == 2


def test_excludes_canadian_rows() -> None:
    result = parse_fuel_prices([row(1, state="ON"), row(2, state=" qc "), row(3)])
    assert result.excluded_non_us_rows == 2
    assert [s.opis_id for s in result.stations] == [3]


def test_stations_are_sorted_by_opis_id() -> None:
    assert [s.opis_id for s in parse_fuel_prices([row(9), row(3)]).stations] == [3, 9]


@pytest.mark.parametrize("price", ["0", "-1", "abc", ""])
def test_rejects_invalid_price_with_row_number(price: str) -> None:
    with pytest.raises(ValueError, match="row 2"):
        parse_fuel_prices([row(1, price=price)])


def test_rejects_missing_column() -> None:
    bad = row(1)
    del bad["Rack ID"]
    with pytest.raises(ValueError, match="Rack ID"):
        parse_fuel_prices([bad])


def test_real_file_counts() -> None:
    with DATA_CSV.open(newline="", encoding="utf-8-sig") as handle:
        result = parse_fuel_prices(csv.DictReader(handle))
    assert len(result.stations) == 6626
    assert result.excluded_non_us_rows == 620
