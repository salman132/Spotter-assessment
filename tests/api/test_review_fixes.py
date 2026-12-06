import logging

import pytest
from django.test import Client

from apps.core.context import current_request_id, current_trace


def test_cache_outcome_set_in_drf_view_reaches_request_record(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="route_planner.request"):
        client.get("/api/v1/_cache/")
    (record,) = [r.record for r in caplog.records if r.name == "route_planner.request"]  # type: ignore[attr-defined]
    assert record["cache"] == "HIT"


@pytest.mark.parametrize("debug", [True, False])
def test_exception_in_plain_view_returns_json_500(
    client: Client, settings: object, debug: bool
) -> None:
    settings.DEBUG = debug  # type: ignore[attr-defined]
    client.raise_request_exception = False
    response = client.get("/_plain_boom")
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert "plain secret" not in response.content.decode()


def test_bad_host_returns_json_400(client: Client) -> None:
    response = client.get("/live", HTTP_HOST="evil.example")
    assert response.status_code == 400
    assert response.json()["code"] == "BAD_REQUEST"


@pytest.mark.parametrize("method", ["post", "put", "delete", "options"])
def test_operational_endpoints_reject_other_methods(client: Client, method: str) -> None:
    response = getattr(client, method)("/live")
    assert response.status_code == 405
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"
    assert response["Allow"] == "GET, HEAD"


def test_options_on_drf_view_is_enveloped_405(client: Client) -> None:
    response = client.options("/api/v1/_probe/")
    assert response.status_code == 405
    assert response.json()["code"] == "METHOD_NOT_ALLOWED"


def test_http404_inside_drf_view_is_404_not_500(client: Client) -> None:
    response = client.get("/api/v1/_http404/")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_missing_trailing_slash_redirects_with_query(client: Client) -> None:
    response = client.get("/api/v1/_probe", {"count": "1"})
    assert response.status_code == 301
    assert response["Location"] == "/api/v1/_probe/?count=1"


def test_unknown_path_without_slash_is_still_404(client: Client) -> None:
    assert client.get("/api/v1/nothing-here").status_code == 404


def test_context_is_reset_after_the_request(client: Client) -> None:
    client.get("/nope/", HTTP_X_REQUEST_ID="leak-check")
    assert current_request_id() == ""
    assert current_trace() is None
