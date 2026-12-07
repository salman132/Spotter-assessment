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

Measured 2026-12-07 on the full dataset (6,626 stations, PostgreSQL 17 + PostGIS 3.7,
Apple Silicon, Docker), with a real `driving-hgv` route San Francisco → New York
(2,906.7 miles, 20,591 vertices, simplified at 100 m to 1,709 vertices / 1,708 segments),
corridor 10 miles:

```
Unique  (actual time=…  rows=470 loops=1)
  ->  Sort  (Sort Key: s.id, st_distance(...))  Sort Method: quicksort  Memory: 1007kB
        ->  Nested Loop  (rows=6202 loops=1)
              ->  Function Scan on st_dumpsegments dump  (rows=1708 loops=1)
              ->  Index Scan using fuel_stations_location_gist on fuel_stations s
                    (actual time=0.009..0.016 rows=4 loops=1708)
                    Index Cond: (location && _st_expand((dump.geom)::geography, '16093.44'))
                    Filter: st_dwithin(location, (dump.geom)::geography, '16093.44', true)
                    Buffers: shared hit=10822
Planning Time: 0.689 ms
Execution Time: 46.357 ms
```

- The GiST index is used once per segment (about 4 rows each); all pages come from memory.
- 470 candidate stations for the longest US route.
- PostgreSQL JIT compilation added ~7 ms (53.1 ms → 46.4 ms) with no benefit for this
  query, so application sessions set `jit=off` (`config/settings.py`, tested).
- End to end through the repository (transfer + mapping): p50 53 ms, p95 60 ms for this
  worst-case route. Shorter routes have proportionally fewer segments.
- Python preparation on the same route: polyline decode 30 ms, Douglas–Peucker 114 ms
  (cold path only; cached afterwards).
