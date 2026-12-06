# ADR 0005 — Greedy min-cost fuel optimizer

**Status:** Accepted · **Date:** 2026-12-07

## Context

Given stations at known positions along a route with known prices, a tank of fixed
capacity and a fixed consumption rate, choose where and how much to buy so the trip is
completed at minimum cost. This is the classic "gas station problem" on a line.

## Decision

Use the greedy algorithm: at each station, if a cheaper station is reachable on a full
tank, buy just enough to reach the first such station; otherwise fill the tank and move to
the cheapest station reachable. Buy only what is needed to reach the finish.

"Next cheaper station" is precomputed for all stations with a monotonic stack (O(n));
"cheapest station in the next 500 miles" uses a sparse table (O(1) per query). Total
O(n log n).

## Why it is optimal

Any gallon bought at a station could only be replaced by a gallon bought at a station that
is reachable while that gallon is still in the tank. Buying just enough to reach the next
cheaper station never pays more than necessary for fuel that could have been bought
cheaper later; filling up when no cheaper station is in reach buys as much as possible at
the cheapest price available for that stretch.

## Verification

A dynamic-programming solver over discretized fuel levels serves as a test oracle.
Property-based tests generate random routes and prices and assert that the greedy cost
equals the oracle cost (within rounding), and that the vehicle never runs dry and never
exceeds its tank.
