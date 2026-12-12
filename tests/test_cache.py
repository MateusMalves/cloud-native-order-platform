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

    def ping(self):
        return True


class BrokenRedis:
    def get(self, key):
        raise ConnectionError("redis down")

    def setex(self, key, ttl, value):
        raise ConnectionError("redis down")

    def delete(self, key):
        raise ConnectionError("redis down")

    def ping(self):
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
