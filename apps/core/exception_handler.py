"""The single place where exceptions become error envelopes (01 §8, 02 §12)."""

import logging
from collections.abc import Mapping

from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.exceptions import ErrorDetail
from rest_framework.response import Response

from apps.core.context import current_request_id
from apps.core.envelope import error_body
from apps.core.errors import (
    DEFAULT_MESSAGES,
    HTTP_STATUS,
    DomainError,
    ErrorCode,
    FieldError,
    FieldErrorCode,
    code_for_status,
)

logger = logging.getLogger(__name__)

REQUIRED_MESSAGE = "This parameter is required."

_FIELD_CODES: Mapping[str, FieldErrorCode] = {
    "required": FieldErrorCode.REQUIRED,
    "min_value": FieldErrorCode.OUT_OF_RANGE,
    "max_value": FieldErrorCode.OUT_OF_RANGE,
    "min_length": FieldErrorCode.OUT_OF_RANGE,
    "max_length": FieldErrorCode.OUT_OF_RANGE,
    "max_digits": FieldErrorCode.OUT_OF_RANGE,
    "max_decimal_places": FieldErrorCode.OUT_OF_RANGE,
    "max_whole_digits": FieldErrorCode.OUT_OF_RANGE,
    "unknown_parameter": FieldErrorCode.UNKNOWN_PARAMETER,
}

_DRF_ERRORS: Mapping[type[exceptions.APIException], ErrorCode] = {
    exceptions.NotFound: ErrorCode.NOT_FOUND,
    exceptions.MethodNotAllowed: ErrorCode.METHOD_NOT_ALLOWED,
    exceptions.NotAcceptable: ErrorCode.NOT_ACCEPTABLE,
    exceptions.Throttled: ErrorCode.RATE_LIMIT_EXCEEDED,
}


def error_response(
    code: ErrorCode, message: str | None = None, errors: tuple[FieldError, ...] = ()
) -> Response:
    body = error_body(code, message or DEFAULT_MESSAGES[code], current_request_id(), errors)
    return Response(body, status=HTTP_STATUS[code])


def field_errors(detail: object) -> tuple[FieldError, ...]:
    """Flatten DRF validation detail into contract field errors."""
    if not isinstance(detail, Mapping):
        return (FieldError("non_field", FieldErrorCode.INVALID_FORMAT, str(detail)),)
    result: list[FieldError] = []
    for field, messages in detail.items():
        items = messages if isinstance(messages, list) else [messages]
        for item in items:
            drf_code = item.code if isinstance(item, ErrorDetail) else "invalid"
            code = _FIELD_CODES.get(str(drf_code), FieldErrorCode.INVALID_FORMAT)
            message = REQUIRED_MESSAGE if code is FieldErrorCode.REQUIRED else str(item)
            result.append(FieldError(str(field), code, message))
    return tuple(result)


def api_exception_handler(exc: Exception, context: Mapping[str, object]) -> Response:
    if isinstance(exc, DomainError):
        return error_response(exc.code, exc.message, exc.errors)
    if isinstance(exc, exceptions.ValidationError):
        return error_response(ErrorCode.VALIDATION_FAILED, errors=field_errors(exc.detail))
    if isinstance(exc, Http404 | PermissionDenied):
        return error_response(ErrorCode.NOT_FOUND)
    for drf_type, code in _DRF_ERRORS.items():
        if isinstance(exc, drf_type):
            return error_response(code)
    if isinstance(exc, exceptions.APIException):
        return error_response(code_for_status(exc.status_code))
    logger.exception("Unhandled exception", exc_info=exc)
    return error_response(ErrorCode.INTERNAL_ERROR)
