import json
import logging
import uuid

import pytest
from django.test import Client

URLS = ("/api/v1/_probe/?count=1", "/nope/")


@pytest.mark.parametrize("url", URLS)
def test_every_response_has_correlation_headers(client: Client, url: str) -> None:
    response = client.get(url)
    assert response["X-Service"] == "route-planner"
    assert len(response["X-Trace-ID"]) == 32
    assert uuid.UUID(response["X-Request-ID"])


def test_405_has_correlation_headers(client: Client) -> None:
    response = client.post("/api/v1/_probe/")
    assert response.status_code == 405
    assert response["X-Service"] == "route-planner"


def test_valid_incoming_request_id_is_echoed_unchanged(client: Client) -> None:
    response = client.get("/nope/", HTTP_X_REQUEST_ID="abc-123")
    assert response["X-Request-ID"] == "abc-123"
    assert response.json()["request_id"] == "abc-123"


def test_invalid_incoming_request_id_is_replaced(client: Client) -> None:
    request_id = client.get("/nope/", HTTP_X_REQUEST_ID="bad id!")["X-Request-ID"]
    assert request_id != "bad id!"
    assert uuid.UUID(request_id)


def test_incoming_traceparent_keeps_the_trace_id(client: Client) -> None:
    header = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    response = client.get("/nope/", HTTP_TRACEPARENT=header)
    assert response["X-Trace-ID"] == "4bf92f3577b34da6a3ce929d0e0e4736"


def test_security_headers_present(client: Client) -> None:
    response = client.get("/nope/")
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Content-Security-Policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert response["Referrer-Policy"] == "no-referrer"
    assert response["Permissions-Policy"] == "camera=(), microphone=(), geolocation=()"


def test_one_request_record_with_mandatory_fields(
    client: Client, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="route_planner.request"):
        client.get("/nope/", HTTP_X_REQUEST_ID="rec-1")
    records = [r for r in caplog.records if r.name == "route_planner.request"]
    assert len(records) == 1
    record = records[0].record  # type: ignore[attr-defined]  # set via logging extra
    for field in (
        "timestamp",
        "service",
        "environment",
        "endpoint",
        "method",
        "status",
        "response_time_ms",
        "request_id",
        "trace_id",
        "span_id",
        "parent_span_id",
        "upstream",
        "outcome",
        "error_code",
        "cache",
    ):
        assert field in record
    assert record["request_id"] == "rec-1"
    assert record["status"] == 404
    assert record["outcome"] == "client_error"
    assert record["error_code"] == "NOT_FOUND"
    json.dumps(record)
