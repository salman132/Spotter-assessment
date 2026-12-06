"""W3C trace context handling (docs/standards/01-api-contract.md §5)."""

import re
import secrets
from dataclasses import dataclass

_TRACEPARENT = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}$")
_INVALID_TRACE_ID = "0" * 32
_INVALID_SPAN_ID = "0" * 16


@dataclass(frozen=True, slots=True)
class TraceContext:
    trace_id: str
    span_id: str
    parent_span_id: str | None


def _new_span_id() -> str:
    return secrets.token_hex(8)


def new_trace_context() -> TraceContext:
    return TraceContext(trace_id=secrets.token_hex(16), span_id=_new_span_id(), parent_span_id=None)


def parse_traceparent(value: str | None) -> TraceContext | None:
    """Continue an incoming trace; invalid or all-zero identifiers are ignored."""
    if not value:
        return None
    match = _TRACEPARENT.match(value.strip().lower())
    if match is None:
        return None
    trace_id, parent_span_id = match.groups()
    if trace_id == _INVALID_TRACE_ID or parent_span_id == _INVALID_SPAN_ID:
        return None
    return TraceContext(trace_id=trace_id, span_id=_new_span_id(), parent_span_id=parent_span_id)


def child_span(parent: TraceContext) -> TraceContext:
    return TraceContext(
        trace_id=parent.trace_id, span_id=_new_span_id(), parent_span_id=parent.span_id
    )


def format_traceparent(ctx: TraceContext) -> str:
    return f"00-{ctx.trace_id}-{ctx.span_id}-01"
