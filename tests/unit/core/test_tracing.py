import logging

import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.core.logging import ensure_request_record_logger
from apps.core.timing import Timings
from apps.core.tracing import child_span, format_traceparent, new_trace_context, parse_traceparent

VALID = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def test_parse_valid_traceparent() -> None:
    ctx = parse_traceparent(VALID)
    assert ctx is not None
    assert ctx.trace_id == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert ctx.parent_span_id == "00f067aa0ba902b7"
    assert len(ctx.span_id) == 16
    assert ctx.span_id != ctx.parent_span_id


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "garbage",
        "00-" + "0" * 32 + "-" + "1" * 16 + "-01",
        "00-" + "a" * 32 + "-" + "0" * 16 + "-01",
    ],
)
def test_invalid_traceparent_is_ignored(value: str | None) -> None:
    assert parse_traceparent(value) is None


def test_new_trace_and_child_span_formats() -> None:
    root = new_trace_context()
    child = child_span(root)
    assert child.trace_id == root.trace_id
    assert child.parent_span_id == root.span_id
    assert format_traceparent(child) == f"00-{child.trace_id}-{child.span_id}-01"


def test_timings_render_server_timing_and_trace() -> None:
    timings = Timings()
    timings.add("routing", 412.4, cache="MISS")
    timings.add("db", 14.0)
    assert timings.as_server_timing() == "routing;dur=412.4, db;dur=14.0"
    assert timings.as_trace() == [
        {"step": "routing", "response_time_ms": 412.4, "cache": "MISS", "status": "ok"},
        {"step": "db", "response_time_ms": 14.0, "cache": None, "status": "ok"},
    ]


def test_missing_request_record_handler_fails_fast() -> None:
    logger = logging.getLogger("route_planner.request")
    saved, logger.handlers = logger.handlers, []
    saved_propagate, logger.propagate = logger.propagate, False
    try:
        with pytest.raises(ImproperlyConfigured):
            ensure_request_record_logger()
    finally:
        logger.handlers, logger.propagate = saved, saved_propagate


def test_system_check_reports_missing_request_record_handler() -> None:
    from apps.core.checks import request_record_logger_check

    logger = logging.getLogger("route_planner.request")
    saved, logger.handlers = logger.handlers, []
    saved_propagate, logger.propagate = logger.propagate, False
    try:
        assert [m.id for m in request_record_logger_check(None)] == ["core.E001"]
    finally:
        logger.handlers, logger.propagate = saved, saved_propagate
    assert request_record_logger_check(None) == []


def test_server_timing_sums_repeated_steps_in_first_seen_order() -> None:
    timings = Timings()
    timings.add("geocode", 200.0)
    timings.add("db", 30.0)
    timings.add("geocode", 150.5)
    timings.add("db", 1.2)
    assert timings.as_server_timing() == "geocode;dur=350.5, db;dur=31.2"
    assert len(timings.as_trace()) == 4
