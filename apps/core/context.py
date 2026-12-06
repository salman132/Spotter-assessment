"""Per-request context shared across layers without passing the request around."""

from contextvars import ContextVar

from apps.core.tracing import TraceContext

_request_id: ContextVar[str] = ContextVar("request_id", default="")
_trace: ContextVar[TraceContext | None] = ContextVar("trace", default=None)


def current_request_id() -> str:
    return _request_id.get()


def set_request_id(value: str) -> None:
    _request_id.set(value)


def current_trace() -> TraceContext | None:
    return _trace.get()


def current_trace_id() -> str:
    trace = _trace.get()
    return trace.trace_id if trace else ""


def set_trace(value: TraceContext) -> None:
    _trace.set(value)
