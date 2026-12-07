"""Per-client fixed-window rate limiting in Redis (01 §13). Fails closed."""

import hashlib
import logging
import time
from collections.abc import Callable
from typing import Final

import redis
from django.conf import settings
from django.http import HttpRequest, HttpResponseBase

from apps.core.errors import ErrorCode
from apps.core.redis_client import get_redis
from apps.core.views import json_error

logger = logging.getLogger(__name__)

WINDOW_S: Final = 60
LIMITED_PREFIX: Final = "/api/"
GetResponse = Callable[[HttpRequest], HttpResponseBase]


def _client_key(request: HttpRequest, window_start: int) -> str:
    address = request.META.get("REMOTE_ADDR", "") or "unknown"
    hashed = hashlib.sha256(address.encode()).hexdigest()[:16]  # never store raw IPs (04 §1.6)
    return f"{settings.CACHE_KEY_PREFIX}:v1:rate-limits:1:ip-{hashed}:{window_start}"


class RateLimitMiddleware:
    """Placed inside Correlation and RequestRecord so 429/503 carry IDs and are logged."""

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if not request.path.startswith(LIMITED_PREFIX):
            return self.get_response(request)
        limit = settings.RATE_LIMIT_PER_MINUTE
        now = int(time.time())
        window_start = now - now % WINDOW_S
        reset = window_start + WINDOW_S
        key = _client_key(request, window_start)
        try:
            pipeline = get_redis().pipeline(transaction=True)
            pipeline.incr(key)
            pipeline.expire(key, WINDOW_S)
            count = int(pipeline.execute()[0])
        except redis.RedisError as exc:
            logger.error("Rate limiter unavailable, rejecting request: %s", type(exc).__name__)
            return json_error(ErrorCode.SERVICE_UNAVAILABLE)  # fail closed (04 §8.2)

        if count > limit:
            response: HttpResponseBase = json_error(ErrorCode.RATE_LIMIT_EXCEEDED)
            response["Retry-After"] = str(max(1, reset - now))
        else:
            response = self.get_response(request)
        response["RateLimit-Limit"] = str(limit)
        response["RateLimit-Remaining"] = str(max(0, limit - count))
        response["RateLimit-Reset"] = str(reset)
        return response
