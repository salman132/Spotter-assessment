"""PostGIS columns, GiST indexes and the dataset singleton row (ADR 0001)."""

from django.db import migrations

FORWARD = """
CREATE EXTENSION IF NOT EXISTS postgis;

ALTER TABLE fuel_stations
    ADD COLUMN location geography(Point, 4326)
    GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography) STORED;
CREATE INDEX fuel_stations_location_gist ON fuel_stations USING GIST (location);

ALTER TABLE us_boundary ADD COLUMN geom geometry(MultiPolygon, 4326);
CREATE INDEX us_boundary_geom_gist ON us_boundary USING GIST (geom);

INSERT INTO fuel_dataset (id, version, source_sha256, station_count, excluded_count, created_at, updated_at)
VALUES (1, 0, '', 0, 0, now(), now())
ON CONFLICT (id) DO NOTHING;
"""

REVERSE = """
DELETE FROM fuel_dataset WHERE id = 1;
DROP INDEX IF EXISTS us_boundary_geom_gist;
ALTER TABLE us_boundary DROP COLUMN IF EXISTS geom;
DROP INDEX IF EXISTS fuel_stations_location_gist;
ALTER TABLE fuel_stations DROP COLUMN IF EXISTS location;
"""


class Migration(migrations.Migration):
    dependencies = [("fuel_stations", "0001_initial")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
