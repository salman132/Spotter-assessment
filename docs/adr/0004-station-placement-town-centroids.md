# ADR 0004 — Place stations at town centroids

**Status:** Accepted · **Date:** 2026-12-07

## Context

The CSV has no coordinates. Of 6,626 US station IDs, only 6 have a street address; the rest
look like `I-44, EXIT 283 & US-69` plus city and state. Street-address geocoders cannot
place them, and per-station online geocoding is rate-limited and not permitted in bulk.

## Decision

Place each station at the internal point of its town from the US Census Gazetteer
(incorporated places and census-designated places first, then county subdivisions), using
normalized names. The few towns not in the Gazetteer are looked up once each through the
routing provider's geocoder (already on the outbound allowlist) at ≤ 1 request per second. The result is committed as
`data/station_locations.csv`, so the project never geocodes at request time.

The default search corridor is widened to 10 miles to absorb the placement error, and every
station carries `location_source` and `location_precision = town`.

## Consequences

- 1–5 mile placement error; `off_route_miles` is approximate and documented as such.
- A stretch goal can upgrade about half the stations to exit-level precision by matching
  `I-xx, EXIT nn` against OpenStreetMap motorway junctions, without schema changes.

## Evidence

- Pre-design measurement: 95.7% of US stations matched before handling consolidated city
  names and spacing variants.
- Final build (`build_station_locations`, 2026-12-07): **6,626 / 6,626 placed** —
  6,311 Census places, 129 county subdivisions, 186 via the geocoder fallback
  (135 distinct towns, one call each at 1 request/second, 2 min 19 s). Offline matching
  alone reaches 97.2%.
