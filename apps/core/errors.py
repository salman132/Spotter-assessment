"""Error code registry (docs/standards/01-api-contract.md §8.2)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class ErrorCode(StrEnum):
    BAD_REQUEST = "BAD_REQUEST"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    LOCATION_NOT_FOUND = "LOCATION_NOT_FOUND"
    LOCATION_OUTSIDE_USA = "LOCATION_OUTSIDE_USA"
    SAME_START_AND_FINISH = "SAME_START_AND_FINISH"
    ROUTE_NOT_FOUND = "ROUTE_NOT_FOUND"
    NO_FUEL_STATION_IN_RANGE = "NO_FUEL_STATION_IN_RANGE"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    NOT_ACCEPTABLE = "NOT_ACCEPTABLE"
    RATE_LIMIT_EXCEEDED = "RATE_LIMIT_EXCEEDED"
    ROUTING_PROVIDER_ERROR = "ROUTING_PROVIDER_ERROR"
    ROUTING_PROVIDER_UNAVAILABLE = "ROUTING_PROVIDER_UNAVAILABLE"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    ROUTING_PROVIDER_TIMEOUT = "ROUTING_PROVIDER_TIMEOUT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class FieldErrorCode(StrEnum):
    REQUIRED = "REQUIRED"
    INVALID_FORMAT = "INVALID_FORMAT"
    OUT_OF_RANGE = "OUT_OF_RANGE"
    UNKNOWN_PARAMETER = "UNKNOWN_PARAMETER"
    NOT_FOUND = "NOT_FOUND"
    OUTSIDE_USA = "OUTSIDE_USA"


HTTP_STATUS: Final[Mapping[ErrorCode, int]] = {
    ErrorCode.BAD_REQUEST: 400,
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.LOCATION_NOT_FOUND: 422,
    ErrorCode.LOCATION_OUTSIDE_USA: 422,
    ErrorCode.SAME_START_AND_FINISH: 422,
    ErrorCode.ROUTE_NOT_FOUND: 422,
    ErrorCode.NO_FUEL_STATION_IN_RANGE: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.METHOD_NOT_ALLOWED: 405,
    ErrorCode.NOT_ACCEPTABLE: 406,
    ErrorCode.RATE_LIMIT_EXCEEDED: 429,
    ErrorCode.ROUTING_PROVIDER_ERROR: 502,
    ErrorCode.ROUTING_PROVIDER_UNAVAILABLE: 503,
    ErrorCode.SERVICE_UNAVAILABLE: 503,
    ErrorCode.ROUTING_PROVIDER_TIMEOUT: 504,
    ErrorCode.INTERNAL_ERROR: 500,
}

DEFAULT_MESSAGES: Final[Mapping[ErrorCode, str]] = {
    ErrorCode.BAD_REQUEST: "The request could not be processed.",
    ErrorCode.VALIDATION_FAILED: "One or more validation errors occurred.",
    ErrorCode.LOCATION_NOT_FOUND: "The location could not be found.",
    ErrorCode.LOCATION_OUTSIDE_USA: "The location is outside the USA.",
    ErrorCode.SAME_START_AND_FINISH: "Start and finish are the same place.",
    ErrorCode.ROUTE_NOT_FOUND: "No drivable route was found between start and finish.",
    ErrorCode.NO_FUEL_STATION_IN_RANGE: (
        "Part of the route has no fuel station within the vehicle's range."
    ),
    ErrorCode.NOT_FOUND: "Resource not found.",
    ErrorCode.METHOD_NOT_ALLOWED: "Method not allowed.",
    ErrorCode.NOT_ACCEPTABLE: "Only application/json responses are available.",
    ErrorCode.RATE_LIMIT_EXCEEDED: "Rate limit exceeded.",
    ErrorCode.ROUTING_PROVIDER_ERROR: "The routing provider returned an invalid response.",
    ErrorCode.ROUTING_PROVIDER_UNAVAILABLE: "The routing provider is unavailable.",
    ErrorCode.SERVICE_UNAVAILABLE: "The service is temporarily unavailable.",
    ErrorCode.ROUTING_PROVIDER_TIMEOUT: "The routing provider did not respond in time.",
    ErrorCode.INTERNAL_ERROR: "An unexpected error occurred.",
}


@dataclass(frozen=True, slots=True)
class FieldError:
    field: str
    code: str
    message: str


class DomainError(Exception):
    """A failure with a registered error code. HTTP status is chosen at the boundary."""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR

    def __init__(self, message: str | None = None, errors: Sequence[FieldError] = ()) -> None:
        self.message = message or DEFAULT_MESSAGES[self.code]
        self.errors = tuple(errors)
        super().__init__(self.message)


def code_for_status(status: int) -> ErrorCode:
    """Registered code for a framework-produced error status."""
    by_status = {
        400: ErrorCode.BAD_REQUEST,
        403: ErrorCode.NOT_FOUND,
        404: ErrorCode.NOT_FOUND,
        405: ErrorCode.METHOD_NOT_ALLOWED,
        406: ErrorCode.NOT_ACCEPTABLE,
        429: ErrorCode.RATE_LIMIT_EXCEEDED,
        503: ErrorCode.SERVICE_UNAVAILABLE,
    }
    if status in by_status:
        return by_status[status]
    return ErrorCode.BAD_REQUEST if 400 <= status < 500 else ErrorCode.INTERNAL_ERROR
