# 02 — Engineering Standards

**Status:** Binding. Governs internal architecture, code quality, data, testing and
delivery. Every rule is mapped to this stack; where a rule has no direct equivalent, an
equivalent is built and recorded in `docs/adr/`.

## 1. Architecture

Clean Architecture. Dependencies point inward only:

```
HTTP → View (controller) → Request serializer (validation) → DTO → Service
     → Port (interface) → Adapter (repository / provider client / caching adapter)
     → PostgreSQL+PostGIS | Redis | Routing provider
```

| Layer | Django mapping (module names confirmed in the design spec) |
|---|---|
| Controller | DRF `APIView` in `api/views.py` |
| Request validation | DRF request serializer in `api/serializers.py` |
| DTO | frozen `@dataclass(slots=True)` types in `domain/dto.py` |
| Service | application service in `services/` |
| Pure domain logic | framework-free modules in `domain/` (e.g. the fuel optimizer) |
| Ports | `typing.Protocol` interfaces in `domain/ports.py` |
| Adapters | repositories, provider clients and caching adapters in `infrastructure/` |
| Composition root | one module (`container.py`) that wires adapters to ports |
| Response serialization | DRF response serializer in `api/serializers.py` |

Layers are responsibilities, not just file names: a view that queries the database is a
violation even if it lives in `views.py`.

## 2. Layer responsibilities

### 2.1 Controller (view)

- **Does:** invoke validation, build the DTO, call the service, map the result through the
  response serializer, set HTTP headers.
- **Forbidden:** business logic, database queries, cache operations, outbound HTTP calls,
  transaction management.

### 2.2 Request validation

- The only place for structural and constraint validation and normalization (01 §4.2).
- Rejects unknown parameters. Its errors are always mapped to the error envelope (01 §8).

### 2.3 DTO

- Immutable, fully typed, no behaviour, no knowledge of HTTP, ORM or cache.
- Raw request data, `dict`s or `QueryDict`s are **never** passed into a service.

### 2.4 Service

- Owns orchestration, business rules and domain decisions.
- Forbidden: bypassing ports, HTTP concerns (status codes, headers, envelope), knowledge of
  the cache implementation, ORM imports.

### 2.5 Pure domain logic

- No Django, DRF, Redis, HTTP or database imports. Deterministic and side-effect free.

### 2.6 Repositories and adapters

- Data access, queries, mapping to DTOs. No business rules.
- Each implements a port defined in `domain/ports.py`.

## 3. Dependency injection

1. Services receive their dependencies through the constructor, typed as ports.
2. A service never instantiates a repository, client or adapter.
3. No global service locator in domain or service code.
4. All wiring lives in the composition root. Tests build services with fakes or the
   undecorated adapters directly.

## 4. SOLID

All five principles apply. In particular: one reason to change per class (S); new
behaviour by adding adapters, not by editing services (O); fakes and real adapters are
interchangeable (L); small, focused ports (I); services depend on ports (D).

## 5. Coding standards

### 5.1 Mandatory

- Python 3.13; PEP 8 via **Ruff format** (CI fails on drift).
- **Ruff lint** with rule sets `E, W, F, I, B, UP, SIM, N, S, DJ, RUF, PT, C4, RET`.
- **mypy `--strict`** with `django-stubs` and `djangorestframework-stubs`. Strictness only
  ever increases.
- Type hints on every parameter, return value and attribute, including `None`.
- Descriptive names, small functions, guard clauses, early returns, explicit error handling.
- Constants are named (`VEHICLE_RANGE_MILES = 500`), never magic numbers or strings.

### 5.2 Forbidden

- Commented-out code, dead code, duplicated logic.
- `# noqa` / `# type: ignore` without an adjacent comment giving the specific reason.
- Bare `except:` or swallowing an exception without logging.
- `print` in application code.

## 6. Data access

1. Queries live in repositories only — never in views, serializers, services, templates or
   management-command bodies (commands call a repository or service).
2. Select only needed columns (`.only()`, `.values()`, explicit column lists in SQL).
   No `SELECT *`.
3. Every filter, join and sort column used on a hot path is indexed. The spatial query uses
   the GiST index; this is proven with `EXPLAIN ANALYZE` output recorded in `docs/adr/`.
4. Raw SQL is allowed in repositories for PostGIS functions, always parameterized.
5. Every scan is bounded. No N+1 queries.

## 7. Database

1. Every schema change is a Django migration. No manual DDL. Migrations are reversible in
   development and additive-first for zero downtime.
2. Integrity is enforced in the database: `UNIQUE`, `NOT NULL`, `CHECK` constraints (e.g.
   price > 0, valid latitude/longitude), foreign keys where relations exist.
3. Business and reference tables carry `created_at` and `updated_at` (UTC).
4. Reference data (fuel stations, town coordinates) is loaded through a documented,
   repeatable management command or fixture — never an ad-hoc script.
5. Bulk loads run in a single transaction, in chunks.
6. Partitioning is not used; the reasoning and the future trigger for it are recorded in
   `docs/adr/`.

## 8. Performance

1. Budgets (p95, measured and published in the README):

   | Path | Budget |
   |---|---|
   | Result cache hit | ≤ 50 ms |
   | `304 Not Modified` | ≤ 20 ms |
   | Spatial candidate query | ≤ 50 ms |
   | Fuel optimizer | ≤ 10 ms for 1,000 candidate stations |
   | Cold request (routing provider called) | ≤ 1.5 s (exception EX-002) |

2. Connection reuse everywhere: pooled PostgreSQL connections, one shared HTTP client with
   keep-alive, one Redis connection pool.
3. No work inside loops that can be done once outside them; no queries in loops.
4. A regression past a budget is a finding unless covered by an exception.

## 9. Security

1. Input is validated and normalized at the validation layer only; output is encoded by the
   serializers and templates.
2. Parameterized queries only.
3. Secrets come from environment variables, are never committed, never logged, never
   placed in URLs, error bodies, traces or cache keys.
4. Outbound destinations are allowlisted (01 §15.3).
5. `DEBUG = False` outside local development. No stack traces in responses.
6. Containers run as a non-root user with a read-only application directory.

## 10. Logging

1. Structured JSON, one object per line.
2. Every entry has `timestamp`, `level`, `service`, `environment`, `request_id`,
   `trace_id`, `logger`, `message`.
3. Never log secrets, tokens, raw request locations or full request coordinates.
4. Levels: `DEBUG` diagnostics, `INFO` lifecycle and request records, `WARNING` degraded
   behaviour (cache bypass, retry), `ERROR` failed requests and unexpected exceptions.
5. No logging inside hot loops.

## 11. Observability

1. Endpoints `/live`, `/ready`, `/health` (01 §1).
2. Metrics on `/metrics`: request count, error rate, latency histogram per endpoint, cache
   hit ratio per key family, routing provider latency and errors, circuit-breaker state,
   database query latency.
3. Alert thresholds and owners are documented in the README before release.

## 12. Exception handling

1. Domain failures are explicit typed exceptions (`LocationNotFound`,
   `NoFuelStationInRange`, ...), each mapped to one error code (01 §8.2).
2. One central handler converts exceptions to the error envelope.
3. Unexpected exceptions are logged in full (with request and trace IDs) and returned as
   `500 INTERNAL_ERROR` with no internals.

## 13. Testing

1. pytest + pytest-django. Tests are written **before** the code they cover
   (red → green → refactor), see 06 §4.
2. **Coverage ≥ 80% line and branch overall; ≥ 95% branch for `domain/`.** Enforced in CI.
3. **Unit tests** — domain logic, DTOs, validation, services with fakes. No database,
   network, cache or filesystem.
4. **Integration tests** — repositories against real PostGIS, caching adapters against real
   Redis, provider clients against mocked HTTP (`respx`), management commands.
5. **API tests** — every status code and error code, envelope and header contract,
   `304`, cache hit/miss behaviour, rate limiting, responses validated against OpenAPI.
6. **End-to-end smoke test** — the Docker Compose stack answers a real route-plan request
   with the routing provider stubbed.
7. Every bug fix starts with a regression test that fails first.
8. Tests never call real external services.

## 14. Dependencies

1. Managed with `uv`; `uv.lock` is committed and CI installs with `--frozen`.
2. Each direct dependency is listed with its purpose in the README.
3. `pip-audit` runs in CI on every pull request; known vulnerabilities fail the build.
4. Adding a major dependency or framework is a design decision and is recorded in the spec.
5. Unused dependencies are removed. The standard library is preferred.

## 15. CI/CD

Every pull request passes, in GitHub Actions:

1. Commit message check (05 §3)
2. Ruff format check and Ruff lint
3. mypy strict
4. Tests with PostGIS and Redis service containers, with the coverage gate
5. OpenAPI drift check
6. `pip-audit`
7. Docker image build

`main` is protected: pull requests only, required checks, linear history, no force pushes.

## 16. Review checklist

- [ ] No logic, queries, cache or HTTP calls in views; DTOs between layers
- [ ] Services depend on ports; wiring only in the composition root
- [ ] Queries only in repositories; indexed; no N+1; no `SELECT *`
- [ ] Strict typing; no unjustified suppressions; no dead or duplicated code
- [ ] Secrets safe; inputs validated; outbound allowlist respected
- [ ] Structured logs with request and trace IDs
- [ ] Tests written first and cover new behaviour; coverage gates met
- [ ] Budgets respected or covered by an exception

## 17. Definition of Done

Architecture rules met, tests written first and passing, coverage gates met, CI green,
budgets verified, observability in place, documentation updated, review checklist complete,
no unresolved finding.

## 18. Not applicable to this service

| Rule area | Reason |
|---|---|
| Authorization checks in controllers | No protected operations (01 §21) |
| Soft deletes | Reference data is replaced by import, never deleted by users |
| Background jobs for heavy work | A `GET` must not trigger background work (01 §4.1); the plan is computed synchronously |
| E2E journeys such as login or checkout | No such flows exist; replaced by the Compose smoke test (§13.6) |
| Queue-depth metrics | The service has no queue |
