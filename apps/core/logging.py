"""Structured JSON logging (docs/standards/02-engineering-standards.md §10)."""

import logging
from datetime import UTC, datetime

import orjson
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.core.context import current_request_id, current_trace_id

REQUEST_RECORD_LOGGER = "route_planner.request"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "service": settings.SERVICE_NAME,
            "environment": settings.ENVIRONMENT,
            "request_id": current_request_id() or None,
            "trace_id": current_trace_id() or None,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra_record = getattr(record, "record", None)
        if isinstance(extra_record, dict):
            payload.update(extra_record)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return orjson.dumps(payload).decode()


def ensure_request_record_logger() -> None:
    """Fail at startup if request records would be silently dropped (01 §6.4)."""
    logger = logging.getLogger(REQUEST_RECORD_LOGGER)
    current: logging.Logger | None = logger
    while current is not None:
        if current.handlers:
            return
        if not current.propagate:
            break
        current = current.parent
    raise ImproperlyConfigured(f"Logger {REQUEST_RECORD_LOGGER!r} has no handler.")
