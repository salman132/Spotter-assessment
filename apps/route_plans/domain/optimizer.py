"""Minimum-cost refuelling along a route (spec §6.3, ADR 0005).

Pure functions: no Django, no I/O. Positions are route miles from the start.
"""

import itertools
from collections.abc import Sequence
from dataclasses import dataclass

from apps.route_plans.domain.errors import NoFuelStationInRangeError

_EPSILON = 1e-9


@dataclass(frozen=True, slots=True)
class StationPoint:
    mile: float
    price: float


@dataclass(frozen=True, slots=True)
class Purchase:
    station_index: int
    gallons: float
    fuel_on_arrival: float


class _CheapestInRange:
    """Sparse table answering "cheapest station in index range [lo, hi]" in O(1).

    Ties go to the farther station (higher index), which means fewer stops.
    """

    def __init__(self, prices: Sequence[float]) -> None:
        self._prices = prices
        size = len(prices)
        self._table: list[list[int]] = [list(range(size))]
        width = 1
        while width * 2 <= size:
            previous = self._table[-1]
            self._table.append(
                [
                    self._better(previous[i], previous[i + width])
                    for i in range(size - 2 * width + 1)
                ]
            )
            width *= 2

    def _better(self, a: int, b: int) -> int:
        if self._prices[a] != self._prices[b]:
            return a if self._prices[a] < self._prices[b] else b
        return max(a, b)

    def query(self, lo: int, hi: int) -> int:
        level = (hi - lo + 1).bit_length() - 1
        row = self._table[level]
        return self._better(row[lo], row[hi - (1 << level) + 1])


def _next_cheaper(prices: Sequence[float]) -> list[int | None]:
    """For each station, the first later station with a strictly lower price."""
    result: list[int | None] = [None] * len(prices)
    stack: list[int] = []
    for index in range(len(prices) - 1, -1, -1):
        while stack and prices[stack[-1]] >= prices[index]:
            stack.pop()
        result[index] = stack[-1] if stack else None
        stack.append(index)
    return result


def _last_within(positions: Sequence[float], limit: float, start: int) -> int:
    """Index of the last station at or before `limit`, searching from `start` (binary search)."""
    lo, hi = start, len(positions) - 1
    while lo < hi:
        middle = (lo + hi + 1) // 2
        if positions[middle] <= limit + _EPSILON:
            lo = middle
        else:
            hi = middle - 1
    return lo


def optimize_fuel(
    route_miles: float,
    stations: Sequence[StationPoint],
    *,
    range_miles: float,
    mpg: float,
    tank_gallons: float,
    start_fuel_gallons: float,
    near_start_miles: float,
) -> list[Purchase]:
    """Return the cheapest purchases that complete the route, in route order.

    Stations within `near_start_miles` of the start count as reachable before departure.
    Raises NoFuelStationInRangeError when some stretch cannot be covered.
    """
    if not 0 <= start_fuel_gallons <= tank_gallons:
        raise ValueError("start_fuel_gallons must be between 0 and tank_gallons")
    if any(a.mile > b.mile for a, b in itertools.pairwise(stations)):
        raise ValueError("stations must be sorted by mile")

    usable = [i for i, s in enumerate(stations) if s.mile < route_miles]
    positions = [0.0 if stations[i].mile <= near_start_miles else stations[i].mile for i in usable]
    prices = [stations[i].price for i in usable]

    fuel = start_fuel_gallons
    if route_miles <= fuel * mpg + _EPSILON:
        return []
    if not usable or positions[0] > fuel * mpg + _EPSILON:
        raise NoFuelStationInRangeError

    next_cheaper = _next_cheaper(prices)
    cheapest = _CheapestInRange(prices)
    purchases: list[Purchase] = []

    current = 0
    fuel -= positions[0] / mpg
    while True:
        position = positions[current]
        arrival = fuel
        cheaper = next_cheaper[current]
        following: int | None
        if cheaper is not None and positions[cheaper] <= position + range_miles + _EPSILON:
            # A cheaper station is reachable: buy just enough to get there (or to finish first).
            target = min(positions[cheaper], route_miles)
            following = cheaper if positions[cheaper] < route_miles else None
            bought = max(0.0, (target - position) / mpg - fuel)
        elif route_miles <= position + range_miles + _EPSILON:
            # Nothing cheaper before the finish: buy just enough to finish.
            target, following = route_miles, None
            bought = max(0.0, (target - position) / mpg - fuel)
        else:
            # Nothing cheaper in range: fill up and go to the cheapest station in range.
            last = _last_within(positions, position + range_miles, current)
            if last == current:
                raise NoFuelStationInRangeError
            following = cheapest.query(current + 1, last)
            target = positions[following]
            bought = tank_gallons - fuel

        if bought > _EPSILON:
            purchases.append(Purchase(usable[current], bought, max(0.0, arrival)))
            fuel += bought
        fuel -= (target - position) / mpg

        if following is None:
            return purchases
        current = following
