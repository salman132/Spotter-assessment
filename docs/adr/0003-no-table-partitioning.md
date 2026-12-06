# ADR 0003 — No table partitioning

**Status:** Accepted · **Date:** 2026-12-07

## Context

Partitioning was considered for `fuel_stations`.

## Decision

Do not partition.

1. The table holds about 6,600 rows; it and its index fit in memory.
2. Partitioning helps only when queries can prune partitions. The hot query is spatial
   ("near this route"); a route crosses many states, so partitioning by state would scan
   several partitions and pay extra planning cost and one GiST index per partition.
3. PostgreSQL requires every unique constraint on a partitioned table to include the
   partition key, which would weaken the simple `UNIQUE (opis_id)` guarantee.

Performance comes instead from the GiST index, `CLUSTER` on it after import where useful,
fresh statistics (`ANALYZE`), a simplified route geometry, connection pooling and caching.

## Future trigger

If daily price feeds are ingested and history is kept, prices become a time series. They
would move to a `fuel_price_observations` table **range-partitioned by month** on the
observation date: current-price queries touch one partition, and retention becomes a
constant-time `DROP` of old partitions. `fuel_stations` would stay unpartitioned.
