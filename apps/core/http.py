"""The shared outbound HTTP client: explicit timeouts, keep-alive and a host allowlist.

01 §15: library default timeouts are never relied on, and the application may only call
allowlisted hosts (SSRF protection).
"""

from collections.abc import Iterable
from functools import cache
from urllib.parse import urlparse

import httpx
from django.conf import settings

CONNECT_TIMEOUT_S = 2.0
READ_TIMEOUT_S = 8.0
WRITE_TIMEOUT_S = 2.0
POOL_TIMEOUT_S = 1.0
# The provider keeps idle connections open for at least 55 s (measured); httpx's 5 s
# default made most cold requests pay a new TLS handshake. Stay below that so a reused
# connection is never one the server has already closed.
KEEPALIVE_EXPIRY_S = 50.0
USER_AGENT = "route-planner/1.0"


class OutboundHostNotAllowedError(httpx.RequestError):
    """Raised before any connection is made to a host that is not allowlisted."""


def build_http_client(allowed_hosts: Iterable[str]) -> httpx.Client:
    allowed = frozenset(host.lower() for host in allowed_hosts)

    def check_host(request: httpx.Request) -> None:
        if request.url.host.lower() not in allowed:
            raise OutboundHostNotAllowedError(
                f"Outbound host {request.url.host!r} is not allowlisted", request=request
            )

    return httpx.Client(
        timeout=httpx.Timeout(
            connect=CONNECT_TIMEOUT_S,
            read=READ_TIMEOUT_S,
            write=WRITE_TIMEOUT_S,
            pool=POOL_TIMEOUT_S,
        ),
        limits=httpx.Limits(
            max_connections=20, max_keepalive_connections=10, keepalive_expiry=KEEPALIVE_EXPIRY_S
        ),
        headers={"User-Agent": USER_AGENT},
        event_hooks={"request": [check_host]},
    )


def default_allowed_hosts() -> frozenset[str]:
    routing_host = urlparse(settings.ORS_BASE_URL).hostname or ""
    return frozenset({routing_host, *settings.CENSUS_ALLOWED_HOSTS})


@cache
def get_http_client() -> httpx.Client:
    return build_http_client(default_allowed_hosts())
