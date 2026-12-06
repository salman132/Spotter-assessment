# ADR 0006 — GET endpoint, body-hash ETag and result cache

**Status:** Accepted · **Date:** 2026-12-07

## Context

The brief asks for fast responses and few calls to the routing provider. The standards
require ETags that uniquely represent the current representation and conditional requests
that avoid work.

## Decision

1. The endpoint is `GET /api/v1/route-plans/` so HTTP caches and conditional requests work.
2. Response bodies are deterministic (no timings, request IDs or cache flags in the body;
   those are headers).
3. The ETag is a hash of the exact body bytes — strong and always correct, even if the
   routing provider changes a route.
4. A Redis **representation cache** (ADR 0007) keyed by the normalized request parameters (plus dataset,
   algorithm, vehicle and provider versions) stores the body bytes together with their
   ETag and Last-Modified (the generation time). Revalidation compares `If-None-Match` with the stored ETag, so a
   `304` costs one Redis lookup and no computation.
5. Importing a new fuel dataset bumps the dataset version in the key, so stale plans become
   unreachable immediately.

## Alternatives

- ETag computed from the inputs only: cheaper on a cold cache, but could claim two
  different bodies are the same if the provider's route changed after a cache expiry.
- `POST` with a JSON body: cannot be revalidated or cached by HTTP intermediaries.
