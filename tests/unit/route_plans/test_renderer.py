from typing import Any

import orjson

from apps.route_plans.api.representation import RoutePlanRenderer, canonical_params
from tests.unit.route_plans.plans import QUERY, sample_plan


def render() -> Any:
    return orjson.loads(RoutePlanRenderer().render(sample_plan(), QUERY))


def test_envelope_and_data_keys_in_contract_order() -> None:
    body = render()
    assert list(body) == ["success", "message", "data", "meta", "links"]
    assert body["message"] == "Route plan computed successfully."
    assert list(body["data"]) == [
        "start",
        "finish",
        "route",
        "vehicle",
        "fuel_stops",
        "summary",
        "map",
    ]


def test_rounding_rules() -> None:
    data = render()["data"]
    stop = data["fuel_stops"][0]
    assert stop["mile_marker"] == 403.2
    assert stop["price_per_gallon"] == 3.189
    assert stop["gallons"] == 50.41
    assert stop["cost"] == 160.79
    assert stop["fuel_on_arrival_gallons"] == 9.68
    assert stop["off_route_miles"] == 0.8
    assert stop["station"] == {
        "id": 20,
        "name": "PILOT TRAVEL CENTER #1243",
        "address": "I-80, EXIT 27",
        "city": "Joliet",
        "state": "IL",
        "lat": 41.52503,
        "lng": -88.08173,
        "location_precision": "town",
    }
    assert data["route"] == {
        "distance_miles": 1004.1,
        "duration_hours": 19.1,
        "bbox": [-105.01837, 39.73846, -87.62974, 41.90565],
        "polyline": "a~l~Fjk~uO",
    }
    assert data["summary"] == {
        "total_gallons": 50.41,
        "total_fuel_cost": 160.79,
        "average_price_per_gallon": 3.19,
        "stops": 1,
        "stations_considered": 87,
    }


def test_average_price_is_null_without_purchases() -> None:
    from dataclasses import replace

    plan = replace(sample_plan(), stops=(), total_gallons=0.0, total_cost=0.0)
    body = orjson.loads(RoutePlanRenderer().render(plan, QUERY))
    assert body["data"]["summary"]["average_price_per_gallon"] is None


def test_map_geojson_has_route_start_finish_and_stops() -> None:
    geojson = render()["data"]["map"]["geojson"]
    roles = [feature["properties"]["role"] for feature in geojson["features"]]
    assert geojson["type"] == "FeatureCollection"
    assert roles == ["route", "start", "finish", "fuel_stop"]
    assert geojson["features"][0]["geometry"]["coordinates"][0] == [-87.66063, 41.87897]
    assert geojson["features"][3]["properties"]["sequence"] == 1


def test_meta_and_links_are_deterministic() -> None:
    body = render()
    assert body["meta"] == {
        "dataset_version": 3,
        "algorithm": "greedy-min-cost-v1",
        "routing_provider": "openrouteservice",
        "units": {"distance": "mile", "volume": "gallon", "currency": "USD"},
    }
    expected = "/api/v1/route-plans/?corridor_miles=10.00&finish=39.7392%2C-104.9903&start=chicago%2C+il&start_fuel_gallons=50.00"
    assert body["links"] == {"self": expected}
    assert body["data"]["map"]["view_url"] == expected.replace("/api/v1/route-plans/", "/map/")


def test_renderer_output_is_byte_identical_for_equal_plans() -> None:
    renderer = RoutePlanRenderer()
    assert renderer.render(sample_plan(), QUERY) == renderer.render(sample_plan(), QUERY)


def test_renderer_has_no_volatile_fields() -> None:
    body = RoutePlanRenderer().render(sample_plan(), QUERY)
    for volatile in (b"request_id", b"_ms", b"cache", b"generated_at", b"trace"):
        assert volatile not in body


def test_canonical_params_are_alphabetical_with_fixed_number_format() -> None:
    assert canonical_params(QUERY) == [
        ("corridor_miles", "10.00"),
        ("finish", "39.7392,-104.9903"),
        ("start", "chicago, il"),
        ("start_fuel_gallons", "50.00"),
    ]


def test_map_geojson_lists_considered_stations_that_were_not_chosen() -> None:
    from dataclasses import replace

    plan = sample_plan()
    chosen = plan.stops[0].station
    other = replace(chosen, opis_id=21, name="LOVES #7", price=3.0049, mile_marker=120.04)
    plan = replace(plan, candidates=(other, chosen))
    wide = replace(QUERY, include_stations=True)
    body = orjson.loads(RoutePlanRenderer().render(plan, wide))
    features = body["data"]["map"]["geojson"]["features"]
    stations = [f for f in features if f["properties"]["role"] == "station"]
    assert [f["properties"] for f in stations] == [
        {
            "role": "station",
            "name": "LOVES #7",
            "city": "Joliet",
            "state": "IL",
            "price_per_gallon": 3.005,
            "mile_marker": 120.0,
        }
    ]
    assert stations[0]["geometry"]["coordinates"] == [-88.08173, 41.52503]

    assert body["links"]["self"].endswith("&include=stations")
    # The map page asks for stations itself, so its URL stays the plain route.
    assert "include" not in body["data"]["map"]["view_url"]


def test_stations_are_left_out_unless_asked_for() -> None:
    from dataclasses import replace

    plan = sample_plan()
    plan = replace(plan, candidates=(replace(plan.stops[0].station, opis_id=21),))
    body = orjson.loads(RoutePlanRenderer().render(plan, QUERY))
    roles = [f["properties"]["role"] for f in body["data"]["map"]["geojson"]["features"]]
    assert "station" not in roles
    assert "include" not in body["links"]["self"]
