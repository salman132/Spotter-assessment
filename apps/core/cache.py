"""Cache key standard (docs/standards/04-caching.md §4)."""

import hashlib
from collections.abc import Sequence

from django.conf import settings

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
