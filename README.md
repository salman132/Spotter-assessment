# Fuel Route Planner API

A Django API that plans a truck route between two locations in the USA and returns the
route, a map of it, the **cheapest places to buy fuel** for a vehicle with a **500-mile
range at 10 MPG**, and the **total fuel cost**. Fuel prices come from the provided dataset;
routing comes from OpenRouteService.

![Chicago to Denver: route and fuel stops](docs/images/map-chicago-denver.jpg)

```bash
curl -s 'http://localhost:8000/api/v1/route-plans/?start=Chicago,%20IL&finish=Denver,%20CO' | jq .data.summary
```

```json
{"total_gallons": 50.08, "total_fuel_cost": 140.88, "average_price_per_gallon": 2.813, "stops": 2, "stations_considered": 200}
```

The truck starts with a full tank (500 miles), tops up 5.67 gal at Gretna, NE ($2.921) to
reach a cheaper station, then buys 44.41 gal at Waco, NE ($2.799) — enough to finish.

## Contents

- [Quick start](#quick-start)
- [API](#api)
- [How it works](#how-it-works)
- [Performance](#performance)
- [Assumptions and limitations](#assumptions-and-limitations)
- [Engineering](#engineering)
- [Observability](#observability)
- [Local development](#local-development)
- [Dependencies](#dependencies)

## Quick start

Requirements: Docker with Compose v2, and a free OpenRouteService key
(<https://openrouteservice.org/dev/#/signup> → Dashboard → *Request a token* → Standard).

```bash
cp .env.example .env          # then set ORS_API_KEY=<your key> in .env
docker compose up --build -d  # PostgreSQL+PostGIS, Redis, the API (migrates and imports data on start)
```

- API: <http://localhost:8000/api/v1/route-plans/?start=Chicago,%20IL&finish=Denver,%20CO>
- Map: <http://localhost:8000/map/?start=Chicago,%20IL&finish=Denver,%20CO> — summary panel, an animated A → B drive that pauses at each fuel stop, and a clickable itinerary with Navigate links and Print (respects reduced-motion). Trip options (fuel at start, max distance off route), the other stations coloured by price, and layer toggles for labels and stations.
- OpenAPI 3.1 contract: <http://localhost:8000/api/v1/schema/> (also [`docs/api/openapi.yaml`](docs/api/openapi.yaml))
- Postman: import [`docs/postman/route-planner.postman_collection.json`](docs/postman/route-planner.postman_collection.json) — every response has a **Visualize** tab with status, cache result, server time and a per-phase breakdown from `Server-Timing`
- Health: `/live`, `/ready`, `/health`; metrics at `/metrics`

**No key yet?** Without `ORS_API_KEY` the stack starts and logs a `core.W001` warning, and
route plans return `502 ROUTING_PROVIDER_ERROR` (the provider answers 401). To try the API
offline, run the bundled stand-in instead. It returns one recorded San Francisco → New York
route for any coordinates, so use `lat,lng` values (place names all geocode to one point):

```bash
ORS_BASE_URL=http://ors-stub:8080 docker compose --profile stub up --build -d
```

The API image is multi-stage (uv builder → slim runtime, non-root, health check, 217 MB).
The database image is official PostgreSQL 17 with PostGIS from the PostgreSQL apt
repository, so it runs natively on both amd64 and arm64.

## API

### `GET /api/v1/route-plans/`

| Parameter | Required | Description | Default |
|---|---|---|---|
| `start` | yes | `lat,lng` in decimal degrees, or a US place name (max 200 chars) | — |
| `finish` | yes | same as `start` | — |
| `start_fuel_gallons` | no | fuel in the tank at departure, 0–50 | `50` (full) |
| `corridor_miles` | no | how far from the route a station may be, 1–25 | `10` |
| `include` | no | `stations`: also return every other station considered as `station` GeoJSON features (used by the map; roughly doubles the body) | — |
| `cv` | no | positive integer cache-version hint; ignored | — |

Unknown parameters (including cache-busters such as `_=` or `v=`) are rejected with `422`.
Equivalent inputs (`"  Chicago ,IL "`, `"chicago, il"`) share one cache entry and one ETag.
A two-letter code after a place name must be a US state: `Toronto, ON` is rejected as
`LOCATION_OUTSIDE_USA` instead of silently becoming Toronto, OH, and a match in another
state than the one typed is `LOCATION_NOT_FOUND`.

**Response** (a real response, shortened; full schema in the OpenAPI document):

```json
{
  "success": true,
  "message": "Route plan computed successfully.",
  "data": {
    "start": {
      "query": "chicago, il",
      "label": "Chicago, IL, USA",
      "lat": 41.87897,
      "lng": -87.66063,
      "resolved_by": "geocoder"
    },
    "finish": {
      "query": "denver, co",
      "label": "Denver, CO, USA",
      "lat": 39.74096,
      "lng": -104.9858,
      "resolved_by": "geocoder"
    },
    "route": {
      "distance_miles": 1000.8,
      "duration_hours": 19.1,
      "bbox": [
        -104.99543,
        39.74054,
        -87.66063,
        41.90565
      ],
      "polyline": "unr~F|e`vOB`GD|K@fA@`B?V\u2026"
    },
    "vehicle": {
      "range_miles": 500.0,
      "mpg": 10.0,
      "tank_gallons": 50.0,
      "start_fuel_gallons": 50.0
    },
    "fuel_stops": [
      {
        "sequence": 1,
        "station": {
          "id": 69840,
          "name": "KUM & GO #0370",
          "address": "I-80, EXIT 439 & SR-370",
          "city": "Gretna",
          "state": "NE",
          "lat": 41.12792,
          "lng": -96.19686,
          "location_precision": "town"
        },
        "mile_marker": 480.4,
        "off_route_miles": 0.1,
        "price_per_gallon": 2.921,
        "gallons": 5.67,
        "cost": 16.57,
        "fuel_on_arrival_gallons": 1.96
      },
      {
        "sequence": 2,
        "station": {
          "id": 68368,
          "name": "AKAL TRAVEL CENTER",
          "address": "I-80 EX 360",
          "city": "Waco",
          "state": "NE",
          "lat": 40.897,
          "lng": -97.46175,
          "location_precision": "town"
        },
        "mile_marker": 556.7,
        "off_route_miles": 5.2,
        "price_per_gallon": 2.799,
        "gallons": 44.41,
        "cost": 124.31,
        "fuel_on_arrival_gallons": 0.0
      }
    ],
    "summary": {
      "total_gallons": 50.08,
      "total_fuel_cost": 140.88,
      "average_price_per_gallon": 2.813,
      "stops": 2,
      "stations_considered": 200
    },
    "map": {
      "geojson": {
        "type": "FeatureCollection",
        "features": [
          "route LineString, start, finish and one Point per fuel stop"
        ]
      },
      "view_url": "/map/?corridor_miles=10.00&finish=denver%2C+co&start=chicago%2C+il&start_fuel_gallons=50.00"
    }
  },
  "meta": {
    "dataset_version": 2,
    "algorithm": "greedy-min-cost-v1",
    "routing_provider": "openrouteservice",
    "units": {
      "distance": "mile",
      "volume": "gallon",
      "currency": "USD"
    }
  },
  "links": {
    "self": "/api/v1/route-plans/?corridor_miles=10.00&finish=denver%2C+co&start=chicago%2C+il&start_fuel_gallons=50.00"
  }
}
```

**Errors** always use one envelope: `{"success": false, "code", "message", "errors"?, "request_id"}`.

| Status | Codes |
|---|---|
| 422 | `VALIDATION_FAILED` (field errors: `REQUIRED`, `INVALID_FORMAT`, `OUT_OF_RANGE`, `UNKNOWN_PARAMETER`), `LOCATION_NOT_FOUND`, `LOCATION_OUTSIDE_USA`, `SAME_START_AND_FINISH`, `ROUTE_NOT_FOUND`, `NO_FUEL_STATION_IN_RANGE` |
| 400 / 404 / 405 / 406 | `BAD_REQUEST`, `NOT_FOUND`, `METHOD_NOT_ALLOWED`, `NOT_ACCEPTABLE` |
| 429 | `RATE_LIMIT_EXCEEDED` (with `Retry-After`) |
| 502 / 503 / 504 | `ROUTING_PROVIDER_ERROR`, `ROUTING_PROVIDER_UNAVAILABLE` / `SERVICE_UNAVAILABLE`, `ROUTING_PROVIDER_TIMEOUT` |
| 500 | `INTERNAL_ERROR` (never with internals) |

**Headers on every response:** `X-Request-ID` (echoed or generated), `X-Trace-ID` (W3C trace
context), `X-Service`, and security headers. Route plans also carry `ETag`, `Last-Modified`,
`Cache-Control: public, max-age=300, must-revalidate`, `Vary`, `X-Resource-Version` (fuel
dataset version), `X-Cache` (`HIT`/`MISS`/`BYPASS`), `Server-Timing` and `RateLimit-*`.

```bash
URL='http://localhost:8000/api/v1/route-plans/?start=41.8781,-87.6298&finish=39.7392,-104.9903'
etag=$(curl -sI "$URL" | awk 'tolower($1)=="etag:" {print $2}' | tr -d '\r')
curl -si -H "If-None-Match: $etag" "$URL" | head -1   # HTTP/1.1 304 Not Modified
```

## How it works

```
GET /api/v1/route-plans/
  view ─ serializer (validate + normalize) ─ RoutePlanQuery
        └─ RoutePlanRepresentationService
             ├─ Redis: representation by key → HIT: bytes + ETag (or 304)
             └─ MISS (single flight) → RoutePlannerService.plan()
                  ├─ resolve start/finish: coordinates, or geocoder (cached 24 h) + US boundary (PostGIS)
                  ├─ route: ONE call to OpenRouteService driving-hgv (cached 24 h)
                  ├─ simplify the line (Douglas–Peucker, 100 m) and measure true miles along it
                  ├─ ONE SQL query: stations within the corridor (GiST index, per segment)
                  └─ optimizer (pure Python): cheapest stops
             → canonical JSON bytes → ETag = SHA-256 of the body → Redis (12 h)
```

- **External calls per uncached request:** 1 when both ends are coordinates; 2–3 when place
  names must be geocoded (1 once they are cached); 0 for a cached request.
- **Optimizer** ([ADR 0005](docs/adr/0005-greedy-fuel-optimizer.md)): at each station, if a
  cheaper station is reachable on a full tank, buy just enough to reach it; otherwise fill
  up and go to the cheapest station in range; buy only what the finish needs. "Next cheaper"
  uses a monotonic stack and "cheapest in range" a sparse table, so it is O(n log n). Every
  test run checks it against an exact dynamic-programming solver on 850 generated trips.
- **Spatial query** ([ADR 0002](docs/adr/0002-spatial-candidate-query.md)): the route is
  split into segments (`ST_DumpSegments`) so each probes the GiST index with a small area;
  each station keeps its nearest segment, and Python turns (segment, fraction) into a true
  mile marker. Measured 46 ms for San Francisco → New York (470 candidate stations).
- **Placing stations** ([ADR 0004](docs/adr/0004-station-placement-town-centroids.md)): the
  CSV has no coordinates and almost no street addresses (`I-44, EXIT 283`), so stations are
  placed at Census town centroids, with a state-checked geocoder fallback for towns the
  Census list does not name. 6,614 of 6,626 US stations are placed.
- **Caching** ([standards 04](docs/standards/04-caching.md)): read-through adapters on the
  same interfaces as the real providers; keys `route-planner:v1:{resource}:{version}:public:{sha256}`;
  ±10% TTL jitter; not-found entries for 60 s; single-flight locks; importing a new dataset
  bumps the version in the key so old results become unreachable; Redis failures degrade to
  `X-Cache: BYPASS` with an identical body.

## Performance

Measured on 2026-12-07 with `scripts/benchmark.py` against the Docker Compose stack
(Apple Silicon laptop in Dhaka, real OpenRouteService over the internet, full dataset):

| Path | Budget (p95) | Measured p50 | Measured p95 |
|---|---|---|---|
| Cold request, one routing call (8 distinct trips) | ≤ 1.5 s ([EX-002](docs/standards/exceptions.md)) | 265 ms | 888 ms (first call, incl. connection setup) |
| Cold request with two place names (18 trips, 2026-12-08) | ≤ 1.5 s | 916 ms | 1,402 ms ([ADR 0008](docs/adr/0008-cold-request-latency.md)) |
| Cached response (`X-Cache: HIT`, 200 requests) | ≤ 50 ms | 2.5 ms | 3.3 ms |
| `304 Not Modified` revalidation (200 requests) | ≤ 20 ms | 2.4 ms | 3.3 ms |
| Spatial candidate query, San Francisco → New York | ≤ 50 ms | — | 46 ms execution ([ADR 0002](docs/adr/0002-spatial-candidate-query.md)) |
| Optimizer, 1,000 candidate stations | ≤ 10 ms | — | < 10 ms (tested) |

- In a cold request almost all the time is the routing call (217–801 ms in this run);
  `Server-Timing` shows the split, e.g. `routing;dur=801, db;dur=46, optimize;dur=0.3`.
- Place names add geocoding: start and finish are looked up concurrently (~230 ms for both)
  over connections kept alive for 50 s. Before that change the same kind of request took
  1.0–1.65 s ([ADR 0008](docs/adr/0008-cold-request-latency.md)).
- San Francisco → New York (2,907 miles, 14 fuel stops, $729.31) takes about 650 ms cold.
- Reproduce: `docker compose up -d`, then
  `RATE_LIMIT_PER_MINUTE=100000 docker compose up -d web` (one host IP behind Docker port
  publishing) and `uv run python scripts/benchmark.py`. Cold trips nudge the coordinates
  by ~100 m per run so they always miss the caches.

## Assumptions and limitations

1. **Fuel at departure:** the vehicle starts with a full tank by default
   (`start_fuel_gallons=50`), and only fuel bought along the way is costed. With an empty
   default, every trip starting in Los Angeles, San Francisco or San Diego would fail: the
   dataset's only California stations are in Imperial County. Set `start_fuel_gallons=0` to
   model an empty start.
2. **Near-start stations:** stations within `corridor_miles` of the start count as available
   before departure.
3. **Prices:** the lowest observed price is used when a station appears more than once
   (678 IDs repeat). The 620 Canadian rows are excluded.
4. **Station positions** are town centres (1–5 mile error); `off_route_miles` is
   approximate and detours to stations are not added to fuel consumption. 12 stations
   (0.18%) could not be placed reliably and are excluded; two towns with the same name in
   one state (e.g. Lewis, NY) cannot be told apart at town level.
5. **No fuel reserve:** the plan buys only what it needs to reach the next cheaper station or
   the finish, so it can reach a stop or the destination with an empty tank. That is the
   cheapest plan under the brief's rules; a real deployment would plan to a reserve.
6. **Rate limiting** counts per client IP. Behind Docker Desktop port publishing or a proxy,
   all clients share one IP — raise `RATE_LIMIT_PER_MINUTE` for load tests. If Redis is
   completely down, the limiter fails closed (`503`) by design (standards 01 §13.4).
7. **Next steps:** exit-level station placement from OpenStreetMap motorway junctions; a
   self-hosted routing engine for lower cold latency; price history partitioned by month
   ([ADR 0003](docs/adr/0003-no-table-partitioning.md)).

## Engineering

- **Standards:** [`docs/standards/`](docs/standards/README.md) — API contract, engineering
  standards, guardrails, caching, git workflow and delivery process; approved exceptions in
  [`exceptions.md`](docs/standards/exceptions.md); review findings and their resolutions in
  [`audit-log.md`](docs/standards/audit-log.md).
- **Design:** [spec](docs/specs/2026-12-07-fuel-route-planner-design.md),
  [plan](docs/plans/2026-12-07-fuel-route-planner-plan.md), [ADRs](docs/adr/README.md).
- **Architecture:** view → serializer → DTO → services → ports → adapters; wiring only in
  [`container.py`](apps/route_plans/container.py); the domain (`apps/route_plans/domain`)
  has no Django imports.
- **Tests (pytest):** unit, integration against real PostGIS and Redis, API, contract
  (responses validated against the OpenAPI document), property-based (Hypothesis) and an
  end-to-end Docker test. Coverage gates: ≥ 80% overall, ≥ 95% branch on the domain.
- **CI (GitHub Actions):** commit messages, Ruff format and lint, strict mypy, OpenAPI
  drift, tests with coverage, `pip-audit`, Docker build + Compose end-to-end smoke test.
- **Delivery:** every change on a branch, test-first, reviewed by a second reader, merged
  by pull request with all checks green; `main` is protected (linear history).

Enable the commit-message hook once per clone: `git config core.hooksPath .githooks`.

## Observability

- **Request records:** one structured JSON log line per request with request ID, trace and
  span IDs, endpoint, status, latency, outcome, error code, cache outcome and step timings.
- **Headers:** `X-Request-ID`, `X-Trace-ID`, `Server-Timing`, `X-Cache`;
  `X-Debug-Trace: true` adds `meta.trace` where `DEBUG_TRACE_ENABLED=true` (never cached).
- **Metrics** (`/metrics`, Prometheus): request counts and latency per view,
  `route_planner_cache_events_total{family,outcome}`, `route_planner_cache_lock_events_total`.
- **Alert thresholds** (owner: API maintainer):

  | Signal | Threshold |
  |---|---|
  | 5xx rate | > 1% of requests over 5 min |
  | `ROUTING_PROVIDER_*` errors | > 5% over 5 min, or breaker open |
  | p95 latency, cached route plans | > 50 ms over 15 min |
  | Representation cache hit ratio | < 50% over 1 h |
  | `/ready` | failing for 1 min |

## Local development

```bash
uv sync                                   # Python 3.13 + locked dependencies
docker compose up -d db redis             # PostgreSQL+PostGIS and Redis only
uv run python manage.py migrate
uv run python manage.py import_fuel_stations
uv run python manage.py runserver         # export ORS_API_KEY first for real routing

uv run pytest --cov                       # tests (real PostGIS and Redis, mocked HTTP)
uv run ruff format --check . && uv run ruff check . && uv run mypy .
uv run python scripts/benchmark.py        # against a running stack
```

Data commands: `build_station_locations` (rebuild `data/station_locations.csv` from the
Census Gazetteer), `build_us_boundary`, `import_us_boundary`, `import_fuel_stations`.

## Dependencies

| Package | Purpose |
|---|---|
| Django 6.1, djangorestframework | web framework, request validation |
| drf-spectacular | OpenAPI 3.1 generation |
| psycopg[binary,pool] | PostgreSQL driver with connection pooling |
| redis[hiredis] | cache, rate limiter, dataset version mirror |
| httpx | routing provider client (timeouts, keep-alive) |
| orjson | fast, deterministic JSON |
| django-prometheus | metrics |
| gunicorn | WSGI server |
| pytest, pytest-django, pytest-cov, hypothesis, respx | tests (dev) |
| ruff, mypy, django-stubs, djangorestframework-stubs, types-jsonschema, types-PyYAML | quality (dev) |
| pip-audit | dependency vulnerability audit (dev) |
