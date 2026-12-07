# Fuel Route Planner API

A Django API that plans a truck route between two locations in the USA and returns the
route, a map of it, the **cheapest places to buy fuel** for a vehicle with a **500-mile
range at 10 MPG**, and the **total fuel cost**. Fuel prices come from the provided dataset;
routing comes from OpenRouteService.

![Chicago to Denver: route and fuel stops](docs/images/map-chicago-denver.jpg)

SUMMARY_EXAMPLE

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
- Map: <http://localhost:8000/map/?start=Chicago,%20IL&finish=Denver,%20CO>
- OpenAPI 3.1 contract: <http://localhost:8000/api/v1/schema/> (also [`docs/api/openapi.yaml`](docs/api/openapi.yaml))
- Postman: import [`docs/postman/route-planner.postman_collection.json`](docs/postman/route-planner.postman_collection.json)
- Health: `/live`, `/ready`, `/health`; metrics at `/metrics`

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
| `cv` | no | positive integer cache-version hint; ignored | — |

Unknown parameters (including cache-busters such as `_=` or `v=`) are rejected with `422`.
Equivalent inputs (`"  Chicago ,IL "`, `"chicago, il"`) share one cache entry and one ETag.

**Response** (a real response, shortened; full schema in the OpenAPI document):

RESPONSE_EXAMPLE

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

PERFORMANCE_TABLE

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
5. **The vehicle may arrive with fuel left;** it buys only what it needs.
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
