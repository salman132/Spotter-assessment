from typing import Any

from django.test import Client

from tests.api.wiring import URL, Wiring

PARAMS = {"start": "chicago, il", "finish": "39.7392,-104.9903"}


def test_debug_trace_adds_meta_trace_when_enabled(
    client: Client, wiring: Wiring, settings: Any
) -> None:
    settings.DEBUG_TRACE_ENABLED = True
    response = client.get(URL, PARAMS, HTTP_X_DEBUG_TRACE="true")
    trace = response.json()["meta"]["trace"]
    assert [step["step"] for step in trace][:2] == ["cache", "geocode"]
    assert all({"step", "response_time_ms", "cache", "status"} <= set(step) for step in trace)
    assert response["Cache-Control"] == "no-store"


def test_debug_trace_ignored_when_disabled(client: Client, wiring: Wiring, settings: Any) -> None:
    settings.DEBUG_TRACE_ENABLED = False
    response = client.get(URL, PARAMS, HTTP_X_DEBUG_TRACE="true")
    assert response.status_code == 200
    assert "trace" not in response.json()["meta"]
    assert response["Cache-Control"] == "public, max-age=300, must-revalidate"


def test_debug_response_keeps_data_and_etag_and_is_not_cached(
    client: Client, wiring: Wiring, settings: Any
) -> None:
    settings.DEBUG_TRACE_ENABLED = True
    debug = client.get(URL, PARAMS, HTTP_X_DEBUG_TRACE="true")
    normal = client.get(URL, PARAMS)
    assert debug.json()["data"] == normal.json()["data"]
    assert debug["ETag"] == normal["ETag"]
    assert b"trace" not in normal.content
