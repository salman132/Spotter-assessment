# ADR 0002 — One indexed spatial query for candidate stations

**Status:** Accepted · **Date:** 2026-12-07

## Context

For each uncached request we need every station within the corridor of a route that can be
thousands of miles long, with its position along the route and its distance from it.

## Decision

1. Python decodes the route polyline, simplifies it (~100 m) and computes cumulative
   geodesic distance at every vertex, scaled to the provider's route distance.
2. A single parameterized statement splits the simplified line into segments
   (`ST_DumpSegments`) and joins stations with
   `ST_DWithin(location, segment::geography, corridor_metres)`. Each short segment probes
   the GiST index with a small search area, so long diagonal routes stay selective.
3. For each station, the nearest segment wins (`DISTINCT ON`); the query returns the
   segment index, the fraction along that segment and the off-route distance, and only the
   columns the optimizer and response need.
4. Python turns (segment index, fraction) into a true mile marker.

A single-line `ST_LineLocatePoint` on a geometry in degrees was rejected: it distorts
positions by up to ~10% on routes that mix north–south and east–west legs, enough to make a
500-mile-range plan undrivable. A single long line would also defeat the index, because its
bounding box covers most of the country.

Alternatives (in-memory R-tree; bounding box in SQL plus exact distance in Python) are
compared in the design spec §3.1.

## Evidence

The `EXPLAIN (ANALYZE, BUFFERS)` output for a coast-to-coast route is added here by the
branch that implements the query, showing an index scan on the GiST index and the measured
execution time against the 50 ms budget (02 §8).
