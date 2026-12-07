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
- First build: all 6,626 placed — but a review found ~20 stations 50–1,750 miles off:
  the geocoder fallback accepted same-named towns in other states (e.g. "Newport, MI"
  placed in Newport, CA), and same-named Census places resolved by file order (e.g.
  Middlebury IN placed at a rural CDP instead of the town on I-80).
- Current build (`build_station_locations`, 2026-12-07), after state-checked fallback
  and ranked, ambiguity-aware Census keys: **6,614 / 6,626 placed** — 6,289 Census
  places, 142 county subdivisions, 183 via the geocoder. 17 stations moved by more than
  25 miles versus the first build; spot checks against their interstate exits confirm the
  new positions (Middlebury IN, Wilmington IL, Marietta OK, Webster City IA, Lake Butler
  FL, Seymour WI, Taylor MO, Fairfield NJ).

## Known limitations

- **12 stations (0.18%) are excluded** rather than guessed: Amite LA (4), Moapa NV (2),
  Curtis Bay MD (2), Newport MI, Westover MD, South Coffeyville OK, Liberty PA. Neither the
  Census names nor a state-checked geocoder lookup placed them.
- **Same-named towns in one state** (e.g. the two towns of Lewis, NY) cannot be told apart
  at town level; the geocoder's choice may be the wrong one. Exit-level placement
  (stretch goal) resolves this.
