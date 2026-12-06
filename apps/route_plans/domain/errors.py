"""Domain failures of route planning, each tied to one registered error code (01 §8.2)."""

from typing import Literal

from apps.core.errors import DomainError, ErrorCode, FieldError, FieldErrorCode

LocationField = Literal["start", "finish"]


class NoFuelStationInRangeError(DomainError):
    code = ErrorCode.NO_FUEL_STATION_IN_RANGE


class LocationNotFoundError(DomainError):
    code = ErrorCode.LOCATION_NOT_FOUND

    def __init__(self, field: LocationField) -> None:
        message = f"The {field} location could not be found."
        super().__init__(message, [FieldError(field, FieldErrorCode.NOT_FOUND, message)])


class LocationOutsideUsaError(DomainError):
    code = ErrorCode.LOCATION_OUTSIDE_USA

    def __init__(self, field: LocationField) -> None:
        message = f"The {field} location is outside the USA."
        super().__init__(message, [FieldError(field, FieldErrorCode.OUTSIDE_USA, message)])


class SameStartAndFinishError(DomainError):
    code = ErrorCode.SAME_START_AND_FINISH


class RouteNotFoundError(DomainError):
    code = ErrorCode.ROUTE_NOT_FOUND


class RoutingProviderError(DomainError):
    code = ErrorCode.ROUTING_PROVIDER_ERROR


class RoutingProviderUnavailableError(DomainError):
    code = ErrorCode.ROUTING_PROVIDER_UNAVAILABLE


class RoutingProviderTimeoutError(DomainError):
    code = ErrorCode.ROUTING_PROVIDER_TIMEOUT
