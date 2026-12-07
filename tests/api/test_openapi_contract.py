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
