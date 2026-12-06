"""Per-request context shared across layers without passing the request around.

Values are bound for exactly one request and reset afterwards, so nothing leaks into the
next request served by the same thread.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from apps.core.timing import bind_timings
from apps.core.tracing import TraceContext

_request_id: ContextVar[str] = ContextVar("request_id", default="")
_trace: ContextVar[TraceContext | None] = ContextVar("trace", default=None)
_cache_outcome: ContextVar[str | None] = ContextVar("cache_outcome", default=None)


def current_request_id() -> str:
    return _request_id.get()


def current_trace() -> TraceContext | None:
    return _trace.get()


def current_trace_id() -> str:
    trace = _trace.get()
    return trace.trace_id if trace else ""


def current_cache_outcome() -> str | None:
    return _cache_outcome.get()


def set_cache_outcome(value: str) -> None:
    _cache_outcome.set(value)


@contextmanager
def request_context(request_id: str, trace: TraceContext) -> Iterator[None]:
    tokens = (
        _request_id.set(request_id),
        _trace.set(trace),
        _cache_outcome.set(None),
    )
    with bind_timings():
        try:
            yield
        finally:
            _cache_outcome.reset(tokens[2])
            _trace.reset(tokens[1])
            _request_id.reset(tokens[0])
