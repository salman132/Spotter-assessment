"""Route geometry: polyline codec, simplification and true distances along a route.

Pure functions (spec §6.2). Mile markers come from cumulative great-circle distances,
never from fractions of a line measured in degrees.
"""

import itertools
import math
from collections.abc import Sequence

from apps.route_plans.domain.dto import GeoPoint

EARTH_RADIUS_MILES = 3958.7613
EARTH_RADIUS_METRES = 6_371_008.8
_DEFAULT_PRECISION = 5


def decode_polyline(value: str, precision: int = _DEFAULT_PRECISION) -> list[GeoPoint]:
    factor = 10**precision
    points: list[GeoPoint] = []
    index = lat = lng = 0
    while index < len(value):
        deltas: list[int] = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(value[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lng += deltas[1]
        points.append(GeoPoint(lat / factor, lng / factor))
    return points


def _encode_value(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    chunks: list[str] = []
    while value >= 0x20:
        chunks.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    chunks.append(chr(value + 63))
    return "".join(chunks)


def encode_polyline(points: Sequence[GeoPoint], precision: int = _DEFAULT_PRECISION) -> str:
    factor = 10**precision
    encoded: list[str] = []
    previous_lat = previous_lng = 0
    for point in points:
        lat, lng = round(point.lat * factor), round(point.lng * factor)
        encoded.append(_encode_value(lat - previous_lat))
        encoded.append(_encode_value(lng - previous_lng))
        previous_lat, previous_lng = lat, lng
    return "".join(encoded)


def haversine_miles(a: GeoPoint, b: GeoPoint) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    d_lat, d_lng = lat2 - lat1, math.radians(b.lng - a.lng)
    h = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(h)))


def _project(points: Sequence[GeoPoint]) -> list[tuple[float, float]]:
    """Local equirectangular projection in metres, adequate for ~100 m tolerances."""
    reference = math.radians(sum(p.lat for p in points) / len(points))
    scale = math.radians(1) * EARTH_RADIUS_METRES
    return [(p.lng * scale * math.cos(reference), p.lat * scale) for p in points]


def _distance_to_segment(
    point: tuple[float, float], start: tuple[float, float], end: tuple[float, float]
) -> float:
    (px, py), (ax, ay), (bx, by) = point, start, end
    dx, dy = bx - ax, by - ay
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_squared))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplify(points: Sequence[GeoPoint], tolerance_m: float = 100.0) -> list[GeoPoint]:
    """Ramer-Douglas-Peucker, iterative (routes can have tens of thousands of vertices)."""
    if len(points) < 3:
        return list(points)
    projected = _project(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        farthest, max_distance = first, 0.0
        for index in range(first + 1, last):
            distance = _distance_to_segment(projected[index], projected[first], projected[last])
            if distance > max_distance:
                farthest, max_distance = index, distance
        if max_distance > tolerance_m:
            keep[farthest] = True
            stack.extend(((first, farthest), (farthest, last)))
    return [point for point, kept in zip(points, keep, strict=True) if kept]


def cumulative_miles(points: Sequence[GeoPoint], total_miles: float | None = None) -> list[float]:
    """Great-circle distance from the first point to every point, optionally rescaled so the
    last value equals `total_miles` (the routing provider's road distance)."""
    values = [0.0]
    for previous, current in itertools.pairwise(points):
        values.append(values[-1] + haversine_miles(previous, current))
    if total_miles is not None and values[-1] > 0:
        factor = total_miles / values[-1]
        values = [value * factor for value in values]
    return values


def mile_marker(cumulative: Sequence[float], segment_index: int, fraction: float) -> float:
    """Mile marker of a point `fraction` of the way along segment `segment_index` (1-based,
    as returned by ST_DumpSegments)."""
    if not 1 <= segment_index < len(cumulative):
        raise ValueError(f"segment_index {segment_index} is outside the route")
    start, end = cumulative[segment_index - 1], cumulative[segment_index]
    return start + fraction * (end - start)
