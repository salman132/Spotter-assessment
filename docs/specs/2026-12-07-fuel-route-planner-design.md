# Fuel Route Planner — Design

**Date:** 2026-12-07 · **Status:** Approved for planning · **Standards:** `docs/standards/`

## 1. Intent

Build a Django API that, given a start and a finish location in the USA, returns:

1. the driving route and a map of it,
2. the most cost-effective places to buy fuel along the route for a vehicle with a
   **500-mile range** that achieves **10 miles per gallon**,
3. the total money spent on fuel.

Fuel prices come from the provided CSV. Routing comes from a free external API, which
should be called as little as possible (one call ideal, two or three acceptable). The API
must respond quickly. The code is reviewed by Spotter engineers and demonstrated in a short
video with Postman.

### 1.1 Goals

- Correct, provably cost-optimal fuel stops for the stated vehicle model.
- Fast: cached responses in tens of milliseconds, revalidation in single-digit
  milliseconds, at most one routing call per uncached request when coordinates are given.
- Production-grade engineering: clean layering, contract-first API, caching with correct
  invalidation, observability, tests written first, reproducible Docker setup.

### 1.2 Non-goals

- Live fuel prices, traffic, vehicle profiles other than the one stated, user accounts,
  saved trips, a front-end application beyond a simple map page.
- Exact positions of every truck stop (see §5.2).

### 1.3 Anti-goals (failure even if it "works")

- Fuel stops chosen by a naive rule (e.g. "stop every 500 miles", "cheapest overall")
  without regard to reachability and cost.
- Calling the routing provider for every request, or once per fuel stop.
- Geocoding fuel stations at request time.
- A response whose shape, headers or errors differ between endpoints.

## 2. Constraints

- Latest stable Django (6.1) and Python 3.13.
- Free routing provider: **OpenRouteService** (ORS). Free tier limits apply
  (directions ≈ 2,000/day, geocoding ≈ 1,000/day), which makes caching mandatory, not
  optional.
- The provided CSV has 8,151 rows: 620 are Canadian (out of scope), 678 station IDs repeat
  (6,738 unique IDs; 6,626 in the USA), and only 6 rows have street addresses — almost all
  are `I-44, EXIT 283 & US-69` style with a city and state.
- Delivery deadline: 2026-12-10 00:07.

## 3. Approaches considered

### 3.1 Where the "stations near the route" search runs

| Option | Trade-off | Decision |
|---|---|---|
| **A. PostGIS query with a GiST index** | One indexed SQL statement returns candidates, their position along the route and their distance from it. Uses the database for what it is best at; easy to prove with `EXPLAIN ANALYZE`. | **Chosen** |
| B. Load all stations into memory and use an R-tree in Python | Very fast, but duplicates the data per worker, needs a reload strategy on import, and hides the index from the database. | Rejected |
| C. Bounding-box filter in SQL, exact distance in Python | Simple, but moves heavy geometry work into Python and still scans many false positives on diagonal routes. | Rejected |

### 3.2 How PostGIS is used from Django

| Option | Trade-off | Decision |
|---|---|---|
| **A. Plain Django models + a database-generated `geography` column and GiST index created in a migration; spatial SQL lives in one repository** | No GDAL/GEOS system libraries in the application image or on developer machines; the spatial code is explicit and testable. | **Chosen** |
| B. GeoDjango (`django.contrib.gis`) | Rich ORM support, but heavy native dependencies in every image and on every machine for a single query. | Rejected |

### 3.3 Placing stations on the map (no coordinates in the CSV)

| Option | Trade-off | Decision |
|---|---|---|
| **A. Town centroid from the US Census Gazetteer** (places, then county subdivisions), offline, plus a one-off lookup for the few towns the Gazetteer does not name | Every station placed; 1–5 mile error; reproducible and public-domain data. Corridor widened to 10 miles by default. | **Chosen** |
| B. Match `I-xx, EXIT nn` to motorway exits in OpenStreetMap for about half the stations | ~0.1–0.5 mile accuracy for those stations, but about half a day of work and data-download risk. | Stretch goal only |
| C. Geocode each station online | ~6,600 lookups; free services allow ~1 per second or ~1,000 per day and forbid bulk use. | Rejected |

### 3.4 Choosing fuel stops

| Option | Trade-off | Decision |
|---|---|---|
| **A. Greedy "next cheaper station" algorithm** (the classic gas-station problem) | Provably optimal for a linear route with a fixed tank, O(n log n), easy to test against a brute-force reference. | **Chosen** |
| B. Dynamic programming over discretized fuel levels | Optimal but slower and approximate unless the fuel grid is fine. | Used only as the test oracle |
| C. Stop at the cheapest station near every 500-mile mark | Simple but not optimal and can strand the vehicle. | Rejected |

### 3.5 HTTP method for the endpoint

`GET` (chosen) makes the plan cacheable by HTTP caches and lets `ETag`/`If-None-Match`
work. `POST` would need payload-keyed caching only and cannot be revalidated.

## 4. API contract

The full rules are in `docs/standards/01-api-contract.md`; this section fixes the
endpoint-specific contract.

### 4.1 Request

`GET /api/v1/route-plans/?start=<loc>&finish=<loc>[&start_fuel_gallons=<n>][&corridor_miles=<n>][&cv=<int>]`

- `start`, `finish`: `lat,lng` (decimal degrees) or a US place name (`"Chicago, IL"`).
- `start_fuel_gallons`: 0–50, default **50 (full tank)** (see §6.3). Owner decision
  2026-12-07: the dataset's only California stations are in Imperial County, so an empty
  default would make every trip from Los Angeles, San Francisco or San Diego fail.
- `corridor_miles`: 1–25, default 10.
- `cv`: optional positive integer cache-version hint; ignored for caching.

> Amendment 1 to 01 §4.2 (approved 2026-12-07): the `geometry` parameter is dropped. The
> route is always returned as an encoded polyline, and the map GeoJSON carries a simplified
> line.

### 4.2 Response `200`

```json
{
  "success": true,
  "message": "Route plan computed successfully.",
  "data": {
    "start":  {"query": "chicago, il", "label": "Chicago, IL, USA", "lat": 41.87811, "lng": -87.62980, "resolved_by": "geocoder"},
    "finish": {"query": "39.7392,-104.9903", "label": "39.73920,-104.99030", "lat": 39.7392, "lng": -104.9903, "resolved_by": "coordinates"},
    "route": {
      "distance_miles": 1003.4,
      "duration_hours": 14.6,
      "bbox": [-104.9903, 39.7392, -87.6298, 41.87811],
      "polyline": "a~l~Fjk~uOwHJy@P..."
    },
    "vehicle": {"range_miles": 500, "mpg": 10, "tank_gallons": 50, "start_fuel_gallons": 0.0},
    "fuel_stops": [
      {
        "sequence": 1,
        "station": {
          "id": 20, "name": "PILOT TRAVEL CENTER #1243", "address": "I-8, EXIT 119 & SR-85",
          "city": "Gila Bend", "state": "AZ", "lat": 32.94776, "lng": -112.71683,
          "location_precision": "town"
        },
        "mile_marker": 3.2,
        "off_route_miles": 0.8,
        "price_per_gallon": 3.189,
        "gallons": 50.0,
        "cost": 159.45,
        "fuel_on_arrival_gallons": 0.0
      }
    ],
    "summary": {
      "total_gallons": 100.34,
      "total_fuel_cost": 331.27,
      "average_price_per_gallon": 3.301,
      "stops": 3,
      "stations_considered": 87
    },
    "map": {
      "geojson": {"type": "FeatureCollection", "features": []},
      "view_url": "/map/?finish=39.7392%2C-104.9903&start=chicago%2C+il"
    }
  },
  "meta": {
    "dataset_version": 1,
    "algorithm": "greedy-min-cost-v1",
    "routing_provider": "openrouteservice",
    "units": {"distance": "mile", "volume": "gallon", "currency": "USD"}
  },
  "links": {"self": "/api/v1/route-plans/?finish=39.7392%2C-104.9903&start=chicago%2C+il"}
}
```

Values above are illustrative. Field rules:

- `station.id` is the OPIS truckstop ID (stable, public, not a database key).
- `map.geojson` features: one `LineString` (route, simplified to ~100 m, property
  `role: "route"`), one `Point` each for start and finish (`role: "start" | "finish"`), and
  one `Point` per stop (`role: "fuel_stop"`, with `sequence`, `name`, `price_per_gallon`,
  `gallons`, `cost`).
- Rounding per 01 §7.3. `links.self` and `map.view_url` use the normalized parameters in
  alphabetical order, so they are deterministic.

### 4.3 Errors

Per 01 §8. Endpoint-specific mapping:

| Situation | Status / code |
|---|---|
| Missing/invalid/unknown parameter | 422 `VALIDATION_FAILED` |
| Place name not found | 422 `LOCATION_NOT_FOUND` (`errors[0].field` = `start`/`finish`) |
| Point outside the USA | 422 `LOCATION_OUTSIDE_USA` |
| Start and finish within 0.1 mile of each other | 422 `SAME_START_AND_FINISH` |
| ORS finds no route | 422 `ROUTE_NOT_FOUND` |
| No station reachable within range on some stretch | 422 `NO_FUEL_STATION_IN_RANGE` |
| ORS timeout / unavailable / bad response | 504 / 503 / 502 |

"In the USA" means the point is covered by the US national boundary polygon (Census
cartographic boundary, 1:20M, stored in the `us_boundary` table, `ST_Covers` check), and —
for geocoded names — the geocoder's ISO-3 country code is `USA`. A bounding box is not used: it
would accept Toronto, Montreal and Monterrey. The dataset has stations only in the
contiguous states; trips that cannot be driven there fail with `ROUTE_NOT_FOUND` or
`NO_FUEL_STATION_IN_RANGE`.

### 4.4 Headers and caching

Exactly as 01 §5, §10–§14. `X-Resource-Version` = fuel dataset version;
`Last-Modified` = the time this representation was generated, stored with it in the result
cache (amendment 3, approved 2026-12-07), so `If-Modified-Since` can never return a wrong
`304` after a route or version changes.

## 5. Data

### 5.1 Tables

**`fuel_stations`**

| Column | Type | Notes |
|---|---|---|
| `id` | `bigint` PK | internal |
| `opis_id` | `integer` | `UNIQUE` |
| `name` | `varchar(120)` | |
| `address` | `varchar(200)` | |
| `city` | `varchar(80)` | |
| `state` | `char(2)` | B-tree index |
| `rack_id` | `integer` | |
| `retail_price` | `numeric(7,4)` | `CHECK (retail_price > 0)`; lowest observed price for the ID |
| `price_observations` | `smallint` | rows merged into this station |
| `latitude`, `longitude` | `double precision` | `CHECK` valid ranges |
| `location` | `geography(Point,4326)` | `GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography) STORED`; **GiST index**; not mapped on the Django model |
| `location_source` | `varchar(16)` | `gazetteer-place`, `gazetteer-cousub`, `geocoder` |
| `location_precision` | `varchar(8)` | `town` (future: `exit`) |
| `created_at`, `updated_at` | `timestamptz` | |

**`fuel_dataset`** (version store, singleton row `id = 1`, `CHECK (id = 1)`)

| Column | Type |
|---|---|
| `version` | `integer NOT NULL` (0 before first import) |
| `source_sha256` | `char(64)` |
| `station_count`, `excluded_count` | `integer` |
| `imported_at` | `timestamptz` |
| `created_at`, `updated_at` | `timestamptz` |

**`us_boundary`** (reference data, one row)

| Column | Type |
|---|---|
| `id` | `smallint` PK, `CHECK (id = 1)` |
| `geom` | `geometry(MultiPolygon,4326)`, GiST index, not mapped on the model |
| `source` | `varchar(120)` (e.g. `cb_2024_us_nation_20m`) |
| `created_at`, `updated_at` | `timestamptz` |

Loaded by `import_us_boundary` from `data/us_boundary.geojson`, which is converted once from
the Census KML and committed (public domain).

No partitioning: ~6,600 rows fit in memory and the spatial predicate cannot prune
partitions (routes cross many states). The future trigger — daily price history — would
get its own `fuel_price_observations` table partitioned by month (ADR 0003).

### 5.2 Station placement pipeline (offline, run once, output committed)

Command `build_station_locations`:

1. Read the CSV; drop Canadian provinces; group by `OPIS Truckstop ID`.
2. Download the Census Gazetteer *places* and *county subdivisions* files (public domain)
   into an ignored cache directory.
3. Normalize names on both sides: ASCII-fold, uppercase, `SAINT`→`ST`, `FORT`→`FT`,
   `MOUNT`→`MT`, strip legal suffixes (`city`, `town`, `CDP`, `village`, `(balance)`, …),
   take the first part of consolidated names (`Indianapolis city (balance)`,
   `Nashville-Davidson metropolitan government (balance)`), and also try a space-free key
   (`MC CALLA` → `MCCALLA`).
4. Match `(town, state)`: places first, then county subdivisions.
5. For the remaining towns (≈ 1–3% expected), look up `"<town>, <state>, USA"` once each
   with the ORS geocoder (already on the outbound allowlist, 01 §15.3), restricted to the
   US, at most 1 request per second. Requires `ORS_API_KEY`.
6. Write `data/station_locations.csv` (`opis_id, latitude, longitude, location_source`)
   — committed, so nobody needs to re-run this to use the project. Report unmatched IDs;
   unmatched stations are excluded and counted.

Measured before design: steps 3–4 without consolidated-name handling already match 95.7%
of the 6,626 US stations.

### 5.3 Import

Command `import_fuel_stations [--csv data/fuel-prices-for-be-assessment.csv] [--locations data/station_locations.csv]`
calls `FuelDatasetImportService`:

1. Parse and validate rows; drop Canadian rows; group by ID; keep the lowest price
   (assumption: lowest price is what a cost-optimizing planner should use; recorded in the
   README); keep the first-seen name/address/city/state; count observations.
2. Compute the SHA-256 of both input files. If equal to the stored `source_sha256`, stop
   (idempotent, no version bump).
3. In one transaction: upsert all stations (`bulk_create(update_conflicts=True)` on
   `opis_id`, chunks of 1,000), delete stations no longer present (bounded by the explicit
   ID list), update the dataset row's checksum and counts, **and bump `version` atomically
   (`version = version + 1`) in the same transaction** (amendment 2, approved 2026-12-07):
   data and version can never disagree.
4. After commit, emit `fuel_dataset_imported(version)`; the listener writes the new version
   to the Redis mirror (04 §9). If that write fails, the command exits non-zero, and the
   mirror is reconciled from PostgreSQL at startup and by `/ready`.
5. `ANALYZE fuel_stations` after the transaction.

The Docker entrypoint runs `migrate` and then `import_fuel_stations`, so a fresh stack is
usable with one command.

## 6. Planning a route

### 6.1 Request flow and layering

```
RoutePlanView (controller: HTTP only)
 ├─ RoutePlanQuerySerializer → RoutePlanQuery (DTO)        validation + normalization
 └─ RoutePlanRepresentationService.get(query, if_none_match, if_modified_since)
      │   application service at the API boundary (ADR 0007): owns representations
      │   (body bytes, ETag, Last-Modified), never domain rules
      ├─ RepresentationStore (port) ── CachingRepresentationStore (Redis adapter)
      │     hit  → Representation; matching validators → NotModified
      └─ miss → under single-flight lock:
            RoutePlannerService.plan(query) → RoutePlan (DTO)       domain orchestration
              ├─ LocationResolver: coordinates, or GeocodingProvider (port)
              │      └─ CachingGeocodingProvider → OrsGeocodingProvider
              ├─ BoundaryRepository.covers(point)                   USA check (PostGIS)
              ├─ RoutingProvider (port)
              │      └─ CachingRoutingProvider → OrsRoutingProvider (driving-hgv)
              ├─ route geometry: decode → simplify → cumulative geodesic distances
              ├─ FuelStationRepository.find_along_route(...)        one SQL statement
              └─ optimize(...)                                      pure function
            RoutePlanRenderer: RoutePlan → canonical JSON bytes → ETag (SHA-256 of bytes)
            RepresentationStore.put(...)
```

The view never touches Redis, the database or HTTP clients. The planner service never
knows about bytes, ETags or the cache. Redis appears only inside caching adapters, the
rate limiter and the version store (04 §2.3).

External calls per uncached request: **1** when both ends are coordinates; **2–3** when
place names must be geocoded (and 1 once those geocodes are cached).

### 6.2 Route geometry and candidate query

**In Python (domain, pure functions, fully unit-tested):**

1. Decode the ORS encoded polyline (precision 5) into `[(lat, lng), ...]`.
2. Simplify with Ramer–Douglas–Peucker at ~100 m tolerance (computed on a local
   equirectangular projection), always keeping the first and last vertex.
3. Compute the cumulative **geodesic (haversine) distance** in miles at every vertex of the
   simplified line, then scale it so the final value equals the ORS route distance.
   Mile markers are therefore true distances along the route, not fractions of a line
   measured in degrees.

**In SQL (one parameterized statement in `FuelStationRepository`):**

```sql
WITH route AS (SELECT ST_GeomFromText(%(wkt)s, 4326) AS geom),
segments AS (
  SELECT (d).path[1] AS segment_index, (d).geom AS segment
  FROM route, ST_DumpSegments(route.geom) AS d
)
SELECT DISTINCT ON (s.id)
       s.opis_id, s.name, s.address, s.city, s.state, s.retail_price,
       s.latitude, s.longitude, s.location_precision,
       seg.segment_index,
       ST_LineLocatePoint(seg.segment, s.location::geometry) AS segment_fraction,
       ST_Distance(s.location, seg.segment::geography)       AS off_route_metres
FROM segments seg
JOIN fuel_stations s
  ON ST_DWithin(s.location, seg.segment::geography, %(corridor_metres)s)
ORDER BY s.id, off_route_metres;
```

- Each short segment probes the GiST index with a small search area, so long diagonal
  routes stay selective (a single long line would have a bounding box covering most of the
  country).
- For each station, the nearest segment wins. Python computes
  `mile_marker = cumulative[segment_index - 1] + segment_fraction × segment_length`.
  Over one ~100 m–few-km segment, the degree-space fraction error is negligible.
- A route that doubles back assigns a station to its nearest leg (documented limitation).
- Target ≤ 50 ms for a coast-to-coast route; `EXPLAIN (ANALYZE, BUFFERS)` recorded in ADR 0002.

### 6.3 Optimizer

Pure function in `domain/optimizer.py`, no Django imports.

**Inputs:** route length `L` (miles), candidate stations `(mile_marker, price)`, range
`R = 500`, `mpg = 10`, tank `C = 50`, start fuel `f0` (gallons, default 50), corridor `k`.

**Model and assumptions** (all recorded in the README):

- The vehicle consumes `1/mpg` gallons per route mile; detours to stations are not added
  (the off-route distance is placement error, not a real detour, because stations are at
  highway exits but placed at town centres).
- Only fuel **bought along the way** is costed. The fuel already in the tank at departure
  is not priced. With the default full tank, trips up to 500 miles cost $0.
- The vehicle may arrive at the finish with any fuel level ≥ 0; the plan buys only what it
  needs.
- **Near-start stations:** stations with `mile_marker ≤ k` are treated as being at mile 0
  (the driver can fuel there before setting off), for any `f0`. This keeps the result
  monotonic: more start fuel never makes a trip fail.
- Equal prices: prefer the farther station (fewer stops).

**Algorithm (greedy, optimal for this model):**

```
positions: snap stations with mile ≤ k to 0; sort by (mile, price)
state: position p = 0, fuel f = f0, current price = +∞ (virtual start: cannot buy)

loop:
  reach = p + f·mpg                          (how far we can go right now)
  if at a station: max_reach = p + R         (how far a full tank would go)
  else:            max_reach = reach         (virtual start)

  if L ≤ max_reach and no station strictly cheaper than here lies in (p, L):
      buy max(0, (L − p)/mpg − f) here; arrive; done
  j = first station after p with price < price(p) and mile(j) ≤ max_reach
  if j exists:
      buy max(0, (mile(j) − p)/mpg − f) here; drive to j
  else if at a station:
      fill to C here; drive to the cheapest station in (p, p + R]  (ties → farther)
  else (virtual start, nothing cheaper than +∞ in reach means no station in reach):
      fail NO_FUEL_STATION_IN_RANGE
  if no station is reachable from a station and L > p + R: fail NO_FUEL_STATION_IN_RANGE
```

At the virtual start every station is "cheaper than +∞", so the vehicle drives to the first
station within `reach` and continues from there; this is exactly the greedy algorithm with a
start node whose price is infinite. "Next cheaper" for every station comes from a monotonic
stack (O(n)); "cheapest in window" from a sparse table (O(n log n) build, O(1) query).

**Test oracle:** dynamic programming over fuel levels in 0.1-gallon steps. Generated test
instances put stations on a **whole-mile grid** with whole-mile `L` and `R`, so every exact
purchase is a multiple of 0.1 gallon and greedy and oracle costs must match to the cent.
Hypothesis property tests also assert: fuel never negative, never above `C`, the vehicle
reaches `L`, and adding start fuel never increases cost.

### 6.4 Routing provider (ORS)

- Base URL `https://api.heigit.org` (setting `ORS_BASE_URL`). The old host
  `api.openrouteservice.org` was retired on 2026-11-24 and now answers `410 Gone`.
- Directions: `POST /openrouteservice/v2/directions/{profile}` with
  `{"coordinates": [[lng,lat],[lng,lat]], "instructions": false}` → encoded polyline,
  distance (m), duration (s), bbox. Profile is a setting (`ORS_PROFILE`, default
  `driving-hgv`, Spotter being a trucking company).
- Geocoding (Pelias): `GET /pelias/v1/search?text=…&boundary.country=US&size=1`; the
  feature's `properties.country_a` is the ISO-3 code (`USA`).
- Measured 2026-12-07 from Dhaka with a valid key: Chicago → Denver directions 0.58–0.81 s
  warm (one cold first call 3.3 s); ~0.19 s of each call is connection setup, removed by
  the shared keep-alive client.
- Timeouts, one retry, circuit breaker, allowlist and `Authorization` header per 01 §15.
- ORS errors mapped: no route → `ROUTE_NOT_FOUND`; 4xx other than 429 → `ROUTING_PROVIDER_ERROR`;
  timeouts → `ROUTING_PROVIDER_TIMEOUT`; open breaker / connection failure →
  `ROUTING_PROVIDER_UNAVAILABLE`.

### 6.5 Caching

Exactly 04 §4.3 key families. Representation entries store body bytes + ETag +
Last-Modified (generation time). The request key is computed from the normalized parameters
before any I/O; the dataset version is read from the Redis mirror (falling back to
PostgreSQL). `us_boundary` and the vehicle constants never change at runtime.

## 7. Code structure

```
config/                     settings, urls, wsgi, asgi
apps/core/                  envelope renderer, exception handler, middleware
                            (request ID, trace context, request record, security headers,
                            rate limit), health views, metrics, redis client, cache primitives
apps/fuel_stations/         models (stations, dataset, us_boundary), migrations, repositories
                            (spatial SQL, boundary check), import service, placement builder,
                            management commands, signals + version store
apps/route_plans/
  api/                      views.py, serializers.py, urls.py, representation.py
                            (RoutePlanRepresentationService, RoutePlanRenderer)
  domain/                   dto.py, ports.py, optimizer.py, errors.py, polyline.py,
                            geometry.py (simplify, haversine, cumulative distances)
  services/                 route_planner.py, location_resolver.py
  infrastructure/           ors.py (geocoding + routing adapters), caching.py
                            (caching adapters, representation store)
  container.py              composition root
  templates/route_plans/map.html
data/                       source CSV, station_locations.csv
docs/                       standards, specs, plans, adr, api/openapi.yaml, postman/
tests/                      unit/, integration/, api/, e2e/
```

## 8. Delivery

- Docker: multi-stage `Dockerfile` (builder with `uv`, slim runtime, non-root, healthcheck);
  `docker-compose.yml` with `db` (`postgis/postgis:17-3.5`), `redis` (password,
  `volatile-lru`), `web` (gunicorn).
- CI (GitHub Actions): commit messages, Ruff, mypy, pytest with PostGIS and Redis service
  containers and coverage gates, OpenAPI drift, `pip-audit`, Docker build.
- Docs: README (setup, design summary, assumptions, budgets with measured numbers, alert
  thresholds, dependency list), ADRs, OpenAPI, Postman collection, map page.

## 9. Dependencies (approved by this design)

Runtime: `django`, `djangorestframework`, `drf-spectacular`, `psycopg[binary,pool]`,
`redis[hiredis]`, `httpx`, `orjson`, `django-prometheus`, `gunicorn`.
Development: `pytest`, `pytest-django`, `pytest-cov`, `respx`, `hypothesis`, `ruff`,
`mypy`, `django-stubs`, `djangorestframework-stubs`, `pip-audit`.
Polyline encoding/decoding is implemented in-house (~40 lines, fully tested) instead of
adding a dependency.

## 10. Open items left to the builder

- Exact Server-Timing metric set beyond the names fixed in 01 §11.
- Exact Prometheus metric names (follow `route_planner_*` prefix).
- Map page styling.

## 11. Assumptions to state in the README

1. Lowest observed price per station ID is used.
2. Stations are placed at town centres (1–5 mile error); `off_route_miles` is approximate.
3. Detour distance to a station is not added to fuel consumption.
4. The vehicle departs with a full tank by default; that fuel is not priced. Only fuel
   bought along the way is costed. `start_fuel_gallons` changes the starting level.
5. Stations within the corridor of the start count as available before departure.
6. The vehicle may arrive at the finish with fuel left; it buys only what it needs.
7. Only US stations are used; Canadian rows are excluded.
