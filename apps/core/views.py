"""Framework-level fallbacks that keep the error contract outside DRF views."""

from collections.abc import Callable
from functools import wraps
from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.urls import Resolver404, resolve

from apps.core.context import current_request_id
from apps.core.envelope import dumps, error_body
from apps.core.errors import DEFAULT_MESSAGES, HTTP_STATUS, ErrorCode

CATCH_ALL_ROUTE = "^.*$"
View = Callable[[HttpRequest], HttpResponse]


def json_error(code: ErrorCode, status: int | None = None) -> HttpResponse:
    body = error_body(code, DEFAULT_MESSAGES[code], current_request_id())
    return HttpResponse(
        dumps(body), status=status or HTTP_STATUS[code], content_type="application/json"
    )


def allow_methods(*methods: str) -> Callable[[View], View]:
    """Reject any other method with the 405 envelope and an Allow header (01 §8.2)."""
    allowed = tuple(m.upper() for m in methods)

    def decorator(view: View) -> View:
        @wraps(view)
        def wrapper(request: HttpRequest) -> HttpResponse:
            if request.method not in allowed:
                response = json_error(ErrorCode.METHOD_NOT_ALLOWED)
                response["Allow"] = ", ".join(allowed)
                return response
            return view(request)

        return wrapper

    return decorator


def _slash_redirect(request: HttpRequest) -> HttpResponse | None:
    """01 §3.3: the trailing-slash form is canonical; redirect when it resolves."""
    if request.path.endswith("/"):
        return None
    try:
        match = resolve(request.path + "/")
    except Resolver404:
        return None
    if match.route == CATCH_ALL_ROUTE:
        return None
    query = urlencode(request.GET, doseq=True)
    return HttpResponsePermanentRedirect(request.path + "/" + (f"?{query}" if query else ""))


def not_found(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return _slash_redirect(request) or json_error(ErrorCode.NOT_FOUND)


def bad_request(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return json_error(ErrorCode.BAD_REQUEST)


def server_error(request: HttpRequest) -> HttpResponse:
    return json_error(ErrorCode.INTERNAL_ERROR)
