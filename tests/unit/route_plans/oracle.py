"""Exact dynamic-programming reference solver for the optimizer tests.

Fuel is counted in "mile units": one unit moves the vehicle one mile. With whole-mile
station positions, every optimal purchase is a whole number of units, so the result is
exact rather than approximate.
"""

from collections.abc import Sequence

from apps.route_plans.domain.optimizer import StationPoint

INFINITY = float("inf")


def min_cost_dp(
    route_miles: int,
    stations: Sequence[StationPoint],
    *,
    range_miles: int,
    mpg: int,
    start_fuel_gallons: int,
    near_start_miles: int,
) -> float | None:
    capacity = range_miles
    start_units = min(start_fuel_gallons * mpg, capacity)
    nodes = sorted(
        (0 if s.mile <= near_start_miles else int(s.mile), s.price)
        for s in stations
        if s.mile < route_miles
    )
    arrive = [INFINITY] * (capacity + 1)
    arrive[start_units] = 0.0
    position = 0
    for node_position, price in [*nodes, (route_miles, INFINITY)]:
        distance = node_position - position
        moved = [INFINITY] * (capacity + 1)
        for fuel in range(distance, capacity + 1):
            moved[fuel - distance] = arrive[fuel]
        if node_position == route_miles:
            best = min(moved)
            return None if best == INFINITY else best
        unit_price = price / mpg
        best_so_far = INFINITY
        departed = [INFINITY] * (capacity + 1)
        for fuel in range(capacity + 1):
            best_so_far = min(best_so_far + unit_price, moved[fuel])
            departed[fuel] = best_so_far
        arrive = departed
        position = node_position
    return None
