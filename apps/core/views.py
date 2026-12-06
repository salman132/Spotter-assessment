"""Framework-level fallbacks that keep the error contract outside DRF views."""

from django.http import HttpRequest, HttpResponse

from apps.core.context import current_request_id
from apps.core.envelope import dumps, error_body
from apps.core.errors import DEFAULT_MESSAGES, HTTP_STATUS, ErrorCode


def json_error(code: ErrorCode) -> HttpResponse:
    body = error_body(code, DEFAULT_MESSAGES[code], current_request_id())
    return HttpResponse(dumps(body), status=HTTP_STATUS[code], content_type="application/json")


def not_found(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return json_error(ErrorCode.NOT_FOUND)


def server_error(request: HttpRequest) -> HttpResponse:
    return json_error(ErrorCode.INTERNAL_ERROR)
