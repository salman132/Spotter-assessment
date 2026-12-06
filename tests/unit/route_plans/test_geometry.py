import pytest

from apps.route_plans.domain.dto import GeoPoint
from apps.route_plans.domain.geometry import (
    cumulative_miles,
    decode_polyline,
    encode_polyline,
    haversine_miles,
    mile_marker,
    simplify,
)

CHICAGO = GeoPoint(41.8781, -87.6298)
DENVER = GeoPoint(39.7392, -104.9903)


def test_decode_google_reference_polyline() -> None:
    assert decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == [
        GeoPoint(38.5, -120.2),
        GeoPoint(40.7, -120.95),
        GeoPoint(43.252, -126.453),
    ]


def test_encode_decode_round_trip() -> None:
    points = [GeoPoint(41.87811, -87.6298), GeoPoint(39.7392, -104.9903), GeoPoint(0.0, 0.0)]
    assert decode_polyline(encode_polyline(points)) == points


def test_decode_empty_polyline() -> None:
    assert decode_polyline("") == []


def test_haversine_chicago_to_denver() -> None:
    assert haversine_miles(CHICAGO, DENVER) == pytest.approx(920.0, rel=0.01)


def test_simplify_keeps_endpoints_and_drops_collinear_points() -> None:
    line = [GeoPoint(40.0, -100.0 + i * 0.001) for i in range(101)]
    assert simplify(line, tolerance_m=100.0) == [line[0], line[-1]]


def test_simplify_keeps_a_real_corner() -> None:
    corner = [GeoPoint(40.0, -100.0), GeoPoint(40.0, -99.0), GeoPoint(41.0, -99.0)]
    assert simplify(corner, tolerance_m=100.0) == corner


def test_simplify_handles_short_inputs() -> None:
    assert simplify([], tolerance_m=100.0) == []
    assert simplify([CHICAGO], tolerance_m=100.0) == [CHICAGO]


def test_cumulative_starts_at_zero_and_grows() -> None:
    values = cumulative_miles([CHICAGO, DENVER, CHICAGO])
    assert values[0] == 0.0
    assert values[1] == pytest.approx(haversine_miles(CHICAGO, DENVER))
    assert values[2] == pytest.approx(2 * values[1])


def test_cumulative_is_scaled_to_route_distance() -> None:
    values = cumulative_miles([CHICAGO, DENVER, GeoPoint(39.0, -105.0)], total_miles=1004.1)
    assert values[-1] == pytest.approx(1004.1)
    assert values[1] / values[-1] == pytest.approx(
        haversine_miles(CHICAGO, DENVER)
        / cumulative_miles([CHICAGO, DENVER, GeoPoint(39.0, -105.0)])[-1]
    )


def test_cumulative_of_zero_length_line_is_not_scaled() -> None:
    assert cumulative_miles([CHICAGO, CHICAGO], total_miles=5.0) == [0.0, 0.0]


def test_mile_marker_interpolates_within_segment() -> None:
    cumulative = [0.0, 100.0, 250.0]
    assert mile_marker(cumulative, segment_index=1, fraction=0.5) == 50.0
    assert mile_marker(cumulative, segment_index=2, fraction=0.2) == pytest.approx(130.0)


def test_mile_marker_rejects_unknown_segment() -> None:
    with pytest.raises(ValueError, match="segment_index"):
        mile_marker([0.0, 1.0], segment_index=2, fraction=0.0)
