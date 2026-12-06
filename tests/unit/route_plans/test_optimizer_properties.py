import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from apps.route_plans.domain.errors import NoFuelStationInRangeError
from apps.route_plans.domain.optimizer import Purchase, StationPoint, optimize_fuel
from tests.unit.route_plans.oracle import min_cost_dp

RANGE, MPG, TANK, NEAR = 500, 10, 50, 10


@st.composite
def trips(draw: st.DrawFn) -> tuple[int, list[StationPoint], int]:
    route_miles = draw(st.integers(min_value=1, max_value=3000))
    miles = draw(st.lists(st.integers(min_value=0, max_value=3000), max_size=25))
    stations = sorted(
        (StationPoint(float(m), draw(st.integers(2500, 5000)) / 1000) for m in miles),
        key=lambda station: station.mile,
    )
    start_fuel = draw(st.integers(min_value=0, max_value=TANK))
    return route_miles, stations, start_fuel


def run(route_miles: int, stations: list[StationPoint], start_fuel: int) -> float | None:
    try:
        purchases = optimize_fuel(
            route_miles,
            stations,
            range_miles=RANGE,
            mpg=MPG,
            tank_gallons=TANK,
            start_fuel_gallons=start_fuel,
            near_start_miles=NEAR,
        )
    except NoFuelStationInRangeError:
        return None
    assert_feasible(route_miles, stations, start_fuel, purchases)
    return sum(p.gallons * stations[p.station_index].price for p in purchases)


def assert_feasible(
    route_miles: int, stations: list[StationPoint], start_fuel: int, purchases: list[Purchase]
) -> None:
    fuel, position = float(start_fuel), 0.0
    for purchase in purchases:
        mile = stations[purchase.station_index].mile
        mile = 0.0 if mile <= NEAR else mile
        fuel -= (mile - position) / MPG
        assert fuel >= -1e-9
        assert purchase.fuel_on_arrival == pytest.approx(fuel, abs=1e-9)
        assert purchase.gallons > 0
        fuel += purchase.gallons
        assert fuel <= TANK + 1e-9
        position = mile
    assert fuel - (route_miles - position) / MPG >= -1e-9


@settings(max_examples=300, deadline=None)
@given(trips())
def test_greedy_cost_equals_exact_oracle(trip: tuple[int, list[StationPoint], int]) -> None:
    route_miles, stations, start_fuel = trip
    greedy = run(route_miles, stations, start_fuel)
    oracle = min_cost_dp(
        route_miles,
        stations,
        range_miles=RANGE,
        mpg=MPG,
        start_fuel_gallons=start_fuel,
        near_start_miles=NEAR,
    )
    if oracle is None:
        assert greedy is None
    else:
        assert greedy == pytest.approx(oracle, abs=1e-6)


@settings(max_examples=150, deadline=None)
@given(trips(), st.integers(min_value=1, max_value=TANK))
def test_more_start_fuel_never_costs_more(
    trip: tuple[int, list[StationPoint], int], extra: int
) -> None:
    route_miles, stations, start_fuel = trip
    base = run(route_miles, stations, start_fuel)
    more = run(route_miles, stations, min(TANK, start_fuel + extra))
    if base is not None:
        assert more is not None
        assert more <= base + 1e-6


@st.composite
def feasible_trips(draw: st.DrawFn) -> tuple[int, list[StationPoint], int]:
    """Trips that always have a plan: stations no more than one range apart."""
    gaps = draw(st.lists(st.integers(min_value=1, max_value=RANGE), min_size=3, max_size=30))
    miles: list[int] = [draw(st.integers(min_value=0, max_value=NEAR))]  # reachable when empty
    effective = 0  # stations within NEAR count as mile 0, so gaps are measured from here
    for gap in gaps:
        mile = effective + gap
        miles.append(mile)
        effective = 0 if mile <= NEAR else mile
    miles.sort()  # only snapped stations (<= NEAR) can be out of order
    last = miles[-1]  # stations at or after the finish are ignored, so finish after it
    effective_last = 0 if last <= NEAR else last
    route_miles = last + draw(st.integers(min_value=1, max_value=RANGE - (last - effective_last)))
    stations = [StationPoint(float(m), draw(st.integers(2500, 5000)) / 1000) for m in miles]
    return route_miles, stations, draw(st.integers(min_value=0, max_value=TANK))


@settings(max_examples=400, deadline=None)
@given(feasible_trips())
def test_greedy_matches_oracle_on_multi_stop_trips(
    trip: tuple[int, list[StationPoint], int],
) -> None:
    route_miles, stations, start_fuel = trip
    greedy = run(route_miles, stations, start_fuel)
    oracle = min_cost_dp(
        route_miles,
        stations,
        range_miles=RANGE,
        mpg=MPG,
        start_fuel_gallons=start_fuel,
        near_start_miles=NEAR,
    )
    assert oracle is not None
    assert greedy == pytest.approx(oracle, abs=1e-6)


def test_feasible_generator_produces_multi_stop_plans() -> None:
    from hypothesis import find

    def stops(trip: tuple[int, list[StationPoint], int]) -> int:
        route_miles, stations, start_fuel = trip
        return len(
            optimize_fuel(
                route_miles,
                stations,
                range_miles=RANGE,
                mpg=MPG,
                tank_gallons=TANK,
                start_fuel_gallons=start_fuel,
                near_start_miles=NEAR,
            )
        )

    assert stops(find(feasible_trips(), lambda trip: stops(trip) >= 4)) >= 4
