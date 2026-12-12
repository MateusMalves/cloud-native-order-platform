"""Redis read-through cache for single-order lookups.

Redis is an optimisation, never a dependency: every operation swallows
connection errors and falls back to the database, so the app (and the test
suite) works with Redis down or absent.

Race safety (generation versioning): each order has a generation counter
``order:{id}:generation`` and payloads live under
``order:{id}:v{generation}``. A reader captures the generation *before*
reading the database and writes the payload back under that generation.
Invalidation increments the generation, so a slow reader that read the
database before a concurrent update can only write its stale payload under
the old generation key -- which no reader will ever look at again. The
stale key simply expires by TTL. This closes the classic
read-DB-then-populate vs update-then-invalidate race without locks.

The cache-hit path is atomic too: generation and payload are read in a
single Lua script, so an invalidation cannot slip between capturing the
generation and fetching the payload and hand back a pre-update value.
Clients without ``eval`` fall back to re-checking the generation after
the payload read and discarding the payload if it moved.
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
    def incr(self, key: str) -> Any: ...
    def ping(self) -> Any: ...
    def eval(self, script: str, numkeys: int, *keys_and_args: str) -> Any: ...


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
    def _generation_key(order_id: str) -> str:
        return f"order:{order_id}:generation"

    @staticmethod
    def _key(order_id: str, generation: int) -> str:
        return f"order:{order_id}:v{generation}"

    def generation(self, order_id: str) -> int:
        """Current generation for an order (0 if never invalidated).

        Callers populating the cache must capture this *before* reading
        the database and pass it to :meth:`set_order`.
        """
        if self._client is None:
            return 0
        try:
            raw = self._client.get(self._generation_key(order_id))
        except Exception:  # noqa: BLE001 - graceful fallback to DB
            logger.warning("redis_get_failed", extra={"order_id": order_id})
            return 0
        try:
            return int(raw) if raw is not None else 0
        except (TypeError, ValueError):
            return 0

    # Atomic hit-path read: generation lookup and payload fetch happen in
    # one Lua script, so invalidate() cannot interleave between them.
    _GET_SCRIPT = """
local generation = redis.call('GET', KEYS[1]) or '0'
return redis.call('GET', ARGV[1] .. generation)
"""

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        if self._client is None:
            return None
        try:
            raw = self._read_current(order_id)
        except Exception:  # noqa: BLE001 - graceful fallback to DB
            logger.warning("redis_get_failed", extra={"order_id": order_id})
            return None
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None

    def _read_current(self, order_id: str) -> Any:
        """Payload for the generation current at read time, or None."""
        eval_fn = getattr(self._client, "eval", None)
        if eval_fn is not None:
            return eval_fn(
                self._GET_SCRIPT,
                1,
                self._generation_key(order_id),
                f"order:{order_id}:v",
            )
        # Fallback for clients without Lua: capture, read, re-check. If
        # the generation moved while reading, the payload may predate an
        # update -- discard it and let the caller read the database.
        generation = self.generation(order_id)
        raw = self._client.get(self._key(order_id, generation))
        if raw is not None and self.generation(order_id) != generation:
            return None
        return raw

    def set_order(
        self, order_id: str, payload: dict[str, Any], generation: int | None = None
    ) -> None:
        if self._client is None:
            return
        if generation is None:
            generation = self.generation(order_id)
        try:
            self._client.setex(self._key(order_id, generation), self._ttl, json.dumps(payload))
        except Exception:  # noqa: BLE001
            logger.warning("redis_set_failed", extra={"order_id": order_id})

    def invalidate(self, order_id: str) -> None:
        """Bump the generation; any in-flight stale populate lands on the
        old generation key and is never read again."""
        if self._client is None:
            return
        try:
            self._client.incr(self._generation_key(order_id))
        except Exception:  # noqa: BLE001
            logger.warning("redis_invalidate_failed", extra={"order_id": order_id})

    def ping(self) -> bool:
        if self._client is None:
            return False
        try:
            return bool(self._client.ping())
        except Exception:  # noqa: BLE001
            return False
