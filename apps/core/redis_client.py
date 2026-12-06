"""The single Redis connection pool (01 §15: explicit 0.25 s timeouts)."""

from functools import cache

import redis
from django.conf import settings

CONNECT_TIMEOUT_S = 0.25
SOCKET_TIMEOUT_S = 0.25
HEALTH_CHECK_INTERVAL_S = 30


@cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(
        settings.REDIS_URL,
        socket_connect_timeout=CONNECT_TIMEOUT_S,
        socket_timeout=SOCKET_TIMEOUT_S,
        health_check_interval=HEALTH_CHECK_INTERVAL_S,
    )
