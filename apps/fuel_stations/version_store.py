"""Dataset version store: PostgreSQL is authoritative, Redis holds a TTL-less mirror (04 §9.3)."""

import logging
from datetime import datetime

import orjson
import redis
from django.conf import settings

from apps.core.redis_client import get_redis
from apps.fuel_stations.repositories import DatasetVersionRepository
from apps.route_plans.domain.dto import DatasetVersion

logger = logging.getLogger(__name__)

# Write the mirror only if it is missing or older, so a slow importer can never move it back.
_SET_IF_NEWER = """
local current = redis.call('GET', KEYS[1])
if current then
  local decoded = cjson.decode(current)
  if tonumber(decoded['version']) >= tonumber(ARGV[2]) then return 0 end
end
redis.call('SET', KEYS[1], ARGV[1])
return 1
"""


class MirrorWriteFailedError(Exception):
    """The Redis mirror of the dataset version could not be written."""


class DatasetVersionStore:
    def __init__(self, repository: DatasetVersionRepository) -> None:
        self._repository = repository

    @property
    def key(self) -> str:
        return f"{settings.CACHE_KEY_PREFIX}:v1:versions:fuel-dataset"

    def current(self) -> DatasetVersion:
        try:
            raw = get_redis().get(self.key)
        except redis.RedisError as exc:
            logger.warning("Dataset version mirror unavailable: %s", type(exc).__name__)
            return self._repository.current()
        if isinstance(raw, bytes):
            return _decode(raw)
        version = self._repository.current()
        try:
            self.mirror(version)
        except MirrorWriteFailedError:
            logger.warning("Could not repopulate the dataset version mirror")
        return version

    def mirror(self, version: DatasetVersion, *, force: bool = False) -> None:
        """Write the mirror (no TTL, 04 §6). Monotonic unless `force` (PostgreSQL is the
        authority, so reconciling from it may also correct a mirror that is ahead)."""
        payload = orjson.dumps(
            {
                "version": version.version,
                "imported_at": version.imported_at.isoformat() if version.imported_at else None,
            }
        )
        try:
            client = get_redis()
            if force:
                client.set(self.key, payload)
            else:
                client.eval(_SET_IF_NEWER, 1, self.key, payload, version.version)
        except redis.RedisError as exc:
            logger.error("Dataset version mirror write failed: %s", type(exc).__name__)
            raise MirrorWriteFailedError from exc

    def reconcile(self) -> DatasetVersion:
        version = self._repository.current()
        mirrored = self._read_mirror()
        if mirrored is None or mirrored.version != version.version:
            self.mirror(version, force=True)
        return version

    def _read_mirror(self) -> DatasetVersion | None:
        try:
            raw = get_redis().get(self.key)
        except redis.RedisError as exc:
            raise MirrorWriteFailedError from exc
        return _decode(raw) if isinstance(raw, bytes) else None


def _decode(raw: bytes) -> DatasetVersion:
    data = orjson.loads(raw)
    imported_at = data.get("imported_at")
    return DatasetVersion(
        version=int(data["version"]),
        imported_at=datetime.fromisoformat(imported_at) if imported_at else None,
    )
