import pytest

from apps.core.resilience import CircuitBreaker


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def state_of(breaker: CircuitBreaker) -> str:
    return breaker.state


def test_breaker_opens_after_threshold_and_recovers_after_reset() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=5, reset_after_s=30.0, clock=clock)
    for _ in range(4):
        breaker.record_failure()
    assert breaker.allow()
    breaker.record_failure()
    assert state_of(breaker) == "open"
    assert not breaker.allow()
    clock.now = 30.0
    assert breaker.allow()
    assert state_of(breaker) == "half_open"
    assert not breaker.allow()  # only one trial call while half-open
    breaker.record_success()
    assert state_of(breaker) == "closed"


def test_failed_trial_call_reopens_the_breaker() -> None:
    clock = FakeClock()
    breaker = CircuitBreaker(failure_threshold=1, reset_after_s=30.0, clock=clock)
    breaker.record_failure()
    clock.now = 31.0
    assert breaker.allow()
    breaker.record_failure()
    assert state_of(breaker) == "open"
    assert not breaker.allow()


def test_success_resets_consecutive_failures() -> None:
    breaker = CircuitBreaker(failure_threshold=2, reset_after_s=30.0, clock=FakeClock())
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    assert state_of(breaker) == "closed"


@pytest.mark.parametrize("threshold", [0, -1])
def test_invalid_threshold_rejected(threshold: int) -> None:
    with pytest.raises(ValueError, match="failure_threshold"):
        CircuitBreaker(failure_threshold=threshold, reset_after_s=1.0)
