"""Cache key standard (docs/standards/04-caching.md §4)."""

import contextlib
import hashlib
import logging
import random
import secrets
import time
from collections.abc import Callable, Sequence
from typing import Final, TypeVar

import redis
from django.conf import settings
from prometheus_client import Counter

from apps.core.redis_client import get_redis
from apps.core.resilience import CircuitBreaker

API_VERSION = "v1"
SCOPE = "public"
HASH_LENGTH = 32


def payload_hash(fields: Sequence[tuple[str, str]]) -> str:
    canonical = "&".join(f"{name}={value}" for name, value in fields)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:HASH_LENGTH]


def cache_key(resource: str, version: int, fields: Sequence[tuple[str, str]]) -> str:
    """`{prefix}:v1:{resource}:{version}:public:{sha256[:32]}` with fields in the given order."""
    prefix = settings.CACHE_KEY_PREFIX
    return f"{prefix}:{API_VERSION}:{resource}:{version}:{SCOPE}:{payload_hash(fields)}"


# --- TTLs, sentinel, guard and single flight (04 §6-§8) -------------------------------

logger = logging.getLogger(__name__)

T = TypeVar("T")

TTL_JITTER: Final = 0.10
NULL_SENTINEL: Final = b"__NULL__"
LOCK_TTL_MS: Final = 12_000
LOCK_WAIT_S: Final = 2.0
LOCK_POLL_S: Final = 0.05

CACHE_EVENTS = Counter(
    "route_planner_cache_events_total",
    "Cache outcomes per key family.",
    ["family", "outcome"],
)
LOCK_EVENTS = Counter(
    "route_planner_cache_lock_events_total",
    "Single-flight lock outcomes.",
    ["outcome"],
)

_RELEASE_LOCK = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end
return 0
"""


def jittered_ttl(seconds: int, rng: random.Random | None = None) -> int:
    """TTL with ±10% random jitter so entries do not expire together (04 §6.2)."""
    rng = rng or random.Random()  # noqa: S311  # jitter, not cryptography
    return max(1, round(seconds * (1 + rng.uniform(-TTL_JITTER, TTL_JITTER))))


class CacheUnavailableError(Exception):
    """Redis could not be used for this operation; the caller serves from the source."""


class CacheEntryError(Exception):
    """Redis answered, but the entry is unusable (wrong type, corrupt); treat it as a miss."""


class CacheGuard:
    """Runs Redis operations behind a circuit breaker; failures become CacheUnavailableError
    (04 §8.1: degrade to the source, never fail the request because of the cache)."""

    def __init__(
        self,
        breaker: CircuitBreaker,
        client_factory: Callable[[], redis.Redis] = get_redis,
    ) -> None:
        self._breaker = breaker
        self._client_factory = client_factory

    def run(self, family: str, operation: Callable[[redis.Redis], T]) -> T:
        if not self._breaker.allow():
            CACHE_EVENTS.labels(family, "bypass").inc()
            raise CacheUnavailableError
        try:
            result = operation(self._client_factory())
        except (redis.ConnectionError, redis.TimeoutError) as exc:
            self._breaker.record_failure()
            CACHE_EVENTS.labels(family, "bypass").inc()
            logger.warning("Cache %s bypassed: %s", family, type(exc).__name__)
            raise CacheUnavailableError from exc
        except redis.RedisError as exc:
            # Redis is healthy; this entry is not (e.g. WRONGTYPE). Do not trip the breaker.
            self._breaker.record_success()
            CACHE_EVENTS.labels(family, "error").inc()
            logger.warning("Cache %s entry unusable: %s", family, type(exc).__name__)
            raise CacheEntryError from exc
        except Exception:
            self._breaker.record_failure()  # never leave a half-open trial unresolved
            raise
        self._breaker.record_success()
        return result


class SingleFlight:
    """Lets one caller regenerate an expensive entry while others wait for it (04 §7)."""

    def __init__(
        self,
        guard: CacheGuard,
        *,
        lock_ttl_ms: int = LOCK_TTL_MS,
        wait_s: float = LOCK_WAIT_S,
        poll_s: float = LOCK_POLL_S,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._guard = guard
        self._lock_ttl_ms = lock_ttl_ms
        self._wait_s = wait_s
        self._poll_s = poll_s
        self._clock = clock
        self._sleep = sleep

    def run(self, key: str, read: Callable[[], T | None], compute: Callable[[], T]) -> T:
        lock_key = f"lock:{key}"
        token = secrets.token_hex(16)
        try:
            acquired = self._guard.run(
                "lock", lambda r: bool(r.set(lock_key, token, nx=True, px=self._lock_ttl_ms))
            )
        except CacheUnavailableError:
            return compute()
        if acquired:
            LOCK_EVENTS.labels("acquired").inc()
            try:
                return compute()
            finally:
                # If Redis is unavailable now, the lock expires on its own after lock_ttl_ms.
                with contextlib.suppress(CacheUnavailableError):
                    self._guard.run("lock", lambda r: r.eval(_RELEASE_LOCK, 1, lock_key, token))
        LOCK_EVENTS.labels("waited").inc()
        deadline = self._clock() + self._wait_s
        while self._clock() < deadline:
            self._sleep(self._poll_s)
            value = read()
            if value is not None:
                return value
            if not self._lock_held(lock_key):
                # The holder finished between our read and the lock check: read once more.
                value = read()
                if value is not None:
                    return value
                LOCK_EVENTS.labels("released_without_value").inc()
                return compute()  # the holder failed; do not keep waiting
        LOCK_EVENTS.labels("timeout").inc()
        return compute()  # never fail or block forever because a lock is held (04 §7.3)

    def _lock_held(self, lock_key: str) -> bool:
        try:
            return bool(self._guard.run("lock", lambda r: r.exists(lock_key)))
        except (CacheUnavailableError, CacheEntryError):
            return False
