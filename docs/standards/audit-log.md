# Standards Audit Log

Every blocking finding (00 §5) is recorded here with its resolution.

| Date | Stage | Branch | Rule | Finding | Resolution |
|---|---|---|---|---|---|
| 2026-12-07 | 1. Design | spec/fuel-route-design | 01 §4.2 | Spec drops the `geometry` parameter without an exception | Owner approved amendment 1: parameter removed from 01 §4.2 |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 04 §9.2 | Version bump in a post-commit listener can leave data and version out of step after a crash | Owner approved amendment 2: version bumped inside the import transaction; listener only mirrors to Redis |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 01 §10.3–§10.4 | `Last-Modified` = dataset import time allows a wrong `304` via `If-Modified-Since` | Owner approved amendment 3: `Last-Modified` = representation generation time |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 01 §15.3 | Placement builder used Nominatim, which is not on the outbound allowlist | Spec changed to use the routing provider's geocoder (already allowlisted) |
| 2026-12-07 | 1. Design | spec/fuel-route-design | 02 §2.1, 04 §2.2 | Result-cache lookup and ETag check placed in the view | Moved to `RoutePlanRepresentationService` behind the `RepresentationStore` port (ADR 0007) |
| 2026-12-07 | 5. Review | feature/http-contract | 01 §8.1, §9 | A disallowed `Host` header produced Django's HTML 400 page; no registered code existed for HTTP-level malformed requests | Added `BAD_REQUEST` (400) to the registry and allowed statuses; the outermost middleware converts any non-JSON 4xx/5xx into the envelope |
| 2026-12-07 | 5. Review | feature/http-contract | 01 §8.2 | Operational endpoints accepted `POST`/`OPTIONS`; DRF `OPTIONS` returned framework metadata | `allow_methods("GET", "HEAD")` on operational views; DRF metadata disabled so `OPTIONS` is an enveloped 405 |
| 2026-12-07 | 5. Review | feature/http-contract | 01 §9 | `Http404` inside DRF views and unmapped `APIException`s returned 500 | Mapped to `NOT_FOUND` / status-derived client codes |
| 2026-12-07 | 5. Review | feature/http-contract | 01 §3.3 | Catch-all route prevented the trailing-slash 301 | `not_found` redirects when the slash form resolves, keeping the query string |
| 2026-12-07 | 5. Review | feature/http-contract | 01 §6 | Cache outcome set in DRF views never reached the request record; per-request context was never reset | Cache outcome and timings are context variables bound and reset per request |
| 2026-12-07 | 5. Review | feature/fuel-station-data | 03 §12, ADR 0004 | Geocoder fallback accepted same-named towns in other states (4 stations 390–1,750 miles off) | Fallback requires the result's state to match; data regenerated |
| 2026-12-07 | 5. Review | feature/fuel-station-data | ADR 0004 | Same-name Census keys resolved by file order (~15 stations 50–250 miles off) | Keys ranked by name form and place class; ambiguous keys go to the state-checked geocoder |
| 2026-12-07 | 5. Review | feature/fuel-station-data | 04 §9.3 | Redis version mirror could stay stale (no repair on re-import, no lock, non-monotonic writes) | Dataset row locked during import; unchanged imports re-announce; mirror writes are monotonic; reconcile forces from PostgreSQL |
| 2026-12-07 | 5. Review | feature/fuel-station-data | 02 §7.2 | An empty locations file would delete every station | Imports with no stations or a >5% drop are rejected without changes |
| 2026-12-07 | 5. Review | feature/fuel-station-data | 02 §11 | Missing boundary or stations made every request fail misleadingly | `/ready` checks reference data; `us_boundary.geom` is NOT NULL |
| 2026-12-07 | 5. Review | feature/caching | 01 §14 | Rate-limiter 429/503 responses skipped the security headers | Security-headers middleware moved outside the rate limiter |
| 2026-12-07 | 5. Review | feature/caching | 04 §7.3 | Single-flight waiters waited the full 2 s after the lock holder failed | Waiters stop when the lock disappears and compute immediately |
| 2026-12-07 | 5. Review | feature/caching | 04 §8, §11 | Corrupt or wrong-type entries caused 500s and tripped the cache breaker; polling inflated miss metrics | Entry errors are misses counted as `error`; only connection/timeouts trip the breaker; polling uses an uncounted `peek` |
| 2026-12-07 | 5. Review | feature/caching | 04 §4.3 | Response-format changes could be served from the persistent cache after a deploy | `REPRESENTATION_VERSION` added to the route-plans key |
| 2026-12-07 | 7. Pull request | chore/docker | 05 §2.1, 03 §12 | A README draft with placeholder markers was swept into `fix(docker): …` by `git add -A` and reached `main` | Fixed forward in `docs/readme-and-postman` with measured numbers; published history not rewritten (03 §4). Staging now names paths explicitly |
| 2026-12-08 | 5. Review | feature/faster-cold-requests | 01 §8.2, spec §4.3 | Concurrent geocoding reported an unknown finish before a start outside the USA (precedence changed from sequential resolution) | Regression test first; the finish outcome is held until the start lookup and boundary check pass, without a second provider call |
| 2026-12-08 | 5. Review | feature/faster-cold-requests | 03 §12 | Code comment stated a 60 s provider keep-alive; only ≥ 55 s was measured | Comment states the measured value |
