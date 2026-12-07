"""Spatial read queries (spec §6.2, ADR 0002). Parameterized SQL only (02 §6.4)."""

from collections.abc import Sequence
from typing import Final

from django.db import connection

from apps.route_plans.domain.dto import GeoPoint, SegmentMatch

METRES_PER_MILE: Final = 1609.344

# One statement: split the simplified route into segments, probe the GiST index per segment,
# keep each station's nearest segment. Only the columns the planner needs are selected.
CANDIDATE_SQL: Final = """
WITH route AS (
    SELECT ST_GeomFromText(%(wkt)s, 4326) AS geom
),
segments AS (
    SELECT (dump).path[1] AS segment_index, (dump).geom AS segment
    FROM route, LATERAL ST_DumpSegments(route.geom) AS dump
)
SELECT DISTINCT ON (s.id)
    s.opis_id, s.name, s.address, s.city, s.state, s.retail_price,
    s.latitude, s.longitude, s.location_precision,
    seg.segment_index,
    ST_LineLocatePoint(seg.segment, s.location::geometry) AS segment_fraction,
    ST_Distance(s.location, seg.segment::geography) AS off_route_metres
FROM segments AS seg
JOIN fuel_stations AS s
    ON ST_DWithin(s.location, seg.segment::geography, %(corridor_metres)s)
ORDER BY s.id, off_route_metres
"""

COVERS_SQL: Final = """
SELECT EXISTS (
    SELECT 1 FROM us_boundary
    WHERE ST_Covers(geom, ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326))
)
"""


def line_wkt(line: Sequence[GeoPoint]) -> str:
    if len(line) < 2:
        raise ValueError("a route line needs at least two points")
    return "LINESTRING(" + ",".join(f"{point.lng} {point.lat}" for point in line) + ")"


class PostgisFuelStationRepository:
    def find_along_route(
        self, line: Sequence[GeoPoint], corridor_miles: float
    ) -> list[SegmentMatch]:
        params: dict[str, str | float] = {
            "wkt": line_wkt(line),
            "corridor_metres": corridor_miles * METRES_PER_MILE,
        }
        with connection.cursor() as cursor:
            cursor.execute(CANDIDATE_SQL, params)
            rows = cursor.fetchall()
        return [
            SegmentMatch(
                opis_id=row[0],
                name=row[1],
                address=row[2],
                city=row[3],
                state=row[4],
                price=float(row[5]),
                latitude=row[6],
                longitude=row[7],
                location_precision=row[8],
                segment_index=row[9],
                segment_fraction=row[10],
                off_route_miles=row[11] / METRES_PER_MILE,
            )
            for row in rows
        ]


class PostgisBoundaryRepository:
    def covers(self, point: GeoPoint) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(COVERS_SQL, {"lat": point.lat, "lng": point.lng})
            row = cursor.fetchone()
        return bool(row and row[0])


# One row per (town, state); a mixed-case spelling wins over an all-caps duplicate.
TOWNS_SQL: Final = """
SELECT DISTINCT ON (upper(city), state) city, state
FROM fuel_stations
ORDER BY upper(city), state, (city = upper(city))
"""


class StationTownRepository:
    def towns(self) -> list[str]:
        """Distinct "City, ST" names of the towns that have fuel stations, sorted."""
        with connection.cursor() as cursor:
            cursor.execute(TOWNS_SQL)
            return [f"{city}, {state}" for city, state in cursor.fetchall()]
