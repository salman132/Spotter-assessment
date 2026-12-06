"""Per-request step timings for Server-Timing, request records and debug traces."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Step:
    step: str
    ms: float
    cache: str | None
    status: str


class Timings:
    def __init__(self) -> None:
        self._steps: list[Step] = []

    def add(self, step: str, ms: float, *, cache: str | None = None, status: str = "ok") -> None:
        self._steps.append(Step(step, round(ms, 1), cache, status))

    def as_server_timing(self) -> str:
        return ", ".join(f"{s.step};dur={s.ms}" for s in self._steps)

    def as_trace(self) -> list[dict[str, object]]:
        return [
            {"step": s.step, "response_time_ms": s.ms, "cache": s.cache, "status": s.status}
            for s in self._steps
        ]

    def as_record_fields(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for s in self._steps:
            totals[f"{s.step}_ms"] = round(totals.get(f"{s.step}_ms", 0.0) + s.ms, 1)
        return totals


_timings: ContextVar[Timings | None] = ContextVar("timings", default=None)


@contextmanager
def bind_timings() -> Iterator[Timings]:
    timings = Timings()
    token = _timings.set(timings)
    try:
        yield timings
    finally:
        _timings.reset(token)


def current_timings() -> Timings:
    """The current request's timings, or a throwaway collector outside a request."""
    timings = _timings.get()
    return timings if timings is not None else Timings()


@contextmanager
def timed(step: str, *, cache: str | None = None) -> Iterator[None]:
    started = time.perf_counter()
    status = "ok"
    try:
        yield
    except Exception:
        status = "error"
        raise
    finally:
        current_timings().add(
            step, (time.perf_counter() - started) * 1000, cache=cache, status=status
        )
