"""Redis read-through cache for single-order lookups.

Redis is an optimisation, never a dependency: every operation swallows
connection errors and falls back to the database, so the app (and the test
suite) works with Redis down or absent.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class RedisLike(Protocol):
    def get(self, key: str) -> Any: ...
    def setex(self, key: str, ttl: int, value: str) -> Any: ...
    def delete(self, key: str) -> Any: ...
    def ping(self) -> Any: ...


class OrderCache:
    def __init__(self, client: RedisLike | None, ttl_seconds: int = 60) -> None:
        self._client = client
        self._ttl = ttl_seconds

    @classmethod
    def from_url(cls, redis_url: str, ttl_seconds: int = 60) -> OrderCache:
        if not redis_url:
            return cls(None, ttl_seconds)
        import redis  # local import: only needed when Redis is configured

        client = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
        )
        return cls(client, ttl_seconds)

    @property
    def enabled(self) -> bool:
        return self._client is not None

    @staticmethod
    def _key(order_id: str) -> str:
        return f"order:{order_id}"

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        if self._client is None:
            return None
        try:
            raw = self._client.get(self._key(order_id))
        except Exception:  # noqa: BLE001 - graceful fallback to DB
            logger.warning("redis_get_failed", extra={"order_id": order_id})
            return None
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None

    def set_order(self, order_id: str, payload: dict[str, Any]) -> None:
        if self._client is None:
            return
        try:
            self._client.setex(self._key(order_id), self._ttl, json.dumps(payload))
        except Exception:  # noqa: BLE001
            logger.warning("redis_set_failed", extra={"order_id": order_id})

    def invalidate(self, order_id: str) -> None:
        if self._client is None:
            return
        try:
            self._client.delete(self._key(order_id))
        except Exception:  # noqa: BLE001
            logger.warning("redis_delete_failed", extra={"order_id": order_id})

    def ping(self) -> bool:
        if self._client is None:
            return False
        try:
            return bool(self._client.ping())
        except Exception:  # noqa: BLE001
            return False
