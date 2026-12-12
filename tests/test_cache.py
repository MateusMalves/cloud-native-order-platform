"""Redis cache: hit/miss, invalidation and graceful degradation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.cache import OrderCache
from app.config import Settings
from app.main import create_app
from tests.conftest import create_order


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value

    def delete(self, key):
        self.store.pop(key, None)

    def incr(self, key):
        value = int(self.store.get(key, "0")) + 1
        self.store[key] = str(value)
        return value

    def ping(self):
        return True


class BrokenRedis:
    def get(self, key):
        raise ConnectionError("redis down")

    def setex(self, key, ttl, value):
        raise ConnectionError("redis down")

    def delete(self, key):
        raise ConnectionError("redis down")

    def incr(self, key):
        raise ConnectionError("redis down")

    def ping(self):
        raise ConnectionError("redis down")

    def eval(self, script, numkeys, *keys_and_args):
        raise ConnectionError("redis down")


def _client(session_factory, cache) -> TestClient:
    app = create_app(
        settings=Settings(otel_enabled=False),
        session_factory=session_factory,
        cache=cache,
    )
    return TestClient(app)


def test_cache_hit_and_invalidation_on_transition(session_factory):
    with _client(session_factory, OrderCache(FakeRedis())) as client:
        order = create_order(client)
        first = client.get(f"/orders/{order['id']}")
        second = client.get(f"/orders/{order['id']}")
        assert first.headers["X-Cache"] == "MISS"
        assert second.headers["X-Cache"] == "HIT"
        assert second.json() == first.json()

        client.patch(f"/orders/{order['id']}/status", json={"status": "PAID"})
        after = client.get(f"/orders/{order['id']}")
        assert after.headers["X-Cache"] == "MISS"  # invalidated, no stale read
        assert after.json()["status"] == "PAID"


def test_broken_redis_falls_back_to_database(session_factory):
    with _client(session_factory, OrderCache(BrokenRedis())) as client:
        order = create_order(client)
        response = client.get(f"/orders/{order['id']}")
        assert response.status_code == 200
        assert response.headers["X-Cache"] == "MISS"
        ready = client.get("/ready")
        assert ready.status_code == 200  # Redis down does not block readiness
        assert ready.json()["redis"] == "unavailable"


def test_stale_populate_after_invalidate_is_never_served(session_factory):
    """The read-DB/populate vs update/invalidate race, replayed by hand.

    A slow reader captures generation G, reads the DB (PENDING), and is
    descheduled. Meanwhile the order is PAID and the cache invalidated
    (generation G+1). The slow reader then populates its stale payload --
    under generation G, where no reader will ever look again.
    """
    cache = OrderCache(FakeRedis())
    with _client(session_factory, cache) as client:
        order = create_order(client)
        stale_generation = cache.generation(order["id"])
        stale_payload = client.get(f"/orders/{order['id']}").json()
        assert stale_payload["status"] == "PENDING"

        client.patch(f"/orders/{order['id']}/status", json={"status": "PAID"})
        # Slow reader finally populates its pre-update payload.
        cache.set_order(order["id"], stale_payload, generation=stale_generation)

        after = client.get(f"/orders/{order['id']}")
        assert after.json()["status"] == "PAID"  # stale PENDING never served


class AtomicFakeRedis(FakeRedis):
    """FakeRedis with an eval() that runs the get script atomically."""

    def eval(self, script, numkeys, generation_key, prefix):
        generation = self.store.get(generation_key, "0")
        return self.store.get(f"{prefix}{generation}")


class RacingRedis(FakeRedis):
    """No eval(): an update lands between generation capture and payload read.

    The first payload GET simulates the interleaving: a concurrent update
    commits and invalidates (generation G -> G+1) while this reader is
    fetching the generation-G payload, which it then returns.
    """

    def __init__(self) -> None:
        super().__init__()
        self.armed = False

    def get(self, key):
        value = super().get(key)
        if self.armed and ":v" in key:
            self.armed = False
            generation_key = key.rsplit(":v", 1)[0] + ":generation"
            self.incr(generation_key)  # concurrent update invalidates
        return value


def test_cache_hit_race_update_between_generation_and_payload():
    """Hit-path race: payload read under G after invalidation to G+1.

    Without the generation re-check, get_order would return the stale
    pre-update payload. It must discard it and report a miss instead.
    """
    redis = RacingRedis()
    cache = OrderCache(redis)
    cache.set_order("o1", {"id": "o1", "status": "PENDING"})
    redis.armed = True
    assert cache.get_order("o1") is None  # stale hit discarded, not served


def test_cache_hit_atomic_read_never_serves_stale_generation():
    """With Lua available, generation+payload are one atomic read."""
    redis = AtomicFakeRedis()
    cache = OrderCache(redis)
    cache.set_order("o1", {"id": "o1", "status": "PENDING"})
    assert cache.get_order("o1")["status"] == "PENDING"
    cache.invalidate("o1")
    assert cache.get_order("o1") is None  # old generation unreachable
    cache.set_order("o1", {"id": "o1", "status": "PAID"})
    assert cache.get_order("o1")["status"] == "PAID"
