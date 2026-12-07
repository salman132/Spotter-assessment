import pytest

from apps.route_plans.domain.dto import GeocodeResult, GeoPoint
from apps.route_plans.domain.errors import LocationNotFoundError, LocationOutsideUsaError
from apps.route_plans.services.location_resolver import LocationResolver
from tests.unit.route_plans.fakes import FakeBoundary, FakeGeocoder

CHICAGO = GeoPoint(41.87897, -87.66063)


def resolver(
    geocoder: FakeGeocoder | None = None, boundary: FakeBoundary | None = None
) -> LocationResolver:
    return LocationResolver(geocoder or FakeGeocoder(), boundary or FakeBoundary())


def test_coordinates_skip_geocoder_and_round_to_five_decimals() -> None:
    geocoder = FakeGeocoder()
    location = resolver(geocoder).resolve("41.878114, -87.629798", "start")
    assert location.point == GeoPoint(41.87811, -87.6298)
    assert location.resolved_by == "coordinates"
    assert location.label == "41.87811,-87.62980"
    assert geocoder.calls == []


def test_place_name_is_geocoded() -> None:
    geocoder = FakeGeocoder({"chicago, il": GeocodeResult(CHICAGO, "Chicago, IL, USA", "USA")})
    location = resolver(geocoder).resolve("chicago, il", "finish")
    assert location.point == CHICAGO
    assert location.label == "Chicago, IL, USA"
    assert location.resolved_by == "geocoder"
    assert location.query == "chicago, il"


def test_unknown_place_raises_location_not_found_for_field() -> None:
    with pytest.raises(LocationNotFoundError) as caught:
        resolver().resolve("qwzxqv", "finish")
    assert caught.value.errors[0].field == "finish"


def test_outside_usa_rejected_by_boundary() -> None:
    toronto = GeoPoint(43.65320, -79.38320)
    with pytest.raises(LocationOutsideUsaError):
        resolver(boundary=FakeBoundary(outside=[toronto])).resolve("43.6532,-79.3832", "start")


def test_non_us_country_code_rejected() -> None:
    geocoder = FakeGeocoder({"paris": GeocodeResult(GeoPoint(48.85, 2.35), "Paris, France", "FRA")})
    with pytest.raises(LocationOutsideUsaError):
        resolver(geocoder).resolve("paris", "start")


def test_reversed_coordinates_are_outside_the_usa() -> None:
    reversed_chicago = GeoPoint(-87.6298, 41.87811)
    with pytest.raises(LocationOutsideUsaError):
        resolver(boundary=FakeBoundary(outside=[reversed_chicago])).resolve(
            "-87.6298,41.87811", "start"
        )


@pytest.mark.parametrize(
    "raw", ["0.00001,-87.6", "40.0,0.00004", "41.878114, -87.629798", "41.8,-87.6", "-0.5,0.1"]
)
def test_normalized_coordinates_are_still_recognized_as_coordinates(raw: str) -> None:
    from apps.route_plans.api.serializers import normalize_location
    from apps.route_plans.services.location_resolver import parse_coordinates

    normalized = normalize_location(raw)
    assert "e" not in normalized
    assert parse_coordinates(normalized) is not None


@pytest.mark.parametrize("query", ["toronto, on", "vancouver, bc", "toronto, on, canada"])
def test_non_us_region_code_is_rejected_before_geocoding(query: str) -> None:
    geocoder = FakeGeocoder()
    with pytest.raises(LocationOutsideUsaError) as caught:
        resolver(geocoder).resolve(query, "start")
    assert caught.value.errors[0].field == "start"
    assert geocoder.calls == []


def test_same_named_town_in_another_state_is_not_accepted() -> None:
    toronto_oh = GeocodeResult(GeoPoint(40.45711, -80.60615), "Toronto, OH, USA", "USA", "OH")
    geocoder = FakeGeocoder({"toronto, ks": toronto_oh})
    with pytest.raises(LocationNotFoundError):
        resolver(geocoder).resolve("toronto, ks", "start")


@pytest.mark.parametrize("query", ["chicago, il", "chicago, il, usa", "chicago, il, united states"])
def test_matching_state_code_is_accepted(query: str) -> None:
    chicago = GeocodeResult(CHICAGO, "Chicago, IL, USA", "USA", "IL")
    location = resolver(FakeGeocoder({query: chicago})).resolve(query, "start")
    assert location.label == "Chicago, IL, USA"


def test_place_without_a_state_code_is_not_region_checked() -> None:
    springfield = GeocodeResult(GeoPoint(37.2, -93.29), "Springfield, MO, USA", "USA", "MO")
    location = resolver(FakeGeocoder({"springfield": springfield})).resolve("springfield", "start")
    assert location.label == "Springfield, MO, USA"
