# ADR 0007 — Representation service at the API boundary

**Status:** Accepted · **Date:** 2026-12-07

## Context

The representation cache stores HTTP representations — body bytes, ETag and Last-Modified —
so a revalidation can be answered without recomputing a plan (ADR 0006). The standards
forbid cache operations in views (02 §2.1), require read-through caching through adapters
that implement a port (04 §2.2), and forbid services from knowing about HTTP or the cache
(02 §2.4).

## Decision

Introduce `RoutePlanRepresentationService`, an application service in the API package. It:

- receives the validated `RoutePlanQuery` DTO and the request validators
  (`If-None-Match`, `If-Modified-Since`);
- asks the `RepresentationStore` port for a stored representation;
- on a miss, takes the single-flight lock, calls `RoutePlannerService.plan()`, renders the
  `RoutePlan` with `RoutePlanRenderer` into canonical bytes, computes the ETag and stores it;
- returns either a `Representation` or `NotModified`.

`CachingRepresentationStore` (Redis) implements the port; an in-memory implementation is
used in unit tests. The view only maps HTTP to the DTO and the result to a response.

## Consequences

- The planner service stays free of HTTP and cache concepts and is trivially unit-tested.
- Representation concerns (canonical bytes, ETag, validators) live in one tested class.
