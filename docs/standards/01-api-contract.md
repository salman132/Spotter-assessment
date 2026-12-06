# 01 — API Contract

**Status:** Binding. Governs everything observable at the HTTP boundary.
An endpoint that violates these rules is not merged.

## 1. Scope and endpoint inventory

| Endpoint | Purpose | Cache classification |
|---|---|---|
| `GET /api/v1/route-plans/` | Plan a route with optimal fuel stops | `cacheable-public` |
| `GET /api/v1/schema/` | OpenAPI 3.1 document | `cacheable-public` |
| `GET /live` | Process is running | `no-store` (health state must never be cached) |
| `GET /ready` | Database and Redis are reachable | `no-store` (same reason) |
| `GET /health` | Combined liveness and readiness detail | `no-store` (same reason) |
| `GET /metrics` | Prometheus metrics | `no-store` (same reason) |
| `GET /map/` | HTML page that draws a route plan | `cacheable-public` (static shell) |

Every endpoint has exactly one classification, and it is declared in the OpenAPI document
(`x-cache-classification`). An endpoint without one cannot be merged.

## 2. Principles

1. **Consistency** — one envelope, one error format, one set of headers on every endpoint.
2. **Predictability** — an endpoint never returns a bare payload.
3. **Stateless** — no session state; every request carries everything it needs.
4. **Resource oriented** — URLs are nouns, never actions.
5. **Backward compatible** — no breaking change inside a version (§18).
6. **Implementation-neutral** — a consumer must not be able to tell the framework from the
   API's behaviour (no framework default error pages, headers or messages).

## 3. URLs and versioning

1. Public routes are versioned: `/api/v1/...`. Operational routes (`/live`, `/ready`,
   `/health`, `/metrics`) are unversioned by convention.
2. Path segments are lowercase kebab-case plural nouns (`route-plans`). No verbs
   (`/plan-route`, `/calculate` are rejected).
3. Trailing slash is canonical; the non-slash form redirects with `301`.

## 4. Requests

### 4.1 General

1. `GET` only. A `GET` never writes to business tables and never triggers background work.
   Writing to the cache tier is not a business write.
2. UTF-8 only. JSON is the only response media type for the API.
3. A missing `Accept` header is treated as `application/json`. An `Accept` header that
   excludes JSON returns `406 NOT_ACCEPTABLE`.
4. `Content-Type` is not required on `GET` (there is no body).

### 4.2 Query parameters of `GET /api/v1/route-plans/`

| Parameter | Required | Type and constraints | Default |
|---|---|---|---|
| `start` | yes | string, 1–200 characters after trimming. Either `lat,lng` in decimal degrees or a place name in the USA | — |
| `finish` | yes | same as `start` | — |
| `start_fuel_gallons` | no | number, `0` ≤ x ≤ tank capacity (`50`), at most 2 decimals | `50` (full tank) |
| `corridor_miles` | no | number, `1` ≤ x ≤ `25` | `10` |
| `cv` | no | positive integer (cache-version hint, §10.5) | — |

1. **Strict contract** — an unknown parameter returns `422 VALIDATION_FAILED` with error
   code `UNKNOWN_PARAMETER` for that field.
2. **Normalization** happens in the validation layer only: trim, collapse internal
   whitespace, Unicode NFC, casefold for place names; coordinates parsed to floats and
   rounded to 5 decimal places (~1 m).
3. Vehicle constants (range 500 miles, 10 MPG, tank 50 gallons) are server configuration,
   not parameters. They are part of the algorithm configuration version (§10.2).

## 5. Correlation and tracing headers

1. **`X-Request-ID`** — read from the request if present and valid (1–128 characters of
   `[A-Za-z0-9._-]`); otherwise generate a UUIDv4. Never regenerate a valid incoming ID.
   It appears on every log line and every response.
2. **W3C `traceparent` / `tracestate`** — parsed when present; otherwise a new trace is
   started. The trace context is propagated on every outbound call to the routing provider.
3. **Every response** — including errors, `304`, `404`/`405` raised by the framework, and
   health endpoints — carries:
   - `X-Request-ID`
   - `X-Trace-ID` — the 32-hex trace ID of the current trace
   - `X-Service: route-planner` — a stable logical name. Never a host name, instance ID,
     address or version.

## 6. Request records (hop records)

1. Exactly one structured JSON record is emitted per request, in every environment. It is
   always on, has no switch to disable it, and is never sampled.
2. Mandatory fields: `timestamp` (ISO 8601 UTC), `service`, `environment`, `endpoint`,
   `method`, `status`, `response_time_ms`, `request_id`, `trace_id`, `span_id`,
   `parent_span_id`, `upstream`, `outcome` (`success` | `client_error` | `server_error`),
   `error_code` (or `null`), and `cache` (`HIT` | `MISS` | `BYPASS` | `null`) for cacheable
   endpoints.
3. Recommended fields: per-dependency timings (`geocode_ms`, `routing_ms`, `db_ms`,
   `optimize_ms`) and external call counts.
4. The application fails at startup if the request-record logger is not configured.
5. Records never contain secrets, raw place names, full coordinates of a request, SQL, or
   stack traces. Request locations are logged as their cache hash only.

## 7. Response envelope

### 7.1 Success

Every success body has exactly this shape:

```json
{
  "success": true,
  "message": "Route plan computed successfully.",
  "data": {
    "start": {},
    "finish": {},
    "route": {},
    "vehicle": {},
    "fuel_stops": [],
    "summary": {},
    "map": {}
  },
  "meta": {
    "dataset_version": 3,
    "algorithm": "greedy-min-cost-v1",
    "routing_provider": "openrouteservice",
    "units": {"distance": "mile", "volume": "gallon", "currency": "USD"}
  },
  "links": {
    "self": "/api/v1/route-plans/?finish=denver%2C+co&start=chicago%2C+il"
  }
}
```

The exact schema of `data` is defined in the design spec and the OpenAPI document.

### 7.2 Message rules

1. `message` is mandatory on every body, success and error. Never `null`, empty or omitted.
2. It is safe to show to an end user: no SQL, stack traces, file paths, internal IDs or
   framework names.
3. Clients branch on `code`, never on `message` text.

### 7.3 Deterministic bodies

1. The body is a pure function of the normalized inputs, the dataset version and the
   configuration versions. It contains **no volatile values**: no timings, no request ID,
   no cache outcome, no generation timestamp. Those travel in headers (§5, §11).
2. Serialization is deterministic: fixed key order, money rounded to 2 decimals,
   distances to 1 decimal, gallons to 2 decimals, prices to 3 decimals, coordinates to
   5 decimals.
3. Domain objects and database models are never serialized directly. An explicit response
   serializer maps them to the contract.

## 8. Errors

### 8.1 Error envelope

```json
{
  "success": false,
  "code": "VALIDATION_FAILED",
  "message": "One or more validation errors occurred.",
  "errors": [
    {"field": "start", "code": "REQUIRED", "message": "This parameter is required."},
    {"field": "corridor_miles", "code": "OUT_OF_RANGE", "message": "Must be between 1 and 25."}
  ],
  "request_id": "6ef61d68-f86b-46b5-a4dd-b90b42dcb8a7"
}
```

1. `success`, `code`, `message` and `request_id` are always present.
2. `errors` is present only for field-level problems. Every entry has non-empty `field`,
   `code` and `message`. Errors that are not about a field omit `errors`.
3. Forbidden: `{"error": "..."}`, `{"message": "Invalid"}`, framework default validation
   output, HTML error pages.
4. A single central handler maps every exception (framework, domain, unexpected) to this
   envelope. Django `handler404`/`handler500` are routed through it too.

### 8.2 Error code registry

Codes are strings, unique, stable across versions, never reassigned, and documented in the
OpenAPI document. The HTTP status and the code are chosen independently.

| Code | HTTP | When |
|---|---|---|
| `BAD_REQUEST` | 400 | The request is malformed at the HTTP level (e.g. a disallowed `Host` header) |
| `VALIDATION_FAILED` | 422 | Missing, malformed, out-of-range or unknown parameters |
| `LOCATION_NOT_FOUND` | 422 | A place name could not be resolved (`errors[].field` = `start` or `finish`) |
| `LOCATION_OUTSIDE_USA` | 422 | A resolved location is outside the USA |
| `SAME_START_AND_FINISH` | 422 | Start and finish resolve to the same point |
| `ROUTE_NOT_FOUND` | 422 | The routing provider found no drivable route |
| `NO_FUEL_STATION_IN_RANGE` | 422 | A stretch of the route longer than the vehicle range has no station |
| `NOT_FOUND` | 404 | Unknown URL |
| `METHOD_NOT_ALLOWED` | 405 | Method other than `GET`/`HEAD` |
| `NOT_ACCEPTABLE` | 406 | `Accept` excludes JSON |
| `RATE_LIMIT_EXCEEDED` | 429 | Client exceeded the rate limit |
| `ROUTING_PROVIDER_ERROR` | 502 | The routing provider returned an invalid or failed response after retries |
| `ROUTING_PROVIDER_UNAVAILABLE` | 503 | Circuit breaker open, or provider unreachable |
| `SERVICE_UNAVAILABLE` | 503 | A required internal dependency is unavailable (e.g. the rate limiter cannot reach Redis) |
| `ROUTING_PROVIDER_TIMEOUT` | 504 | The routing provider exceeded its deadline |
| `INTERNAL_ERROR` | 500 | Anything unexpected |

Field-level codes inside `errors[]`: `REQUIRED`, `INVALID_FORMAT`, `OUT_OF_RANGE`,
`UNKNOWN_PARAMETER`, `NOT_FOUND`, `OUTSIDE_USA`.

### 8.3 Validation

Validation failures always return `422` with top-level `VALIDATION_FAILED`, except where a
more specific registered code applies (e.g. `LOCATION_NOT_FOUND`).

## 9. Status codes

Allowed: `200`, `301`, `304`, `400`, `404`, `405`, `406`, `422`, `429`, `500`, `502`, `503`, `504`.
Never return `200` for a failure, or `500` for a client mistake.

## 10. HTTP caching

### 10.1 Cache-Control and Vary

- Route plans and the schema: `Cache-Control: public, max-age=300, must-revalidate`
- Debug-trace responses (§12) and operational endpoints: `Cache-Control: no-store`
- `Vary: Accept, Accept-Encoding` on every cacheable response.

### 10.2 ETag

1. Every cacheable `200` carries a **strong** `ETag`: the first 32 hex characters of the
   SHA-256 of the exact response body bytes, quoted (e.g. `ETag: "93a2dfe81b27..."`).
2. Because bodies are deterministic (§7.3), the same representation always has the same
   ETag, and a changed representation always has a different one.
3. The representation cache (04 §5) stores the ETag next to the body, so a revalidation can be
   answered **without recomputing the plan**.

### 10.3 Last-Modified and X-Resource-Version

- `Last-Modified` — the time this representation was generated (HTTP-date), stored with it
  in the representation cache. (Amendment 3, 2026-12-07: the dataset import time could
  produce a wrong `304` after a route or configuration change.)
- `X-Resource-Version` — the current fuel dataset version, a positive integer that only
  changes when the dataset changes.

### 10.4 Conditional requests

1. `If-None-Match` matching the current ETag → `304 Not Modified`, empty body.
2. `If-Modified-Since` is honoured only when `If-None-Match` is absent.
3. A `304` carries `ETag`, `Cache-Control`, `Last-Modified`, `X-Resource-Version`, `Vary`
   and all correlation headers (§5).
4. When the cached representation is still valid, the database and the routing provider
   are not called.

### 10.5 `cv`

The optional `cv` query parameter accepts a positive integer only. It never enters a cache
key or the ETag. Timestamp cache-busting (`?v=1733...`, `?_=...`) is rejected as
`UNKNOWN_PARAMETER`.

## 11. Diagnostic headers

1. `X-Cache: HIT | MISS | BYPASS` — outcome of the result cache.
2. `Server-Timing` — generic metric names only: `cache`, `geocode`, `routing`, `db`,
   `optimize`, `total` (e.g. `Server-Timing: routing;dur=412, db;dur=14, total;dur=438`).
   Never host names, queries or internal identifiers.
3. Diagnostic headers never feed the ETag or a cache key, and never replace the
   correlation headers.

## 12. Debug trace

1. `X-Debug-Trace: true` adds `meta.trace`, an ordered list of steps:
   `{"step": "routing", "response_time_ms": 412, "cache": "MISS", "status": "ok"}`.
2. Honoured only when the `DEBUG_TRACE_ENABLED` setting is on (development and staging).
   Otherwise the header is ignored silently — never a `403`.
3. A debug response is `Cache-Control: no-store`, is never written to any cache, and its
   `data` is identical to the non-debug response.
4. Trace output never contains queries, secrets, stack traces or infrastructure details.

## 13. Rate limiting

1. Per client IP, `RATE_LIMIT_PER_MINUTE` requests per minute (default `60`), counted in
   Redis. Operational endpoints are exempt.
2. Every rate-limited response carries `RateLimit-Limit`, `RateLimit-Remaining` and
   `RateLimit-Reset` (Unix seconds).
3. Rejection: `429` with `Retry-After` (seconds) and the error envelope with code
   `RATE_LIMIT_EXCEEDED` (no `errors` array).
4. **Fails closed** — if Redis cannot be reached, the request is rejected with
   `503 SERVICE_UNAVAILABLE`.

## 14. Security headers and CORS

Every API response carries:

```
X-Content-Type-Options: nosniff
Content-Security-Policy: default-src 'none'; frame-ancestors 'none'
Referrer-Policy: no-referrer
Permissions-Policy: camera=(), microphone=(), geolocation=()
```

- `Strict-Transport-Security: max-age=31536000; includeSubDomains` when served over TLS.
- `/map/` uses its own CSP allowing only the pinned map library origin and the map tile
  origin; it is documented next to the view.
- CORS is disabled (no browser consumer on another origin). If ever enabled: allowlist only,
  never a wildcard.
- Request size and URL length are bounded (`DATA_UPLOAD_MAX_MEMORY_SIZE`, 2 KB query string).

## 15. Outbound calls: timeouts and resilience

Every outbound call sets all of the following explicitly. Library defaults are never relied
on.

| Dependency | Connect | Read | Total deadline | Retries | Circuit breaker |
|---|---|---|---|---|---|
| Routing provider (directions, geocoding) | 2 s | 8 s | 10 s per request | 1, only on connection errors, `429`, `502`, `503`, `504`; backoff 200 ms ±20% jitter | open after 5 consecutive failures, for 30 s; one trial call when half-open |
| Redis | 0.25 s | 0.25 s | — | none | cache reads bypass while open (04 §8) |
| PostgreSQL | 3 s | `statement_timeout` 2 s | — | none | — |

1. Never retry validation errors, `4xx` other than `429`, or deterministic failures.
2. The remaining request deadline is passed down so retries never exceed it.
3. **Outbound allowlist (SSRF protection):** the application may call only the configured
   routing provider base URL. Offline data commands may additionally call the configured
   Census data URLs. Any other destination is rejected.
4. API keys are sent in the `Authorization` header, never in a URL, and never logged.

## 16. OpenAPI and contract-first

1. The contract is written first (OpenAPI 3.1), reviewed in the design stage, and committed
   as `docs/api/openapi.yaml` before the endpoint is implemented.
2. It documents for each operation: summary, description, `operationId`, tags, parameters
   with constraints, response schemas, every status code, every error code, rate limits,
   cache classification and behaviour, and examples. Reusable objects live in
   `components.schemas`.
3. The schema is generated from code (drf-spectacular, `OAS_VERSION` 3.1.0). CI regenerates
   it and **fails on any drift** from the committed file.
4. API tests validate every response body against the committed schema.

## 17. Dates and units

- Timestamps: ISO 8601 UTC with `Z` (`2026-12-07T08:20:12Z`), field names end in `_at`.
- Units are fixed and declared in `meta.units`: miles, US gallons, USD.

## 18. Breaking changes

Inside `v1`, never rename, remove or retype a field, change the envelope structure, or
tighten validation of an existing parameter. Adding optional fields or parameters,
performance, caching and security improvements are allowed.

## 19. Review checklist

- [ ] Versioned, plural, kebab-case route; correct method
- [ ] Standard envelope; `message` and `code` rules met; deterministic body
- [ ] Every error code registered here and in OpenAPI
- [ ] `422` with field-level `errors[]` for validation; no framework output
- [ ] `X-Request-ID`, `X-Trace-ID`, `X-Service` on every response, including errors and `304`
- [ ] One request record per request with all mandatory fields
- [ ] Cache classification declared; `Cache-Control`, `ETag`, `Last-Modified`,
      `X-Resource-Version`, `Vary` correct; `304` tested
- [ ] Rate-limit headers; fails closed
- [ ] Security headers; no CORS wildcard
- [ ] Explicit timeouts, retries and circuit breaker on every outbound call; allowlist
- [ ] OpenAPI updated; drift check green; responses validated against it

## 20. Definition of Done

The OpenAPI contract is approved and committed; functional, negative and contract tests
pass; `304` and cache behaviour are tested; error codes are documented and unique;
correlation headers and request records are verified end to end; rate limits and timeouts
are configured; documentation is updated; no unresolved finding remains.

## 21. Not applicable to this service

| Rule area | Reason |
|---|---|
| Authentication and authorization (tokens, RBAC, tenant isolation, permission scopes) | The API is public, read-only and single-tenant; there is no user or protected resource |
| `POST`/`PUT`/`PATCH`/`DELETE`, `201`/`204`, delete responses | The service exposes no write operations |
| UUID resource identifiers | No addressable entities are exposed; the resource is computed from query parameters |
| Pagination, `links.next`/`previous`, filtering and sorting allowlists | Each response is a single bounded document; `fuel_stops` is bounded by route length |
| `Idempotency-Key` | No write or command endpoints; `GET` is idempotent by definition |
| Asynchronous `202` jobs | The contract is a synchronous plan; a `GET` must not trigger background work |
| Webhooks | The service emits no events to third parties |
| File uploads | The service accepts no files |
| Deprecation headers | This is `v1` and nothing is deprecated |
| API gateway duties | There is no gateway; the service applies size limits, timeouts, security headers and rate limiting itself |
| Envelope on `/metrics` | Prometheus requires its own text exposition format; the endpoint is operational, not part of the public API |
| Envelope on `/map/` | It is an HTML page for humans, not an API resource; it consumes the API |
