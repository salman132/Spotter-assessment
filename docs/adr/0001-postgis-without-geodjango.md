# ADR 0001 — PostGIS through raw SQL, without GeoDjango

**Status:** Accepted · **Date:** 2026-12-07

## Context

The only spatial operation is "which stations lie within N miles of this route, and where
along it". GeoDjango (`django.contrib.gis`) would provide ORM support but requires the GDAL,
GEOS and PROJ native libraries in every image, CI runner and developer machine.

## Decision

Use plain Django models. The `fuel_stations.location` column is a PostgreSQL generated
column (`geography(Point,4326)` built from `latitude`/`longitude`) with a GiST index, both
created in a migration with `RunSQL`. The column is not mapped on the Django model. The
single spatial query lives in `FuelStationRepository` as parameterized SQL.

## Consequences

- Smaller runtime image and faster CI; tests run natively wherever PostgreSQL+PostGIS is
  reachable.
- Spatial SQL is explicit and reviewed in one place.
- Adding more spatial features later may justify GeoDjango; this ADR would then be
  superseded.
