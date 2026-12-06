import httpx
import pytest

from apps.core.resilience import MIN_ATTEMPT_S, send_with_one_retry


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_no_retry_when_the_remaining_budget_is_too_small() -> None:
    clock = Clock()
    calls: list[float] = []

    def send(remaining: float) -> httpx.Response:
        calls.append(remaining)
        clock.now = 10.0 - MIN_ATTEMPT_S  # the first attempt used almost all of the budget
        return httpx.Response(503)

    response = send_with_one_retry(send, deadline_s=10.0, clock=clock, sleep=lambda _: None)
    assert response.status_code == 503  # the last response is returned, not a made-up error
    assert len(calls) == 1


def test_never_sends_with_zero_or_negative_time_left() -> None:
    readings = iter([0.0, 11.0])  # started at 0 s; already past the 10 s deadline

    def send(remaining: float) -> httpx.Response:
        raise AssertionError("must not be called without time left")

    with pytest.raises(httpx.TimeoutException):
        send_with_one_retry(
            send, deadline_s=10.0, clock=lambda: next(readings), sleep=lambda _: None
        )


def test_retries_once_on_connect_error_then_reraises_the_original() -> None:
    attempts: list[int] = []

    def send(remaining: float) -> httpx.Response:
        attempts.append(1)
        raise httpx.ConnectError("refused")

    with pytest.raises(httpx.ConnectError, match="refused"):
        send_with_one_retry(send, deadline_s=10.0, clock=Clock(), sleep=lambda _: None)
    assert len(attempts) == 2


@pytest.mark.parametrize("status", [429, 502, 503, 504])
def test_retryable_statuses_are_retried_once(status: int) -> None:
    responses = iter([httpx.Response(status), httpx.Response(200)])
    response = send_with_one_retry(
        lambda _: next(responses), deadline_s=10.0, clock=Clock(), sleep=lambda _: None
    )
    assert response.status_code == 200
