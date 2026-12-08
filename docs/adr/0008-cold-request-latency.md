# ADR 0008 — Concurrent geocoding and long-lived provider connections

**Status:** Accepted · **Date:** 2026-12-08

## Context

A cold request with two place names took 1.0–1.65 s (6 samples, 2026-12-08), against a
1.5 s p95 budget (EX-002). `Server-Timing` showed three costs on top of routing:

1. The two geocodes ran one after the other (~220 ms each when the connection was warm).
2. The first provider call of a request usually took ~620 ms instead of ~220 ms: a new TLS
   connection. httpx closes idle connections after 5 s by default; the provider keeps them
   open for at least 55 s (measured: 618 ms after 8 s idle with the default, 232–243 ms
   after 8–55 s idle with a 60 s expiry).
3. Each gunicorn process has its own client, so every process pays that setup once.

## Decision

- **Keep-alive:** the shared HTTP client keeps idle connections for 50 s
  (`KEEPALIVE_EXPIRY_S`), below the provider's limit so a pooled connection is never one
  the server has already closed.
- **Concurrent geocoding:** `LocationResolver.resolve_pair` geocodes start and finish at
  the same time when both are place names. The second lookup runs on a small
  `ThreadPoolExecutor` injected from the composition root, under `copy_context()` so the
  request ID and trace reach its logs. Only the provider call runs off-thread: the
  boundary checks stay on the request thread because Django database connections are
  per-thread. When both lookups fail, the start error is reported, as before.
- `geocode` in `Server-Timing` is the wall time of both lookups, recorded once.

Rejected: geocoding place names locally from the Census Gazetteer. It removes the provider
call entirely but changes resolved points and labels (a different centroid source), so it
is a behaviour change that needs its own design.

## Consequences

- Measured after the change (18 place-name requests, 7 s apart, fresh container):
  p50 916 ms, p95 1,402 ms; steady state 471–1,083 ms. Geocoding is ~230 ms for both places.
- The first request a new gunicorn process serves still pays TLS setup (~400 ms).
  Warming connections at worker start is a possible follow-up.
- One extra thread per in-flight request with two place names (pool of 8 per process).
