from pathlib import Path
from typing import Any

import pytest
import yaml
from django.test import Client
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from tests.api.wiring import URL, Wiring

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.yaml"


@pytest.fixture(scope="module")
def openapi() -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load(SCHEMA_PATH.read_text(encoding="utf-8"))
    return document


def validator(openapi: dict[str, Any], component: str) -> Draft202012Validator:
    registry = Registry().with_resource(
        "urn:openapi", Resource.from_contents(openapi, default_specification=DRAFT202012)
    )
    return Draft202012Validator(
        {"$ref": f"urn:openapi#/components/schemas/{component}"}, registry=registry
    )


def test_contract_is_openapi_3_1_with_the_route_plans_operation(openapi: dict[str, Any]) -> None:
    assert openapi["openapi"].startswith("3.1")
    operation = openapi["paths"]["/api/v1/route-plans/"]["get"]
    assert operation["x-cache-classification"] == "cacheable-public"
    assert {p["name"] for p in operation["parameters"]} == {
        "start",
        "finish",
        "start_fuel_gallons",
        "corridor_miles",
        "include",
        "cv",
    }
    assert {"200", "304", "406", "422", "429", "502", "503", "504"} <= set(operation["responses"])


def test_every_registered_error_code_is_documented(openapi: dict[str, Any]) -> None:
    from apps.core.errors import ErrorCode

    schemas = openapi["components"]["schemas"]
    reference = schemas["ErrorResponse"]["properties"]["code"]["$ref"].rsplit("/", 1)[-1]
    documented = set(schemas[reference]["enum"])
    assert documented == {code.value for code in ErrorCode}


def test_success_response_validates_against_the_contract(
    client: Client, wiring: Wiring, openapi: dict[str, Any]
) -> None:
    body = client.get(URL, {"start": "chicago, il", "finish": "39.7392,-104.9903"}).json()
    validator(openapi, "RoutePlanResponse").validate(body)


@pytest.mark.parametrize(
    "params",
    [
        {"finish": "39.7392,-104.9903"},
        {"start": "-87.6298,41.87811", "finish": "39.7392,-104.9903"},
    ],
)
def test_error_responses_validate_against_the_contract(
    client: Client, wiring: Wiring, openapi: dict[str, Any], params: dict[str, str]
) -> None:
    validator(openapi, "ErrorResponse").validate(client.get(URL, params).json())


def test_schema_endpoint_serves_the_contract(client: Client) -> None:
    response = client.get("/api/v1/schema/")
    assert response.status_code == 200
    assert b"openapi: 3.1" in response.content


def test_parameters_carry_machine_readable_limits_and_defaults(openapi: dict[str, Any]) -> None:
    parameters = {
        p["name"]: p["schema"]
        for p in openapi["paths"]["/api/v1/route-plans/"]["get"]["parameters"]
    }
    assert parameters["start"]["maxLength"] == 200
    assert parameters["start_fuel_gallons"] == {
        "type": "number",
        "minimum": 0,
        "maximum": 50,
        "default": 50,
    }
    assert parameters["corridor_miles"] == {
        "type": "number",
        "minimum": 1,
        "maximum": 25,
        "default": 10,
    }
    assert parameters["cv"]["minimum"] == 1


def test_responses_document_headers_examples_and_400(openapi: dict[str, Any]) -> None:
    responses = openapi["paths"]["/api/v1/route-plans/"]["get"]["responses"]
    for status in ("200", "304"):
        assert {
            "ETag",
            "Last-Modified",
            "Cache-Control",
            "X-Resource-Version",
            "X-Request-ID",
        } <= set(responses[status]["headers"])
    assert "X-Cache" in responses["200"]["headers"]
    assert "examples" in responses["200"]["content"]["application/json"]
    assert "400" in responses


@pytest.mark.parametrize(
    ("params", "headers", "status"),
    [
        (
            {"start": "chicago, il", "finish": "39.7392,-104.9903"},
            {"Accept": "text/html"},
            406,
        ),
        ({"start": "x", "finish": "y", "nope": "1"}, {}, 422),
    ],
)
def test_more_response_shapes_validate_against_the_contract(
    client: Client,
    wiring: Wiring,
    openapi: dict[str, Any],
    params: dict[str, str],
    headers: dict[str, str],
    status: int,
) -> None:
    response = client.get(URL, params, headers=headers)
    assert response.status_code == status
    component = "RoutePlanResponse" if status == 200 else "ErrorResponse"
    validator(openapi, component).validate(response.json())


def test_not_found_body_validates_against_the_contract(
    client: Client, openapi: dict[str, Any]
) -> None:
    validator(openapi, "ErrorResponse").validate(client.get("/api/v1/nothing/").json())


def test_plan_without_stops_validates_against_the_contract(
    client: Client, wiring: Wiring, openapi: dict[str, Any]
) -> None:
    from tests.api.wiring import CHICAGO
    from tests.unit.route_plans.fakes import straight_route

    wiring.routing.result = straight_route(90.0, CHICAGO, CHICAGO)
    body = client.get(URL, {"start": "chicago, il", "finish": "43.0389,-87.9065"}).json()
    assert body["data"]["summary"]["average_price_per_gallon"] is None
    validator(openapi, "RoutePlanResponse").validate(body)
