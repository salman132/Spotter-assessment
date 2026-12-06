"""Circuit breaker and bounded retry for outbound calls (01 §15)."""

import random
import threading
import time
from collections.abc import Callable
from typing import Literal

import httpx

BreakerState = Literal["closed", "open", "half_open"]

RETRY_STATUSES = frozenset({429, 502, 503, 504})
BACKOFF_S = 0.2
BACKOFF_JITTER = 0.2
MIN_ATTEMPT_S = 0.5  # a retry with less time than this cannot succeed


class CircuitBreaker:
    """Opens after `failure_threshold` consecutive failures for `reset_after_s` seconds,
    then lets exactly one trial call through (half-open)."""

    def __init__(
        self,
        failure_threshold: int,
        reset_after_s: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        self._threshold = failure_threshold
        self._reset_after_s = reset_after_s
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None
        self._trial_in_flight = False
        self._lock = threading.Lock()

    @property
    def state(self) -> BreakerState:
        with self._lock:
            return self._state()

    def _state(self) -> BreakerState:
        if self._opened_at is None:
            return "closed"
        if self._clock() - self._opened_at >= self._reset_after_s:
            return "half_open"
        return "open"

    def allow(self) -> bool:
        with self._lock:
            state = self._state()
            if state == "closed":
                return True
            if state == "half_open" and not self._trial_in_flight:
                self._trial_in_flight = True
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._trial_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._trial_in_flight or self._failures >= self._threshold:
                self._opened_at = self._clock()
            self._trial_in_flight = False


def send_with_one_retry(
    send: Callable[[float], httpx.Response],
    *,
    deadline_s: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
) -> httpx.Response:
    """Call `send(remaining_seconds)` and retry once on a connection error or a retryable
    status, after a jittered backoff, only if a useful amount of time is left.

    Timeouts are never retried. When the retry is not possible, the last response is
    returned (or the last connection error re-raised) so the caller sees what happened.
    """
    started = clock()
    rng = rng or random.Random()  # noqa: S311  # jitter, not cryptography

    def remaining() -> float:
        return deadline_s - (clock() - started)

    for attempt in (1, 2):
        left = remaining()
        if left <= 0:
            raise httpx.ReadTimeout("request deadline exceeded")
        try:
            response = send(left)
        except httpx.ConnectError:
            if attempt == 2 or not _can_retry(remaining(), rng, sleep):
                raise
            continue
        if response.status_code not in RETRY_STATUSES or attempt == 2:
            return response
        if not _can_retry(remaining(), rng, sleep):
            return response
    raise AssertionError("unreachable: the loop always returns or raises")


def _can_retry(left: float, rng: random.Random, sleep: Callable[[float], None]) -> bool:
    backoff = BACKOFF_S * (1 + rng.uniform(-BACKOFF_JITTER, BACKOFF_JITTER))
    if left - backoff < MIN_ATTEMPT_S:
        return False
    sleep(backoff)
    return True
