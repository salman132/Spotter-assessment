from pathlib import Path
from typing import Any

import pytest
import yaml
from django.test import Client
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from apps.route_plans.api import places as places_module

pytestmark = [pytest.mark.integration, pytest.mark.django_db]
URL = "/api/v1/places/"


class FakeTowns:
    def __init__(self) -> None:
        self.calls = 0

    def towns(self) -> list[str]:
        self.calls += 1
        return ["Big Cabin, OK", "Waco, NE", "Waco, TX"]


@pytest.fixture
def towns(monkeypatch: pytest.MonkeyPatch) -> FakeTowns:
    fake = FakeTowns()
    monkeypatch.setattr(places_module, "StationTownRepository", lambda: fake)
    return fake


def test_places_returns_station_towns_in_the_envelope(client: Client, towns: FakeTowns) -> None:
    response = client.get(URL)
    body = response.json()
    assert response.status_code == 200
    assert body["success"] is True
    assert body["data"] == {"places": ["Big Cabin, OK", "Waco, NE", "Waco, TX"]}
    assert body["meta"]["count"] == 3
    assert response["Cache-Control"] == "public, max-age=300, must-revalidate"
    assert response["ETag"].startswith('"')


def test_places_revalidates_with_304(client: Client, towns: FakeTowns) -> None:
    etag = client.get(URL)["ETag"]
    response = client.get(URL, HTTP_IF_NONE_MATCH=etag)
    assert response.status_code == 304
    assert response.content == b""


def test_places_rejects_parameters(client: Client, towns: FakeTowns) -> None:
    response = client.get(URL, {"q": "chi"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["code"] == "UNKNOWN_PARAMETER"


def test_places_response_matches_the_contract(client: Client, towns: FakeTowns) -> None:
    openapi: dict[str, Any] = yaml.safe_load(
        (Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.yaml").read_text()
    )
    assert (
        openapi["paths"]["/api/v1/places/"]["get"]["x-cache-classification"] == "cacheable-public"
    )
    registry = Registry().with_resource(
        "urn:openapi", Resource.from_contents(openapi, default_specification=DRAFT202012)
    )
    Draft202012Validator(
        {"$ref": "urn:openapi#/components/schemas/PlacesResponse"}, registry=registry
    ).validate(client.get(URL).json())
