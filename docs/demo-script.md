# Demo script (≤ 5 minutes)

Before recording: `docker compose up --build -d`, import
`docs/postman/route-planner.postman_collection.json` into Postman, and open
<http://localhost:8000/map/?start=Chicago%2C%20IL&finish=Denver%2C%20CO> in a browser tab.
Run request 1 once beforehand only if you want to show a warm cache first; otherwise start
cold so the first call shows `X-Cache: MISS`.

## 0:00 – 0:30 · What it does

"This is a Django API that plans a truck route between two US locations and returns the
cheapest places to buy fuel for a vehicle with a 500-mile range at 10 MPG, plus the total
fuel cost. It calls the routing provider once per new trip and serves repeats from Redis."

## 0:30 – 2:00 · Postman

1. **Request 1 — plan by coordinates.** Point at: the envelope (`success`, `message`,
   `data`, `meta`, `links`), `fuel_stops` (mile marker, price, gallons, cost), `summary`
   (total fuel cost), the headers `X-Cache: MISS`, `Server-Timing` (routing ≈ 0.4–0.8 s,
   db ≈ 50 ms, optimize < 1 ms), `ETag`, `X-Resource-Version`.
2. **Request 2 — same request.** `X-Cache: HIT`, a few milliseconds, identical body and
   ETag. "No routing call, no database query."
3. **Request 3 — If-None-Match.** `304 Not Modified`, empty body. "Clients that keep the
   ETag pay one Redis lookup."
4. **Request 4 — place names.** Geocoded once, then cached.
5. **Requests 6–9 — errors.** Same error envelope everywhere: `VALIDATION_FAILED` with
   field errors, `UNKNOWN_PARAMETER`, `LOCATION_OUTSIDE_USA` (Toronto), `LOCATION_NOT_FOUND`.

## 2:00 – 2:30 · Map

Switch to the browser tab and press **▶ Replay** (the drive plays once on page load, so
it has already finished by now).

1. **Left panel, top:** distance, drive time, fuel stops and total fuel cost come straight from
   `route` and `summary` in the response.
2. **The drive:** a marker travels A → B and pauses at each fuel stop, placed by its
   `mile_marker`. The progress bar and "Mile … · $… fuel" count up, the fuel gauge drains at
   10 MPG and refills at each stop, and the itinerary fills in. Each row shows the tank on
   arrival and on leaving, and the fuel the next leg needs (✓ when covered).
   "This is the optimizer's answer: it skips pricier stations and buys only what it needs to
   reach the next cheaper one."
3. **Itinerary:** click *Fuel stop 2* — the map flies to that station and opens its price,
   gallons and cost.

"The page is a thin client: it only calls the public API, renders the GeoJSON in the
response and adds no server logic."

## 2:30 – 4:30 · Code walkthrough

1. `apps/route_plans/api/views.py` — the view only maps HTTP to a DTO and back.
2. `apps/route_plans/api/representation.py` — deterministic bytes, body-hash ETag,
   cache-aside with single flight, `If-None-Match` before work.
3. `apps/route_plans/services/route_planner.py` — resolve → route once → simplify →
   one spatial query → true mile markers → optimizer.
4. `apps/fuel_stations/read_repositories.py` — one SQL statement: `ST_DumpSegments` +
   `ST_DWithin` per segment on a GiST index (46 ms for San Francisco → New York; ADR 0002).
5. `apps/route_plans/domain/optimizer.py` — greedy "next cheaper station" with a monotonic
   stack and a sparse table; proven against an exact dynamic-programming oracle with
   property-based tests (ADR 0005).
6. `apps/route_plans/infrastructure/caching.py` — read-through adapters on the same ports;
   negative caching; Redis failures bypass.

## 4:30 – 5:00 · Engineering

"Standards and decisions are in `docs/standards` and `docs/adr`; every change went through
a pull request with CI: Ruff, strict mypy, ~290 tests at ≥ 80% coverage (97% on the domain),
an OpenAPI drift check, a dependency audit and a Docker end-to-end test. Station positions
come from the Census town list because the CSV has no coordinates — that and the other
assumptions are documented in the README."
