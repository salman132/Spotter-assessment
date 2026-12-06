# PostgreSQL 17 + PostGIS 3 from the official PostgreSQL apt repository.
# Multi-architecture (amd64 and arm64), unlike the postgis/postgis image.
FROM postgres:17-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-17-postgis-3 \
    && rm -rf /var/lib/apt/lists/*
