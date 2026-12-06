# 04 — Caching and Cache Invalidation

**Status:** Binding. Addendum to 01 and 02 for the distributed cache tier; where it is more
specific, it governs.

## 1. Technology

1. **Redis is the distributed cache.** An in-process cache may exist only in addition to
   Redis, never instead of it.
2. Redis requires a password in every environment, including local Docker. TLS is required
   except on the local Docker network (exception EX-001).
3. Isolation is by key prefix (`route-planner:`). Numbered Redis databases are not used.
4. Eviction policy: **`volatile-lru`** — only keys with a TTL can be evicted. Cache entries
   always have a TTL; the version-store mirror never does (§9.3), so it is never evicted.
   The policy is declared in `docker-compose.yml` and verified by `/ready`.
5. One shared connection pool with explicit timeouts (01 §15).
6. No secret, token, credential, raw place name, raw coordinate or raw IP address ever
   appears in a key or value name. Such inputs are hashed.

## 2. Classification and read-through

1. Every read endpoint has exactly one classification (01 §1). `cacheable-public` endpoints
   **must** try Redis before doing any work.
2. Read-through is implemented as **caching adapters that implement the same port** as the
   adapter they wrap (e.g. `CachingRoutingProvider` wraps `OpenRouteServiceRoutingProvider`),
   wired in the composition root. Tests may wire the undecorated adapter.
3. The Redis client is used only inside caching adapters, the rate limiter, the version
   store and the invalidation listener — nowhere else.
4. A cold cache changes latency only, never correctness and never the response body.

## 3. Cache-aside sequence

```
build key → GET
  hit  → return
  miss → acquire single-flight lock (§7)
       → delegate to the wrapped adapter
       → SET with TTL and jitter
       → release lock → return
```

## 4. Key standard

### 4.1 Format

```
{service}:{api_version}:{resource}:{resource_version}:{scope}:{payload_hash}
```

| Segment | Value |
|---|---|
| `service` | `route-planner` (equals `X-Service`) |
| `api_version` | `v1` |
| `resource` | kebab-case resource name |
| `resource_version` | current integer version of the data the entry depends on |
| `scope` | `public` (the service is public and single-tenant) |
| `payload_hash` | SHA-256 of the canonical inputs, lowercase hex, first 32 characters |

### 4.2 Canonicalization

Before hashing: inputs normalized exactly as the validation layer does (01 §4.2), joined in
a fixed field order as `name=value` pairs separated by `&`, then UTF-8 encoded. Volatile
values (`X-Request-ID`, `traceparent`, `X-Debug-Trace`, `cv`, timestamps, user agent) are
never part of a key.

### 4.3 Key families

| Family | Key | Value | Depends on |
|---|---|---|---|
| Geocodes | `route-planner:v1:geocodes:{GEOCODER_CACHE_VERSION}:public:{hash(query)}` | resolved point and label, or `__NULL__` | geocoder behaviour |
| Routes | `route-planner:v1:routes:{ROUTING_CACHE_VERSION}:public:{hash(start, finish, profile)}` | encoded polyline, distance, duration, bbox, or `__NULL__` | routing provider and profile |
| Route plans | `route-planner:v1:route-plans:{dataset_version}:public:{hash(all normalized params, ALGORITHM_VERSION, VEHICLE_CONFIG_VERSION, ROUTING_CACHE_VERSION, GEOCODER_CACHE_VERSION)}` | response body bytes, ETag, Last-Modified | fuel dataset, algorithm, vehicle, providers |
| Rate limits | `route-planner:v1:rate-limits:1:ip-{hash(ip)[:16]}:{window_start}` | counter | — |
| Locks | `lock:` + the key being regenerated | owner token | — |
| Version mirror | `route-planner:v1:versions:fuel-dataset` | integer | — (version store, §9.3) |

`GEOCODER_CACHE_VERSION`, `ROUTING_CACHE_VERSION`, `ALGORITHM_VERSION` and
`VEHICLE_CONFIG_VERSION` are integer settings, bumped in code review whenever the behaviour
they represent changes.

## 5. Representation cache

1. The route-plan entry stores the exact serialized body, its ETag and its Last-Modified
   (generation time),
   so a hit is returned without re-serializing and `If-None-Match` is answered without
   recomputing (01 §10.2).
2. It is keyed from the **normalized request parameters**, so a hit skips geocoding,
   routing, the database and the optimizer entirely.
3. Debug-trace responses are never written to it (01 §12).

## 6. TTL

1. Every `SET` has an explicit TTL. **No entry is ever written without one.**
2. Every TTL gets **±10% random jitter**.
3. TTL is a safety net; invalidation is by version (§9), never by waiting for expiry.

| Family | Band | TTL (before jitter) |
|---|---|---|
| Geocodes (found) | Reference | 24 h |
| Routes (found) | Reference | 24 h |
| Route plans | Reference | 12 h |
| Negative entries (`__NULL__`) | Negative | 60 s |
| Rate-limit counters | Window | 60 s |
| Locks | Lock | 12 s (longer than the 10 s regeneration deadline) |
| Version mirror | Version store | none (§9.3) |

## 7. Stampede protection

1. Mandatory for route plans and routes (both involve the routing provider and the
   database).
2. Single-flight lock: `SET lock:<key> <token> NX PX 12000`. The holder regenerates,
   populates and releases the lock only if it still owns it.
3. Waiters poll the target key every 50 ms for up to 2 s, then regenerate themselves.
   A waiter never blocks indefinitely and never errors because a lock is held.

## 8. Degradation

1. If Redis errors or times out, reads and writes bypass the cache: the request is served
   from the source, `X-Cache: BYPASS` is returned, a `WARNING` is logged and the bypass
   metric is incremented. A cache circuit breaker (3 consecutive failures → open for 15 s)
   stops every request from paying the timeout.
2. The **rate limiter fails closed** (01 §13.4).

## 9. Invalidation

1. **Version bump over key deletion.** Results depend on the fuel dataset; importing a new
   dataset makes every old result key unreachable by changing `dataset_version`.
2. The import command calls a service. **The service bumps the version atomically inside
   the same transaction that changes the data** (`UPDATE ... SET version = version + 1 ...
   RETURNING version`), so data and version can never disagree. After the transaction
   commits it emits the `fuel_dataset_imported` signal; a listener writes the new version to
   the Redis mirror. Views and commands never touch the cache directly. (Amendment 2,
   2026-12-07.)
3. **Version store:** the authoritative version is the integer row in PostgreSQL. The
   Redis mirror key has no TTL. Readers use the mirror and fall back to PostgreSQL,
   repopulating the mirror, when it is missing. The mirror is reconciled with PostgreSQL at
   startup and by `/ready`; a failed mirror write makes the import command exit non-zero.
4. Invalidation is idempotent and replay-safe; failures are logged at `ERROR` and counted.
5. **Prohibited:** `KEYS`, `FLUSHDB`, `FLUSHALL`, `CONFIG` from the application, unbounded
   pattern deletes, `SCAN` on a request path. Tests isolate themselves with a unique key
   prefix per test run instead of flushing.

## 10. Negative caching

1. "Not found" geocodes and "no route" results are cached as the `__NULL__` sentinel for
   60 s, distinguishable from a miss.
2. Bumping the relevant cache version supersedes negative entries.

## 11. Observability and review checklist

Metrics per key family: hits, misses, bypasses, errors, lock waits, lock timeouts, operation
latency. The cache outcome is a mandatory field of the request record (01 §6).

- [ ] Endpoint classification declared
- [ ] Caching adapter implements the same port; Redis used only in allowed places
- [ ] Key follows §4 exactly; inputs hashed; no volatile values
- [ ] TTL explicit, in band, with jitter
- [ ] Single-flight lock where regeneration is expensive
- [ ] Invalidation by version bump through the signal listener
- [ ] No prohibited operations
- [ ] Bypass path tested

## 12. Definition of Done

- An integration test proves a second identical request does not reach the database or the
  routing provider.
- A test proves a dataset import makes the previous representation unreachable (new ETag,
  new `X-Resource-Version`).
- A test proves a negative entry is returned as "not found" without calling the provider,
  and is superseded by a version bump.
- A test proves Redis failure degrades to `BYPASS` with an identical body.
- TTLs, jitter and stampede protection reviewed; metrics present.
