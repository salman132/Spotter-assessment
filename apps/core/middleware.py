"""Correlation, request records and security headers (01 §5, §6, §14)."""

import logging
import re
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import orjson
from django.conf import settings
from django.http import HttpRequest, HttpResponseBase

from apps.core.context import (
    current_cache_outcome,
    current_request_id,
    current_trace,
    request_context,
)
from apps.core.errors import code_for_status
from apps.core.logging import REQUEST_RECORD_LOGGER
from apps.core.timing import current_timings
from apps.core.tracing import new_trace_context, parse_traceparent
from apps.core.views import json_error

GetResponse = Callable[[HttpRequest], HttpResponseBase]

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
CATCH_ALL_ROUTE = "^.*$"

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

record_logger = logging.getLogger(REQUEST_RECORD_LOGGER)


class CorrelationMiddleware:
    """Bind request ID and trace context for one request; echo them on every response.

    It is the outermost application middleware, so it is also the last line of the error
    contract: any 4xx/5xx that is not already JSON (framework debug pages, bad Host
    headers, errors raised inside other middleware) is replaced by the error envelope.
    """

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if REQUEST_ID_PATTERN.match(incoming) else str(uuid.uuid4())
        trace = parse_traceparent(request.headers.get("traceparent")) or new_trace_context()
        with request_context(request_id, trace):
            response = self.get_response(request)
            if response.status_code >= 400 and not _is_json(response):
                response = json_error(code_for_status(response.status_code), response.status_code)
        response["X-Request-ID"] = request_id
        response["X-Trace-ID"] = trace.trace_id
        response["X-Service"] = settings.SERVICE_NAME
        return response


class RequestRecordMiddleware:
    """Emit exactly one structured record per request (01 §6)."""

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        started = time.perf_counter()
        response = self.get_response(request)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)

        timings = current_timings()
        server_timing = timings.as_server_timing()
        if server_timing:
            response["Server-Timing"] = f"{server_timing}, total;dur={elapsed_ms}"

        trace = current_trace()
        status = response.status_code
        record: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "service": settings.SERVICE_NAME,
            "environment": settings.ENVIRONMENT,
            "endpoint": _endpoint(request),
            "method": request.method,
            "status": status,
            "response_time_ms": elapsed_ms,
            "request_id": current_request_id(),
            "trace_id": trace.trace_id if trace else None,
            "span_id": trace.span_id if trace else None,
            "parent_span_id": trace.parent_span_id if trace else None,
            "upstream": "client",
            "outcome": _outcome(status),
            "error_code": _error_code(response),
            "cache": current_cache_outcome(),
            **timings.as_record_fields(),
        }
        record_logger.info("request", extra={"record": record})
        return response


class SecurityHeadersMiddleware:
    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        response = self.get_response(request)
        for name, value in SECURITY_HEADERS.items():
            if name not in response:
                response[name] = value
        if request.is_secure():
            response["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


def _endpoint(request: HttpRequest) -> str:
    match = request.resolver_match
    if match is None or match.route == CATCH_ALL_ROUTE:
        return "unmatched"
    return "/" + match.route


def _outcome(status: int) -> str:
    if status >= 500:
        return "server_error"
    if status >= 400:
        return "client_error"
    return "success"


def _is_json(response: HttpResponseBase) -> bool:
    return response.get("Content-Type", "").startswith("application/json")


def _error_code(response: HttpResponseBase) -> str | None:
    if response.status_code < 400 or not _is_json(response):
        return None
    try:
        body = orjson.loads(getattr(response, "content", b""))
    except orjson.JSONDecodeError:
        return None
    code = body.get("code") if isinstance(body, dict) else None
    return code if isinstance(code, str) else None
