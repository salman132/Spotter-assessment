# Fuel Route Planner Implementation Plan

> **For agentic workers:** Execute task-by-task with test-driven development
> (red → green → refactor → commit). Steps use checkbox (`- [ ]`) syntax for tracking.
> Execution mode: native (implemented in-session), one whole-branch review before every
> pull request, per `docs/standards/06-delivery-process.md`.

**Goal:** A Django API, `GET /api/v1/route-plans/`, that returns a US driving route, its map,
the cost-optimal fuel stops for a 500-mile/10-MPG vehicle and the total fuel cost — fast,
cached, observable and production-grade.

**Architecture:** Clean layering (view → serializer → DTO → services → ports → adapters).
PostGIS (raw SQL, no GeoDjango) finds candidate stations along the route in one indexed
query; a pure greedy optimizer picks stops; Redis caches geocodes, routes and full HTTP
representations; ETags are hashes of deterministic bodies.

**Tech Stack:** Python 3.13, Django 6.1, DRF 3.18, drf-spectacular, PostgreSQL 17 +
PostGIS 3.5, Redis 7 (hiredis), httpx, orjson, django-prometheus, gunicorn, uv, pytest,
Hypothesis, respx, Ruff, mypy (strict), Docker.

**Spec:** `docs/specs/2026-12-07-fuel-route-planner-design.md` (read with
`docs/standards/00–06` and ADRs `docs/adr/0001–0007`).

## Global Constraints

- Python `3.13`; Django `6.1.x`; dependencies exactly those in spec §9 (no others without a
  spec change).
- Service name `route-planner`; API prefix `/api/v1/`; resource `route-plans`.
- Vehicle: range `500` miles, `10` MPG, tank `50` gallons; `start_fuel_gallons` default `50`,
  range `0–50`; `corridor_miles` default `10`, range `1–25`.
- Error envelope, codes and statuses exactly as 01 §8; success envelope as 01 §7.1.
- Rounding: money 2 dp, distance 1 dp, gallons 2 dp, price 3 dp, coordinates 5 dp.
- Cache keys: `route-planner:v1:{resource}:{version}:public:{sha256[:32]}`; TTLs per 04 §6
  with ±10% jitter; no Redis call outside adapters, rate limiter and version store.
- Outbound timeouts: ORS connect 2 s / read 8 s / deadline 10 s, 1 retry; Redis 0.25 s;
  Postgres connect 3 s, `statement_timeout` 2 s.
- Coverage ≥ 80% line+branch overall, ≥ 95% branch for `apps/route_plans/domain/`.
- No commit or PR text mentions co-authors or tools; Conventional Commits (05 §3).
- Tests never call the real ORS; integration tests use real PostGIS and Redis.

## Review Focus

1. **Coordinates in the wrong order** (`-87.63,41.88`): latitude out of range or outside
   the USA must give `422`, never `500` → Task 14 test
   `test_reversed_coordinates_are_rejected_with_422`.
2. **Messy place names** (`"  Chicago ,IL "`, `"CHICAGO, il"`): must normalize to the same
   query, cache key and ETag as `"chicago, il"` → Task 14 test
   `test_equivalent_place_names_share_one_representation`.
3. **Trips shorter than the start fuel** (same metro area, 30 miles): `200` with no stops
   and cost `0.00` → Task 10 test `test_trip_within_start_fuel_needs_no_stops` and Task 13
   test `test_short_trip_returns_plan_without_stops`.
4. **Long empty stretches** (no station within 500 miles on part of the route): `422
   NO_FUEL_STATION_IN_RANGE` with a useful message, never `500` → Task 10 test
   `test_gap_longer_than_range_raises` and Task 14 API test.
5. **Volatile headers must not fragment the cache** (`X-Request-ID`, `traceparent`, `cv`,
   `X-Debug-Trace`): same body, same ETag, `304` on revalidation → Task 16 test
   `test_volatile_inputs_do_not_change_key_or_etag`.

---

## Branch 1 — `chore/project-setup`

### Task 1: Project skeleton, tooling and CI

**Files:**
- Create: `pyproject.toml`, `uv.lock`, `manage.py`, `config/__init__.py`,
  `config/settings.py`, `config/urls.py`, `config/wsgi.py`, `config/asgi.py`,
  `apps/__init__.py`, `apps/core/{__init__,apps}.py`, `apps/fuel_stations/{__init__,apps}.py`,
  `apps/route_plans/{__init__,apps}.py`, `docker-compose.yml` (services `db`, `redis` only
  for now), `.env.example`, `tests/__init__.py`, `tests/conftest.py`,
  `tests/test_settings_smoke.py`, `.github/workflows/ci.yml`
- Modify: `.gitignore` (add `data/.cache/`)

**Interfaces:**
- Produces: settings keys `SERVICE_NAME="route-planner"`, `ENVIRONMENT`,
  `ORS_API_KEY`, `ORS_BASE_URL="https://api.heigit.org"`,
  `ORS_PROFILE="driving-hgv"`, `REDIS_URL`, `DEBUG_TRACE_ENABLED`,
  `RATE_LIMIT_PER_MINUTE=60`, `ALGORITHM_VERSION=1`, `VEHICLE_CONFIG_VERSION=1`,
  `GEOCODER_CACHE_VERSION=1`, `ROUTING_CACHE_VERSION=1`,
  `CENSUS_ALLOWED_HOSTS=("www2.census.gov",)`. DB from `POSTGRES_HOST/PORT/DB/USER/PASSWORD`
  with `OPTIONS={"pool": True, "connect_timeout": 3, "options": "-c statement_timeout=2000"}`.
- `docker-compose.yml`: `db` = `postgis/postgis:17-3.5` (healthcheck `pg_isready`), `redis`
  = `redis:7.4-alpine` with `--requirepass ${REDIS_PASSWORD} --maxmemory 256mb
  --maxmemory-policy volatile-lru --appendonly yes`.

- [ ] **Step 1: Write the failing smoke test** `tests/test_settings_smoke.py`

```python
from django.conf import settings
from django.core.management import call_command

def test_service_name_and_versions_are_configured():
    assert settings.SERVICE_NAME == "route-planner"
    assert settings.ORS_PROFILE == "driving-hgv"
    assert settings.ALGORITHM_VERSION == 1

def test_django_system_checks_pass():
    call_command("check", fail_level="WARNING")
```

- [ ] **Step 2: Run** `uv run pytest tests/test_settings_smoke.py -v` → FAIL (no project).
- [ ] **Step 3: Implement** the skeleton: `uv init`, add spec §9 dependencies with
  `uv add` (runtime) and `uv add --dev` (development); `pyproject.toml` sections for
  `[tool.ruff]` (line length 100, rule sets from 02 §5.1), `[tool.mypy]` (`strict = true`,
  `plugins = ["mypy_django_plugin.main", "mypy_drf_plugin.main"]`), `[tool.pytest.ini_options]`
  (`DJANGO_SETTINGS_MODULE=config.settings`, markers `integration`), `[tool.coverage]`
  (branch, source `apps`). Settings read everything from environment variables with safe
  development defaults; `DEBUG` only when `ENVIRONMENT == "development"`.
- [ ] **Step 4: Run** `docker compose up -d db redis && uv run pytest -v` → PASS;
  `uv run ruff format --check . && uv run ruff check . && uv run mypy .` → clean.
- [ ] **Step 5: CI** `.github/workflows/ci.yml`, job `quality` (ruff format/check, mypy) and
  job `tests` with services `postgis/postgis:17-3.5` and `redis:7.4-alpine`
  (`--requirepass`), `uv sync --frozen`, `uv run pytest --cov --cov-fail-under=80`, plus
  `uv run coverage report --include='apps/route_plans/domain/*' --fail-under=95` (allowed to
  report "no data" until Task 10 — guard with `|| [ ! -d apps/route_plans/domain ]`), job
  `audit` (`uvx pip-audit` against the lock export).
- [ ] **Step 6: Commit** `chore: scaffold django project with tooling and ci`

---

## Branch 2 — `feature/http-contract`

### Task 2: Error codes, envelopes and the central exception handler

**Files:**
- Create: `apps/core/errors.py`, `apps/core/envelope.py`, `apps/core/exception_handler.py`,
  `apps/core/views.py` (`handler404`, `handler500`), `tests/unit/core/test_envelope.py`,
  `tests/api/test_error_contract.py`
- Modify: `config/settings.py` (`REST_FRAMEWORK`), `config/urls.py`

**Interfaces:**
- Produces:
  - `class ErrorCode(StrEnum)` with every code in 01 §8.2; `HTTP_STATUS: Mapping[ErrorCode, int]`.
  - `@dataclass(frozen=True, slots=True) class FieldError: field: str; code: str; message: str`
  - `class DomainError(Exception)`: attributes `code: ErrorCode`, `message: str`,
    `errors: tuple[FieldError, ...] = ()`.
  - `success_body(message: str, data: Mapping[str, object], meta: Mapping[str, object], links: Mapping[str, str]) -> dict[str, object]`
  - `error_body(code: ErrorCode, message: str, request_id: str, errors: Sequence[FieldError] = ()) -> dict[str, object]` (omits `errors` when empty)
  - `dumps(obj: object) -> bytes` (orjson, `OPT_NON_STR_KEYS` off, no sorting — insertion order is the contract)
  - `api_exception_handler(exc: Exception, context: Mapping[str, object]) -> Response`

- [ ] **Step 1: Failing tests**

```python
def test_error_body_without_field_errors_omits_errors_key():
    body = error_body(ErrorCode.NOT_FOUND, "Resource not found.", "req-1")
    assert body == {"success": False, "code": "NOT_FOUND",
                    "message": "Resource not found.", "request_id": "req-1"}

def test_success_body_key_order_is_fixed():
    assert list(success_body("ok", {}, {}, {})) == ["success", "message", "data", "meta", "links"]

# tests/api/test_error_contract.py (client fixture)
def test_unknown_url_returns_enveloped_404(client):
    r = client.get("/nope/")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert r["Content-Type"] == "application/json"

def test_post_returns_enveloped_405(client):  # uses a throwaway test view registered in tests/urls.py
    r = client.post("/api/v1/_probe/")
    assert r.status_code == 405 and r.json()["code"] == "METHOD_NOT_ALLOWED"

def test_unexpected_exception_returns_500_without_internals(client):
    r = client.get("/api/v1/_boom/")
    assert r.status_code == 500 and r.json()["code"] == "INTERNAL_ERROR"
    assert "Traceback" not in r.content.decode()

def test_accept_excluding_json_returns_406(client):
    r = client.get("/api/v1/_probe/", HTTP_ACCEPT="text/html")
    assert r.status_code == 406 and r.json()["code"] == "NOT_ACCEPTABLE"
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/core tests/api/test_error_contract.py -v` → FAIL.
- [ ] **Step 3: Implement.** DRF `EXCEPTION_HANDLER` maps `ValidationError` →
  `VALIDATION_FAILED` 422 with one `FieldError` per field (codes `REQUIRED`,
  `INVALID_FORMAT`, `OUT_OF_RANGE`, `UNKNOWN_PARAMETER` taken from the serializer error
  code), `MethodNotAllowed` → 405, `NotAcceptable` → 406, `Throttled` → 429, `DomainError`
  → its code/status, anything else → 500 with `logger.exception`. `DEFAULT_RENDERER_CLASSES`
  = JSON only. Probe views live in `tests/urls.py` (test-only URLConf via `settings`
  override in `tests/conftest.py`).
- [ ] **Step 4: Run** → PASS. **Step 5: Commit** `feat(core): add error codes, envelopes and central exception handler`

### Task 3: Correlation, request records and security headers

**Files:**
- Create: `apps/core/tracing.py`, `apps/core/logging.py`, `apps/core/timing.py`,
  `apps/core/middleware.py`, `tests/unit/core/test_tracing.py`,
  `tests/api/test_correlation_headers.py`
- Modify: `config/settings.py` (`MIDDLEWARE`, `LOGGING`), `apps/core/apps.py` (`ready()`)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class TraceContext: trace_id: str; span_id: str; parent_span_id: str | None`
  - `parse_traceparent(value: str | None) -> TraceContext | None`; `new_trace_context() -> TraceContext`; `child_span(ctx: TraceContext) -> TraceContext`; `format_traceparent(ctx: TraceContext) -> str`
  - `current_request_id() -> str`, `current_trace() -> TraceContext` (contextvars, set by middleware)
  - `class Timings`: `add(step: str, ms: float, *, cache: str | None = None, status: str = "ok") -> None`, `as_server_timing() -> str`, `as_trace() -> list[dict[str, object]]`; `current_timings() -> Timings`; `timed(step: str) -> ContextManager[None]`
  - `CorrelationMiddleware`, `RequestRecordMiddleware`, `SecurityHeadersMiddleware`
  - `JsonFormatter` (logging), `ensure_request_record_logger() -> None` (raises `ImproperlyConfigured`)
  - `request.route_planner_cache_outcome: str | None` attribute read by the record middleware

- [ ] **Step 1: Failing tests**

```python
def test_parse_valid_traceparent():
    ctx = parse_traceparent("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01")
    assert ctx.trace_id == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert ctx.parent_span_id == "00f067aa0ba902b7"

def test_invalid_traceparent_is_ignored():
    assert parse_traceparent("garbage") is None
    assert parse_traceparent("00-" + "0" * 32 + "-" + "0" * 16 + "-01") is None  # all-zero ids invalid

def test_every_response_has_correlation_headers(client):          # 200, 404, 405
    for r in (client.get("/live"), client.get("/nope/"), client.post("/live")):
        assert r["X-Service"] == "route-planner"
        assert len(r["X-Trace-ID"]) == 32 and r["X-Request-ID"]

def test_valid_incoming_request_id_is_echoed_unchanged(client):
    assert client.get("/live", HTTP_X_REQUEST_ID="abc-123")["X-Request-ID"] == "abc-123"

def test_invalid_incoming_request_id_is_replaced(client):
    rid = client.get("/live", HTTP_X_REQUEST_ID="bad id!")["X-Request-ID"]
    assert rid != "bad id!" and uuid.UUID(rid)

def test_security_headers_present(client):
    r = client.get("/live")
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert r["Referrer-Policy"] == "no-referrer"

def test_one_request_record_with_mandatory_fields(client, caplog):
    client.get("/live")
    records = [r for r in caplog.records if r.name == "route_planner.request"]
    assert len(records) == 1
    for field in ("timestamp", "service", "environment", "endpoint", "method", "status",
                  "response_time_ms", "request_id", "trace_id", "span_id", "parent_span_id",
                  "upstream", "outcome", "error_code", "cache"):
        assert field in records[0].record
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** (request ID valid pattern
  `^[A-Za-z0-9._-]{1,128}$`; `upstream="client"`; `outcome` from status class; Server-Timing
  header only when timings exist; record logged on logger `route_planner.request` with the
  dict in `extra={"record": ...}`; `AppConfig.ready()` calls
  `ensure_request_record_logger()`). Add a unit test that `ensure_request_record_logger`
  raises when the logger has no handler.
- [ ] **Step 4: Run** → PASS. **Step 5: Commit** `feat(core): add correlation headers, request records and security headers`

### Task 4: Health, readiness and metrics endpoints

**Files:**
- Create: `apps/core/health.py`, `apps/core/redis_client.py`, `tests/integration/test_health.py`
- Modify: `config/urls.py`, `config/settings.py` (`django_prometheus` app + middleware)

**Interfaces:**
- Produces: `get_redis() -> redis.Redis` (one pool: `socket_connect_timeout=0.25`,
  `socket_timeout=0.25`, `health_check_interval=30`); views `live`, `ready`, `health`;
  readiness checks `database`, `redis`, `redis_eviction_policy` (`INFO memory` →
  `maxmemory_policy == "volatile-lru"`). Hook `register_readiness_check(name, fn)` used later
  by the version-mirror reconcile (Task 8).

- [ ] **Step 1: Failing tests** — `test_live_is_200_and_no_store`, `test_ready_is_200_when_db_and_redis_up`
  (`body["data"]["checks"] == {"database": "ok", "redis": "ok", "redis_eviction_policy": "ok"}`),
  `test_ready_is_503_service_unavailable_when_redis_down` (monkeypatch `get_redis` to raise
  `redis.ConnectionError`; code `SERVICE_UNAVAILABLE`), `test_metrics_exposes_prometheus_text`
  (`b"django_http_requests_total" in body`).
- [ ] **Step 2–4:** run → FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(core): add live, ready, health and metrics endpoints`

---

## Branch 3 — `feature/fuel-station-data`

### Task 5: Models and migrations

**Files:**
- Create: `apps/fuel_stations/models.py`, `apps/fuel_stations/migrations/0001_initial.py`,
  `apps/fuel_stations/migrations/0002_spatial_columns.py`, `tests/integration/fuel_stations/test_schema.py`

**Interfaces:**
- Produces: models `FuelStation` (`db_table="fuel_stations"`, fields per spec §5.1 except
  `location`), `FuelDataset` (`db_table="fuel_dataset"`), `UsBoundary`
  (`db_table="us_boundary"`, without `geom`). `0002` runs `CREATE EXTENSION IF NOT EXISTS
  postgis`, adds `fuel_stations.location` (generated geography) + `fuel_stations_location_gist`,
  `us_boundary.geom geometry(MultiPolygon,4326)` + GiST index, and inserts the singleton
  `fuel_dataset` row `(id=1, version=0)`. Reverse SQL drops only what it added.

- [ ] **Step 1: Failing tests** — `test_location_is_generated_from_lat_lng` (insert station,
  `SELECT ST_Y(location::geometry)` equals latitude), `test_gist_index_exists`
  (`pg_indexes` has `fuel_stations_location_gist`), `test_price_must_be_positive`
  (`IntegrityError`), `test_dataset_singleton_starts_at_version_zero`,
  `test_second_dataset_row_is_rejected` (`CHECK (id = 1)`).
- [ ] **Step 2–4:** FAIL → implement → PASS (`uv run python manage.py makemigrations --check` clean).
- [ ] **Step 5: Commit** `feat(stations): add station, dataset and boundary schema with spatial indexes`

### Task 6: CSV parsing and de-duplication

**Files:**
- Create: `apps/fuel_stations/parsing.py`, `tests/unit/fuel_stations/test_parsing.py`

**Interfaces:**
- Produces: `CANADIAN_PROVINCES: frozenset[str]` (`AB BC MB NB NL NS NT NU ON PE QC SK YT`);
  `@dataclass(frozen=True, slots=True) StationRecord(opis_id: int, name: str, address: str,
  city: str, state: str, rack_id: int, retail_price: Decimal, price_observations: int)`;
  `@dataclass(frozen=True) ParseResult(stations: tuple[StationRecord, ...],
  excluded_non_us_rows: int, merged_duplicate_rows: int)`;
  `parse_fuel_prices(rows: Iterable[Mapping[str, str]]) -> ParseResult`.

- [ ] **Step 1: Failing tests**

```python
def test_keeps_lowest_price_and_first_seen_details():
    rows = [row(20, "PILOT TRAVEL CENTER #1243", "3.899"), row(20, "PILOT #1243", "3.799")]
    (s,) = parse_fuel_prices(rows).stations
    assert s.retail_price == Decimal("3.799") and s.name == "PILOT TRAVEL CENTER #1243"
    assert s.price_observations == 2

def test_excludes_canadian_rows():
    assert parse_fuel_prices([row(1, state="ON")]).excluded_non_us_rows == 1

def test_rejects_non_positive_price():
    with pytest.raises(ValueError, match="row 2"): parse_fuel_prices([row(1, price="0")])

def test_real_file_counts():   # reads data/fuel-prices-for-be-assessment.csv
    result = parse_fuel_prices(read_csv(DATA_CSV))
    assert len(result.stations) == 6626 and result.excluded_non_us_rows == 620
```

- [ ] **Step 2–4:** FAIL → implement (strip whitespace in every field; `Decimal` price) → PASS.
- [ ] **Step 5: Commit** `feat(stations): parse and de-duplicate the fuel price csv`

### Task 7: Station placement builder

**Files:**
- Create: `apps/fuel_stations/placement.py`, `apps/fuel_stations/gazetteer.py`,
  `apps/fuel_stations/management/commands/build_station_locations.py`,
  `tests/unit/fuel_stations/test_placement.py`, `tests/integration/fuel_stations/test_build_station_locations.py`,
  `data/station_locations.csv` (generated, committed)

**Interfaces:**
- Consumes: `parse_fuel_prices`, `StationRecord` (Task 6).
- Produces:
  - `normalize_town(name: str) -> str` and `town_keys(name: str) -> tuple[str, ...]`
    (primary normalized form, then space-free form).
  - `load_gazetteer(places: Path, county_subdivisions: Path) -> dict[tuple[str, str], GazetteerPoint]`
    where `GazetteerPoint(latitude: float, longitude: float, source: Literal["gazetteer-place","gazetteer-cousub"])`; places win over county subdivisions.
  - `class TownGeocoder(Protocol): def locate_town(self, town: str, state: str) -> tuple[float, float] | None`
  - `place_stations(stations: Sequence[StationRecord], gazetteer: Mapping[tuple[str,str], GazetteerPoint], fallback: TownGeocoder | None) -> PlacementResult`
    with `PlacementResult(locations: dict[int, StationLocation], unmatched_opis_ids: tuple[int, ...])` and `StationLocation(latitude, longitude, source)`.
  - Command `build_station_locations [--offline]`: downloads Gazetteer 2025 place + cousub
    files to `data/.cache/` (host must be in `CENSUS_ALLOWED_HOSTS`), uses the ORS town
    geocoder (Task 12 adapter, rate-limited to 1/s) unless `--offline` or no
    `ORS_API_KEY`, writes `data/station_locations.csv` sorted by `opis_id` with header
    `opis_id,latitude,longitude,location_source`, prints match statistics.

- [ ] **Step 1: Failing tests**

```python
@pytest.mark.parametrize("raw,expected", [
    ("Indianapolis city (balance)", "INDIANAPOLIS"),
    ("Nashville-Davidson metropolitan government (balance)", "NASHVILLE"),
    ("Saint Albans town", "ST ALBANS"), ("Fort Worth city", "FT WORTH"),
    ("Big Cabin town", "BIG CABIN"), ("Abanda CDP", "ABANDA")])
def test_normalize_gazetteer_names(raw, expected):
    assert normalize_town(raw) == expected

def test_space_free_key_matches_mc_calla():
    assert "MCCALLA" in town_keys("Mc Calla")

def test_places_take_priority_over_county_subdivisions(tmp_path): ...

def test_unmatched_town_uses_fallback_then_reports_unmatched():
    result = place_stations([rec(1, "Nowhere", "TX"), rec(2, "Ghost", "TX")], {},
                            FakeGeocoder({("NOWHERE", "TX"): (31.0, -99.0)}))
    assert result.locations[1].source == "geocoder" and result.unmatched_opis_ids == (2,)
```

- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Generate data** `uv run python manage.py build_station_locations` (or
  `--offline` until the ORS key exists). Expected: ≥ 97% matched offline; unmatched IDs
  printed. Record the statistics in ADR 0004 "Evidence".
- [ ] **Step 6: Commit** `feat(stations): place stations at census town centroids` (code) and
  `build(data): add generated station locations` (CSV + ADR evidence).

### Task 8: Import service, version store and US boundary

**Files:**
- Create: `apps/fuel_stations/import_service.py`, `apps/fuel_stations/repositories.py`
  (write side), `apps/fuel_stations/signals.py`, `apps/fuel_stations/receivers.py`,
  `apps/fuel_stations/version_store.py`, `apps/fuel_stations/boundary.py`,
  `apps/fuel_stations/management/commands/{import_fuel_stations,build_us_boundary,import_us_boundary}.py`,
  `data/us_boundary.geojson`, tests under `tests/integration/fuel_stations/`

**Interfaces:**
- Produces:
  - `fuel_dataset_imported = Signal()` sent with `version: int`.
  - `@dataclass(frozen=True) DatasetVersion(version: int, imported_at: datetime | None)`
  - `class DatasetVersionStore`: `current() -> DatasetVersion` (Redis mirror key
    `route-planner:v1:versions:fuel-dataset`, JSON `{"version": int, "imported_at": iso}`,
    falls back to PostgreSQL and repopulates), `mirror(v: DatasetVersion) -> None` (raises
    `MirrorWriteFailed`), `reconcile() -> DatasetVersion` (registered as readiness check
    `dataset_version_mirror`, also called in `AppConfig.ready()` guarded by try/log).
  - `class StationImportRepository`: `current_checksum() -> str | None`;
    `replace_all(records: Sequence[StationRecord], locations: Mapping[int, StationLocation], checksum: str, excluded_count: int) -> DatasetVersion`
    — one transaction: bulk upsert (`update_conflicts=True`, `unique_fields=["opis_id"]`,
    `batch_size=1000`), delete rows whose `opis_id` is not in the list, update dataset row
    and `version = F("version") + 1`, return the new version; then `ANALYZE fuel_stations`.
  - `FuelDatasetImportService(repo: StationImportRepository).run(csv_path: Path, locations_path: Path) -> ImportResult(changed: bool, version: int, station_count: int, excluded_count: int)`
    — sends the signal via `transaction.on_commit` only when `changed`.
  - Receiver `mirror_dataset_version` calls `DatasetVersionStore.mirror`.
  - `build_us_boundary` converts `cb_2024_us_nation_20m.kml` to `data/us_boundary.geojson`
    (MultiPolygon, coordinates rounded to 5 dp); `import_us_boundary` upserts row `id=1`
    with `ST_Multi(ST_GeomFromGeoJSON(%s))`.
  - `import_fuel_stations` runs both imports (boundary first); exits non-zero on
    `MirrorWriteFailed`.

- [ ] **Step 1: Failing tests** — `test_first_import_creates_stations_and_version_1`,
  `test_reimport_of_same_files_is_a_no_op` (`changed is False`, version still 1, no signal),
  `test_changed_file_bumps_version_and_removes_missing_stations`,
  `test_version_and_data_change_in_one_transaction` (force an exception after upsert inside
  `replace_all` via monkeypatch → version and rows unchanged),
  `test_mirror_is_written_after_commit`, `test_current_falls_back_to_postgres_and_repopulates_mirror`,
  `test_import_command_exits_non_zero_when_mirror_write_fails`,
  `test_boundary_covers_chicago_not_toronto_or_monterrey` (via Task 9 repository).
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(stations): import stations with atomic dataset versioning` and
  `feat(stations): add us boundary data and import`

### Task 9: Spatial read repositories

**Files:**
- Create: `apps/fuel_stations/read_repositories.py`,
  `tests/integration/fuel_stations/test_find_along_route.py`
- Modify: `docs/adr/0002-spatial-candidate-query.md` (Evidence)

**Interfaces:**
- Consumes: `GeoPoint`, `SegmentMatch` (Task 11 defines DTOs in
  `apps/route_plans/domain/dto.py`; this task may land after Task 11 or define them first —
  the DTO module is owned by Task 11 and created there).
- Produces:
  - `PostgisFuelStationRepository.find_along_route(line: Sequence[GeoPoint], corridor_miles: float) -> list[SegmentMatch]`
    (`SegmentMatch(opis_id, name, address, city, state, price: float, latitude, longitude,
    location_precision, segment_index: int, segment_fraction: float, off_route_miles: float)`),
    SQL exactly as spec §6.2, line passed as WKT built from the points.
  - `PostgisBoundaryRepository.covers(point: GeoPoint) -> bool` (`ST_Covers(geom, ST_SetSRID(ST_MakePoint(lng, lat), 4326))`).

- [ ] **Step 1: Failing tests** — fixture stations at known positions along a synthetic
  north–south then east–west line; `test_returns_only_stations_within_corridor`,
  `test_assigns_each_station_to_its_nearest_segment` (expected `segment_index`),
  `test_off_route_distance_in_miles` (station 5 miles east of a meridian line →
  `pytest.approx(5.0, rel=0.02)`), `test_explain_uses_gist_index` (`EXPLAIN` text contains
  `fuel_stations_location_gist`).
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5:** Run `EXPLAIN (ANALYZE, BUFFERS)` with a real coast-to-coast polyline
  fixture (`tests/fixtures/route_sf_to_nyc.polyline`, captured once from ORS or synthesized
  from Gazetteer cities) against the full imported dataset; paste the plan and timing into
  ADR 0002. Budget ≤ 50 ms.
- [ ] **Step 6: Commit** `feat(stations): find stations along a route with one indexed query`

---

## Branch 4 — `feature/fuel-optimizer`

### Task 10: Optimizer and its oracle

**Files:**
- Create: `apps/route_plans/domain/__init__.py`, `apps/route_plans/domain/optimizer.py`,
  `apps/route_plans/domain/errors.py`, `tests/unit/route_plans/oracle.py`,
  `tests/unit/route_plans/test_optimizer.py`, `tests/unit/route_plans/test_optimizer_properties.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True, slots=True) StationPoint(mile: float, price: float)`
  - `@dataclass(frozen=True, slots=True) Purchase(station_index: int, gallons: float, fuel_on_arrival: float)`
  - `optimize_fuel(route_miles: float, stations: Sequence[StationPoint], *, range_miles: float, mpg: float, tank_gallons: float, start_fuel_gallons: float, near_start_miles: float) -> list[Purchase]`
    — `stations` must be sorted by `mile`; returned purchases have `gallons > 0`, in route order.
  - Domain errors (subclasses of `apps.core.errors.DomainError`): `NoFuelStationInRange`,
    `LocationNotFound(field)`, `LocationOutsideUsa(field)`, `SameStartAndFinish`,
    `RouteNotFound`, `RoutingProviderError`, `RoutingProviderUnavailable`,
    `RoutingProviderTimeout`.
  - Oracle: `min_cost_dp(route_miles: int, stations: Sequence[StationPoint], range_miles: int, mpg: int, tank_gallons: int, start_fuel_gallons: int, near_start_miles: int) -> float | None` (0.1-gallon grid).

- [ ] **Step 1: Failing example tests**

```python
V = dict(range_miles=500, mpg=10, tank_gallons=50, near_start_miles=10)

def test_trip_within_start_fuel_needs_no_stops():
    assert optimize_fuel(300, [StationPoint(100, 3.0)], start_fuel_gallons=50, **V) == []

def test_buys_just_enough_to_reach_cheaper_station():
    p = optimize_fuel(900, [StationPoint(0, 4.0), StationPoint(200, 3.0)], start_fuel_gallons=0, **V)
    assert [(x.station_index, x.gallons) for x in p] == [(0, 20.0), (1, 50.0)]

def test_fills_up_when_no_cheaper_station_in_range():
    p = optimize_fuel(900, [StationPoint(0, 3.0), StationPoint(450, 4.0), StationPoint(480, 3.5)],
                      start_fuel_gallons=0, **V)
    assert p[0].gallons == 50.0 and p[1].station_index == 2   # cheapest in (0, 500]

def test_near_start_station_counts_as_mile_zero_when_empty():
    p = optimize_fuel(100, [StationPoint(8, 3.0)], start_fuel_gallons=0, **V)
    assert p == [Purchase(0, 10.0, 0.0)]

def test_gap_longer_than_range_raises():
    with pytest.raises(NoFuelStationInRange):
        optimize_fuel(1200, [StationPoint(0, 3.0), StationPoint(600, 3.0)], start_fuel_gallons=0, **V)

def test_equal_prices_prefer_farther_station():
    p = optimize_fuel(900, [StationPoint(0, 3.0), StationPoint(300, 3.2), StationPoint(450, 3.2)],
                      start_fuel_gallons=0, **V)
    assert p[1].station_index == 2
```

- [ ] **Step 2: Property tests (Hypothesis)** on whole-mile instances
  (`route_miles ∈ [1, 3000]`, stations on integer miles, prices `∈ {2.500…5.000}` step 0.001,
  `start_fuel ∈ [0, 50]` integer): `cost(greedy) == pytest.approx(oracle, abs=0.005)` when
  the oracle finds a plan, `NoFuelStationInRange` iff oracle returns `None`; fuel never
  negative or above 50; more start fuel never increases cost. `max_examples=300`.
- [ ] **Step 3: Run** → FAIL. **Step 4: Implement** the algorithm from spec §6.3 with a
  monotonic stack for "next cheaper" and a sparse table for "cheapest in window".
- [ ] **Step 5: Run** → PASS; `uv run pytest tests/unit/route_plans --benchmark` not used —
  instead `test_optimizer_handles_1000_stations_under_10ms` (median of 20 runs with
  `time.perf_counter`).
- [ ] **Step 6: Commit** `feat(optimizer): add greedy min-cost fuel optimizer verified against dp oracle`

### Task 11: Geometry and DTOs

**Files:**
- Create: `apps/route_plans/domain/dto.py`, `apps/route_plans/domain/geometry.py`,
  `apps/route_plans/domain/ports.py`, `tests/unit/route_plans/test_geometry.py`

**Interfaces:**
- Produces (`dto.py`): `GeoPoint(lat: float, lng: float)`; `Vehicle(range_miles=500.0,
  mpg=10.0, tank_gallons=50.0, start_fuel_gallons: float)`; `RoutePlanQuery(start: str,
  finish: str, start_fuel_gallons: float, corridor_miles: float)`; `ResolvedLocation(query:
  str, label: str, point: GeoPoint, resolved_by: Literal["coordinates","geocoder"])`;
  `GeocodeResult(point: GeoPoint, label: str, country_code: str)`; `Route(polyline: str,
  distance_miles: float, duration_hours: float, bbox: tuple[float, float, float, float])`;
  `SegmentMatch` (Task 9); `StationCandidate(opis_id, name, address, city, state, price,
  latitude, longitude, location_precision, mile_marker: float, off_route_miles: float)`;
  `FuelStop(sequence: int, station: StationCandidate, gallons: float, cost: float,
  fuel_on_arrival_gallons: float)`; `RoutePlan(start: ResolvedLocation, finish:
  ResolvedLocation, route: Route, map_line: tuple[GeoPoint, ...], vehicle: Vehicle, stops:
  tuple[FuelStop, ...], total_gallons: float, total_cost: float, stations_considered: int,
  dataset_version: int)`. All `@dataclass(frozen=True, slots=True)`.
- Produces (`geometry.py`): `decode_polyline(value: str, precision: int = 5) -> list[GeoPoint]`,
  `encode_polyline(points: Sequence[GeoPoint], precision: int = 5) -> str`,
  `simplify(points: Sequence[GeoPoint], tolerance_m: float = 100.0) -> list[GeoPoint]`,
  `haversine_miles(a: GeoPoint, b: GeoPoint) -> float`,
  `cumulative_miles(points: Sequence[GeoPoint], total_miles: float | None = None) -> list[float]`
  (scaled so the last value equals `total_miles` when given),
  `mile_marker(cumulative: Sequence[float], segment_index: int, fraction: float) -> float`
  (`segment_index` is 1-based as returned by `ST_DumpSegments`).
- Produces (`ports.py`): `GeocodingProvider.geocode(query: str) -> GeocodeResult | None`;
  `RoutingProvider.route(start: GeoPoint, finish: GeoPoint) -> Route | None`;
  `FuelStationRepository.find_along_route(line: Sequence[GeoPoint], corridor_miles: float) -> list[SegmentMatch]`;
  `BoundaryRepository.covers(point: GeoPoint) -> bool`;
  `DatasetVersionReader.current() -> DatasetVersion`.

- [ ] **Step 1: Failing tests** — `test_decode_google_reference_polyline`
  (`"_p~iF~ps|U_ulLnnqC_mqNvxq`@"` → `[(38.5,-120.2),(40.7,-120.95),(43.252,-126.453)]`),
  `test_encode_decode_round_trip`, `test_simplify_keeps_endpoints_and_drops_collinear_points`,
  `test_haversine_chicago_to_denver` (≈ 920 miles, `rel=0.01`),
  `test_cumulative_is_scaled_to_route_distance`, `test_mile_marker_interpolates_within_segment`.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(route-plans): add route geometry helpers, dtos and ports`

> Execution note: Task 11 runs **before** Task 9 (Task 9 consumes `GeoPoint`/`SegmentMatch`).
> Branch order is therefore Branch 4 before Branch 3's Task 9; Branch 3 merges Tasks 5–8,
> and Task 9 ships at the start of Branch 6 if Branch 4 is not yet merged.

---

## Branch 5 — `feature/routing-provider`

### Task 12: OpenRouteService adapters with resilience

**Files:**
- Create: `apps/core/http.py` (shared client + allowlist), `apps/core/resilience.py`
  (`CircuitBreaker`, `retry_once`), `apps/route_plans/infrastructure/__init__.py`,
  `apps/route_plans/infrastructure/ors.py`, `tests/unit/core/test_resilience.py`,
  `tests/integration/route_plans/test_ors_adapters.py`

**Interfaces:**
- Produces:
  - `get_http_client() -> httpx.Client` (`Timeout(connect=2.0, read=8.0, write=2.0, pool=1.0)`,
    keep-alive, event hook that rejects any host not in the allowlist with
    `OutboundHostNotAllowed`).
  - `class CircuitBreaker(failure_threshold: int, reset_after_s: float, clock: Callable[[], float] = time.monotonic)`:
    `allow() -> bool`, `record_success() -> None`, `record_failure() -> None`, `state -> Literal["closed","open","half_open"]`.
  - `OrsRoutingProvider(client, api_key, base_url, profile, breaker)` implements
    `RoutingProvider`: `POST {base}/openrouteservice/v2/directions/{profile}` with
    `{"coordinates": [[lng,lat],[lng,lat]], "instructions": false}` and header
    `Authorization: <key>`; returns `Route` (`distance_miles = meters/1609.344`,
    `duration_hours = seconds/3600`), `None` on ORS "route not found" error codes
    (2009, 2010, 2004), raises `RoutingProviderTimeout/Unavailable/Error` otherwise.
  - `OrsGeocodingProvider(...)` implements `GeocodingProvider` and `TownGeocoder`:
    `GET {base}/pelias/v1/search?text=…&boundary.country=US&size=1`; `country_code` taken
    from `properties.country_a` (ISO-3, `"USA"`).
  - Retry: one retry on `ConnectError`, `429`, `502`, `503`, `504`, sleeping 200 ms ±20%,
    never past the 10 s deadline. The breaker opens after 5 consecutive failures for 30 s.

- [ ] **Step 1: Failing tests (respx)** — `test_route_maps_distance_and_duration`,
  `test_route_not_found_returns_none`, `test_retries_once_on_503_then_succeeds`,
  `test_does_not_retry_400`, `test_timeout_raises_routing_provider_timeout`,
  `test_breaker_opens_after_five_failures_and_rejects_without_calling`,
  `test_api_key_sent_in_authorization_header_not_url`,
  `test_disallowed_host_is_rejected`, `test_geocode_returns_point_label_country`,
  `test_geocode_with_no_features_returns_none`.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(routing): add openrouteservice adapters with timeouts, retry and breaker`

---

## Branch 6 — `feature/route-plan-api`

### Task 13: Planner service and location resolver

**Files:**
- Create: `apps/route_plans/services/__init__.py`, `apps/route_plans/services/location_resolver.py`,
  `apps/route_plans/services/route_planner.py`, `tests/unit/route_plans/fakes.py`,
  `tests/unit/route_plans/test_location_resolver.py`, `tests/unit/route_plans/test_route_planner.py`

**Interfaces:**
- Produces:
  - `LocationResolver(geocoder: GeocodingProvider, boundary: BoundaryRepository).resolve(query: str, field: Literal["start","finish"]) -> ResolvedLocation`
    — `lat,lng` regex `^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$`, range-checked,
    rounded to 5 dp; otherwise geocode; raises `LocationNotFound(field)`,
    `LocationOutsideUsa(field)` (not covered, or `country_code != "USA"`).
  - `RoutePlannerService(resolver, routing: RoutingProvider, stations: FuelStationRepository, versions: DatasetVersionReader).plan(query: RoutePlanQuery) -> RoutePlan`
    — order: resolve start, resolve finish, `SameStartAndFinish` if `haversine < 0.1`,
    route (`None` → `RouteNotFound`), decode → simplify → cumulative (scaled to
    `route.distance_miles`), candidates, mile markers, sort by `(mile, price)`, optimize,
    build stops/totals (cost per stop = `round(gallons × price, 2)`; total = sum of rounded
    stop costs), `map_line` = `simplify(points, tolerance_m=100)`. Each step wrapped in
    `timed("geocode"|"routing"|"db"|"optimize")`.

- [ ] **Step 1: Failing tests (fakes only, no I/O)** — `test_coordinates_skip_geocoder`,
  `test_place_name_is_geocoded`, `test_outside_usa_rejected_by_boundary`,
  `test_non_us_country_code_rejected`, `test_unknown_place_raises_location_not_found_for_field`,
  `test_same_start_and_finish_rejected`, `test_route_none_raises_route_not_found`,
  `test_short_trip_returns_plan_without_stops`,
  `test_plan_uses_true_mile_markers_and_optimizer_result` (fake stations at known segments →
  expected stop sequence, gallons, cost), `test_routing_called_exactly_once`.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(route-plans): add location resolver and route planner service`

### Task 14: Endpoint, renderer, representation service and OpenAPI

**Files:**
- Create: `apps/route_plans/api/__init__.py`, `apps/route_plans/api/serializers.py`,
  `apps/route_plans/api/representation.py`, `apps/route_plans/api/views.py`,
  `apps/route_plans/api/urls.py`, `apps/route_plans/api/schema.py` (doc-only serializers),
  `apps/route_plans/container.py`, `docs/api/openapi.yaml`, `tests/unit/route_plans/test_renderer.py`,
  `tests/unit/route_plans/test_representation_service.py`, `tests/api/test_route_plans_api.py`,
  `tests/api/test_openapi_contract.py`
- Modify: `config/urls.py`, `.github/workflows/ci.yml` (OpenAPI drift step)

**Interfaces:**
- Consumes: `RoutePlannerService` (Task 13), DTOs (Task 11), `success_body`/`dumps` (Task 2),
  `Timings` (Task 3).
- Produces:
  - `RoutePlanQuerySerializer` — fields per spec §4.1; rejects unknown params with code
    `UNKNOWN_PARAMETER`; `to_query() -> RoutePlanQuery` (normalization per 01 §4.2).
  - `canonical_params(query: RoutePlanQuery) -> list[tuple[str, str]]` (alphabetical,
    numbers formatted `"%.2f"`, used for `links.self`, `view_url` and cache keys).
  - `@dataclass(frozen=True) Representation(body: bytes, etag: str, last_modified: datetime)`
  - `class RepresentationStore(Protocol)`: `get(key: str) -> Representation | None`;
    `put(key: str, value: Representation) -> None`.
  - `RoutePlanRenderer.render(plan: RoutePlan, query: RoutePlanQuery) -> bytes` (exact
    shape spec §4.2, deterministic).
  - `RoutePlanRepresentationService(planner, store, versions, renderer, clock).get(query: RoutePlanQuery, *, if_none_match: str | None, if_modified_since: datetime | None, debug: bool) -> RepresentationResult`
    with `RepresentationResult(representation: Representation, not_modified: bool, cache: Literal["HIT","MISS","BYPASS"], dataset_version: int)`;
    `request_key(query, dataset_version) -> str` per 04 §4.3 route-plans family.
  - `NullRepresentationStore` (always miss; used until Branch 7) and `InMemoryRepresentationStore` (tests).
  - `RoutePlanView(APIView)` sets `ETag`, `Last-Modified`, `Cache-Control`, `Vary`,
    `X-Resource-Version`, `X-Cache`, `Server-Timing`; returns `304` with empty body when
    `not_modified`.
  - `build_representation_service() -> RoutePlanRepresentationService` (`functools.cache`).

- [ ] **Step 1: Failing tests**

```python
def test_renderer_output_is_byte_identical_for_equal_plans(): ...
def test_renderer_has_no_volatile_fields(): assert b"request_id" not in body and b"_ms" not in body

def test_etag_is_sha256_prefix_of_body(): ...
def test_if_none_match_returns_not_modified_without_planning(): # InMemory store pre-filled, planner fake asserts not called
def test_if_modified_since_after_generation_returns_not_modified(): ...

# API (planner wired with fakes through container override fixture)
def test_valid_request_returns_enveloped_plan_with_headers(client): ...
def test_missing_start_returns_422_required(client): ...
def test_unknown_parameter_returns_422(client): ...          # ?geometry=geojson → UNKNOWN_PARAMETER
def test_timestamp_cache_buster_rejected(client): ...         # ?_=1733 → UNKNOWN_PARAMETER
def test_reversed_coordinates_are_rejected_with_422(client): ...
def test_equivalent_place_names_share_one_representation(client): ...
def test_no_station_in_range_returns_422(client): ...
def test_routing_timeout_returns_504(client): ...
def test_response_validates_against_openapi(client): ...      # jsonschema against docs/api/openapi.yaml components
```

- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: OpenAPI** — `SPECTACULAR_SETTINGS` (`OAS_VERSION="3.1.0"`, title, version
  `1.0.0`), `extend_schema` with documented responses for every status/code and
  `x-cache-classification: cacheable-public`; generate `docs/api/openapi.yaml`; CI step:
  `uv run python manage.py spectacular --validate --file /tmp/openapi.yaml && diff -u docs/api/openapi.yaml /tmp/openapi.yaml`.
- [ ] **Step 6: Commit** `feat(api): add route-plans endpoint with deterministic representations` and
  `docs(api): add openapi 3.1 contract with drift check`

---

## Branch 7 — `feature/caching`

### Task 15: Cache primitives and caching adapters

**Files:**
- Create: `apps/core/cache.py`, `apps/route_plans/infrastructure/caching.py`,
  `tests/unit/core/test_cache_primitives.py`, `tests/integration/route_plans/test_caching_adapters.py`
- Modify: `apps/route_plans/container.py`

**Interfaces:**
- Produces:
  - `cache_key(resource: str, version: int, fields: Sequence[tuple[str, str]]) -> str`
  - `jittered_ttl(seconds: int, rng: random.Random | None = None) -> int` (±10%, ≥ 1)
  - `NULL_SENTINEL = b"__NULL__"`
  - `SingleFlight(redis, *, lock_ttl_ms=12000, wait_s=2.0, poll_s=0.05)` with
    `run(key: str, read: Callable[[], T | None], compute: Callable[[], T]) -> T`
  - `CacheGuard(redis, breaker)` — wraps every Redis call; on error records failure,
    logs `WARNING`, increments `route_planner_cache_bypass_total`, returns a bypass signal.
  - `CachingGeocodingProvider(inner, guard)`, `CachingRoutingProvider(inner, guard, single_flight)`,
    `CachingRepresentationStore(guard)` — keys/TTLs exactly 04 §4.3/§6; values serialized
    with orjson (`Representation` body stored as raw bytes in a hash:
    `body`, `etag`, `last_modified`).
  - Container wires: Caching* around ORS adapters; `CachingRepresentationStore`;
    `DatasetVersionStore` as `DatasetVersionReader`.

- [ ] **Step 1: Failing tests** — `test_key_format_and_hash_length`,
  `test_volatile_inputs_do_not_change_key_or_etag` (API-level: same query with different
  `X-Request-ID`, `traceparent`, `cv`, `X-Debug-Trace` off → same `ETag`; second request
  `X-Cache: HIT`), `test_ttl_has_jitter_within_ten_percent`,
  `test_second_identical_request_does_not_call_provider_or_db` (counting fakes + real Redis),
  `test_dataset_import_makes_previous_representation_unreachable` (bump version → new key →
  `MISS`, new `X-Resource-Version`), `test_negative_geocode_cached_and_superseded_by_version_bump`,
  `test_redis_down_degrades_to_bypass_with_identical_body`,
  `test_single_flight_computes_once_for_concurrent_requests` (two threads, compute called once),
  `test_every_set_has_ttl` (inspect `TTL` of all keys written in the test namespace).
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(cache): add redis read-through adapters with jittered ttls and single flight`

### Task 16: Rate limiting and debug trace

**Files:**
- Create: `apps/core/ratelimit.py`, `tests/api/test_rate_limit.py`, `tests/api/test_debug_trace.py`
- Modify: `config/settings.py`, `apps/route_plans/api/views.py`

**Interfaces:**
- Produces: `RateLimitMiddleware` (fixed window per minute, key
  `route-planner:v1:rate-limits:1:ip-{sha256(ip)[:16]}:{window_start}`, `INCR` + `EXPIRE 60`
  in a pipeline; exempt `/live`, `/ready`, `/health`, `/metrics`; headers `RateLimit-Limit`,
  `RateLimit-Remaining`, `RateLimit-Reset`; `429` + `Retry-After`; Redis error → `503
  SERVICE_UNAVAILABLE`). Debug trace per 01 §12 (`meta.trace` from `Timings.as_trace()`,
  `Cache-Control: no-store`, never stored).

- [ ] **Step 1: Failing tests** — `test_requests_over_limit_get_429_with_headers`
  (`override_settings(RATE_LIMIT_PER_MINUTE=2)`), `test_health_endpoints_are_exempt`,
  `test_rate_limiter_fails_closed_when_redis_down`, `test_debug_trace_adds_meta_trace_when_enabled`,
  `test_debug_trace_ignored_when_disabled`, `test_debug_response_is_not_cached_and_data_identical`.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5: Commit** `feat(api): add fail-closed rate limiting and debug trace`

---

## Branch 8 — `feature/map-page`

### Task 17: Map page

**Files:**
- Create: `apps/route_plans/web.py`, `apps/route_plans/templates/route_plans/map.html`,
  `tests/api/test_map_page.py`
- Modify: `config/urls.py`

**Interfaces:**
- Produces: `GET /map/?start=…&finish=…` renders an HTML shell that fetches
  `/api/v1/route-plans/` with the same query and draws `data.map.geojson` with Leaflet
  `1.9.4` (cdnjs, SRI hashes), OpenStreetMap tiles, a stop list and the total cost; its own
  CSP: `default-src 'none'; script-src https://cdnjs.cloudflare.com 'nonce-…'; style-src https://cdnjs.cloudflare.com 'nonce-…'; img-src https://tile.openstreetmap.org data:; connect-src 'self'`.

- [ ] **Step 1: Failing tests** — `test_map_page_returns_html_with_own_csp`,
  `test_map_page_has_correlation_headers`, `test_map_page_escapes_query_values`
  (`?start=<script>` appears escaped).
- [ ] **Step 2–4:** FAIL → implement → PASS; manual check in a browser recorded in the PR.
- [ ] **Step 5: Commit** `feat(map): add leaflet map page for route plans`

---

## Branch 9 — `chore/docker`

### Task 18: Multi-stage image, full Compose stack and smoke test

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `docker/entrypoint.sh`, `docker/gunicorn.conf.py`,
  `tests/e2e/test_compose_smoke.py`, `tests/e2e/ors_stub/` (tiny WSGI stub serving recorded
  ORS responses)
- Modify: `docker-compose.yml` (add `web`, optional `ors-stub` profile), `.github/workflows/ci.yml`
  (job `docker`: build image, `docker compose --profile stub up -d`, run smoke test)

**Interfaces:**
- Produces: image stages `builder` (`python:3.13-slim` + `uv`, `uv sync --frozen --no-dev`,
  `compileall`) and `runtime` (`python:3.13-slim`, copies `/app/.venv` and source, non-root
  `app` user, `HEALTHCHECK` on `/live`, `gunicorn config.wsgi -c docker/gunicorn.conf.py`
  with `gthread` workers). Entrypoint: wait for DB → `migrate` → `import_fuel_stations` →
  `exec "$@"`. `ORS_BASE_URL` overridable so the stub can stand in for ORS in CI.

- [ ] **Step 1: Failing smoke test** — `test_stack_answers_route_plan_and_304` (requests to
  `http://localhost:8000`: first `200` `X-Cache: MISS`, second `HIT`, third with
  `If-None-Match` → `304`); skipped unless `E2E_BASE_URL` is set.
- [ ] **Step 2–4:** build, run, PASS; record image size in the PR.
- [ ] **Step 5: Commit** `build(docker): add multi-stage image and compose stack` and
  `ci: build image and run compose smoke test`

---

## Branch 10 — `docs/readme-and-postman`

### Task 19: README, Postman collection, benchmarks and demo script

**Files:**
- Create: `docs/postman/route-planner.postman_collection.json`,
  `scripts/benchmark.py` (httpx: N cold/warm/304 requests, prints p50/p95),
  `docs/demo-script.md` (≤ 5-minute walkthrough)
- Modify: `README.md`, `docs/adr/0002` (if not done), `docs/standards/audit-log.md`

**Interfaces:**
- README sections: what it does; quick start (`cp .env.example .env`, add key,
  `docker compose up --build`); API contract summary with curl examples; design summary and
  ADR links; assumptions (spec §11); performance budgets with **measured** p50/p95 from
  `scripts/benchmark.py`; external call counts; observability (headers, request records,
  metrics, alert thresholds and owners); dependencies with purpose; standards and
  exceptions; limitations and next steps (exit-level placement, self-hosted routing).
- Postman: requests for coordinates, place names, `304` revalidation (pre-request script
  stores ETag), validation errors, unknown place, outside USA, debug trace.

- [ ] **Step 1:** Run the benchmark against the Compose stack with the real ORS key (or
  report clearly if no key: cold numbers then come from the stub and are labelled so).
- [ ] **Step 2:** Write README and collection; verify every curl example by running it.
- [ ] **Step 3: Commit** `docs: add readme, postman collection, benchmarks and demo script`

---

## Branch order and merge rule

1 `chore/project-setup` → 2 `feature/http-contract` → 4 `feature/fuel-optimizer`
(Tasks 10–11) → 3 `feature/fuel-station-data` (Tasks 5–9) → 5 `feature/routing-provider`
→ 6 `feature/route-plan-api` → 7 `feature/caching` → 8 `feature/map-page` → 9
`chore/docker` → 10 `docs/readme-and-postman`. Each branch: review (06 §5) → verify (06 §6)
→ PR → green CI → rebase-merge (EX-006). Required CI checks are added to branch protection
as each job first runs.
