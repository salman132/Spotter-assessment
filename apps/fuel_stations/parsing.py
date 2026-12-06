"""Parse and de-duplicate the provided fuel price CSV (spec §5.3)."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Final

CANADIAN_PROVINCES: Final = frozenset(
    {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}
)

COLUMN_ID: Final = "OPIS Truckstop ID"
COLUMN_NAME: Final = "Truckstop Name"
COLUMN_ADDRESS: Final = "Address"
COLUMN_CITY: Final = "City"
COLUMN_STATE: Final = "State"
COLUMN_RACK: Final = "Rack ID"
COLUMN_PRICE: Final = "Retail Price"
FIRST_DATA_ROW: Final = 2  # row 1 is the header


@dataclass(frozen=True, slots=True)
class StationRecord:
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    rack_id: int
    retail_price: Decimal
    price_observations: int


@dataclass(frozen=True, slots=True)
class ParseResult:
    stations: tuple[StationRecord, ...]
    excluded_non_us_rows: int
    merged_duplicate_rows: int


def _field(row: Mapping[str, str], column: str, row_number: int) -> str:
    if column not in row or row[column] is None:
        raise ValueError(f"row {row_number}: missing column {column!r}")
    return row[column].strip()


def _price(raw: str, row_number: int) -> Decimal:
    try:
        price = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"row {row_number}: invalid price {raw!r}") from exc
    if not price.is_finite() or price <= 0:
        raise ValueError(f"row {row_number}: price must be positive, got {raw!r}")
    return price


def parse_fuel_prices(rows: Iterable[Mapping[str, str]]) -> ParseResult:
    """Keep one record per station ID: the lowest price, and the first-seen details."""
    stations: dict[int, StationRecord] = {}
    excluded = merged = 0
    for row_number, row in enumerate(rows, start=FIRST_DATA_ROW):
        state = _field(row, COLUMN_STATE, row_number).upper()
        if state in CANADIAN_PROVINCES:
            excluded += 1
            continue
        try:
            opis_id = int(_field(row, COLUMN_ID, row_number))
            rack_id = int(_field(row, COLUMN_RACK, row_number))
        except ValueError as exc:
            raise ValueError(f"row {row_number}: {exc}") from exc
        price = _price(_field(row, COLUMN_PRICE, row_number), row_number)

        existing = stations.get(opis_id)
        if existing is None:
            stations[opis_id] = StationRecord(
                opis_id=opis_id,
                name=_field(row, COLUMN_NAME, row_number),
                address=_field(row, COLUMN_ADDRESS, row_number),
                city=_field(row, COLUMN_CITY, row_number),
                state=state,
                rack_id=rack_id,
                retail_price=price,
                price_observations=1,
            )
            continue
        merged += 1
        stations[opis_id] = replace(
            existing,
            retail_price=min(existing.retail_price, price),
            price_observations=existing.price_observations + 1,
        )
    ordered = tuple(stations[key] for key in sorted(stations))
    return ParseResult(ordered, excluded, merged)
