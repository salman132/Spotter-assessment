import time

import pytest

from apps.route_plans.domain.errors import NoFuelStationInRangeError
from apps.route_plans.domain.optimizer import Purchase, StationPoint, optimize_fuel

V = {"range_miles": 500.0, "mpg": 10.0, "tank_gallons": 50.0, "near_start_miles": 10.0}


def cost(purchases: list[Purchase], stations: list[StationPoint]) -> float:
    return sum(p.gallons * stations[p.station_index].price for p in purchases)


def test_trip_within_start_fuel_needs_no_stops() -> None:
    assert optimize_fuel(300, [StationPoint(100, 3.0)], start_fuel_gallons=50, **V) == []


def test_buys_just_enough_to_reach_cheaper_station() -> None:
    stations = [StationPoint(0, 4.0), StationPoint(200, 3.0)]
    purchases = optimize_fuel(700, stations, start_fuel_gallons=0, **V)
    assert [(p.station_index, p.gallons) for p in purchases] == [(0, 20.0), (1, 50.0)]
    assert purchases[1].fuel_on_arrival == 0.0


def test_fills_up_when_no_cheaper_station_in_range() -> None:
    stations = [StationPoint(0, 3.0), StationPoint(450, 4.0), StationPoint(480, 3.5)]
    purchases = optimize_fuel(900, stations, start_fuel_gallons=0, **V)
    assert purchases[0] == Purchase(0, 50.0, 0.0)
    assert purchases[1].station_index == 2
    assert purchases[1].fuel_on_arrival == pytest.approx(2.0)
    assert purchases[1].gallons == pytest.approx(40.0)


def test_buys_only_what_is_needed_to_finish() -> None:
    purchases = optimize_fuel(650, [StationPoint(300, 3.0)], start_fuel_gallons=50, **V)
    assert purchases == [Purchase(0, 15.0, 20.0)]


def test_near_start_station_counts_as_mile_zero_when_empty() -> None:
    purchases = optimize_fuel(100, [StationPoint(8, 3.0)], start_fuel_gallons=0, **V)
    assert purchases == [Purchase(0, 10.0, 0.0)]


def test_empty_start_without_near_station_raises() -> None:
    with pytest.raises(NoFuelStationInRangeError):
        optimize_fuel(100, [StationPoint(30, 3.0)], start_fuel_gallons=0, **V)


def test_gap_longer_than_range_raises() -> None:
    stations = [StationPoint(0, 3.0), StationPoint(600, 3.0)]
    with pytest.raises(NoFuelStationInRangeError):
        optimize_fuel(1200, stations, start_fuel_gallons=0, **V)


def test_equal_prices_prefer_farther_station() -> None:
    stations = [StationPoint(0, 3.0), StationPoint(300, 3.2), StationPoint(450, 3.2)]
    purchases = optimize_fuel(900, stations, start_fuel_gallons=0, **V)
    assert purchases[1].station_index == 2


def test_stations_after_the_finish_are_ignored() -> None:
    stations = [StationPoint(0, 3.0), StationPoint(950, 1.0)]
    purchases = optimize_fuel(400, stations, start_fuel_gallons=0, **V)
    assert purchases == [Purchase(0, 40.0, 0.0)]


def test_cheaper_station_beyond_finish_does_not_cause_overbuying() -> None:
    stations = [StationPoint(0, 4.0), StationPoint(300, 3.0)]
    purchases = optimize_fuel(250, stations, start_fuel_gallons=0, **V)
    assert purchases == [Purchase(0, 25.0, 0.0)]


def test_unsorted_stations_are_rejected() -> None:
    with pytest.raises(ValueError, match="sorted"):
        optimize_fuel(
            900, [StationPoint(200, 3.0), StationPoint(100, 3.0)], start_fuel_gallons=0, **V
        )


def test_start_fuel_above_tank_is_rejected() -> None:
    with pytest.raises(ValueError, match="start_fuel_gallons"):
        optimize_fuel(900, [], start_fuel_gallons=60, **V)


def test_optimizer_handles_1000_stations_under_10ms() -> None:
    stations = [StationPoint(i * 3.0, 3.0 + (i * 7919 % 1000) / 1000) for i in range(1000)]
    runs = []
    for _ in range(20):
        started = time.perf_counter()
        optimize_fuel(2990, stations, start_fuel_gallons=0, **V)
        runs.append((time.perf_counter() - started) * 1000)
    assert sorted(runs)[len(runs) // 2] < 10.0
