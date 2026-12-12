"""Shared fixtures: in-memory SQLite, Redis disabled, tracing off."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cache import OrderCache
from app.config import Settings
from app.db import Base
from app.main import create_app


@pytest.fixture()
def session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def client(session_factory) -> TestClient:
    app = create_app(
        settings=Settings(otel_enabled=False),
        session_factory=session_factory,
        cache=OrderCache(None),  # no Redis: graceful fallback path
    )
    with TestClient(app) as test_client:
        yield test_client


def make_payload(**overrides) -> dict:
    payload = {
        "customer_email": "cliente@example.com",
        "currency": "EUR",
        "items": [
            {"sku": "SKU-1", "name": "Teclado", "quantity": 2, "unit_price_cents": 4999},
            {"sku": "SKU-2", "name": "Mouse", "quantity": 1, "unit_price_cents": 2599},
        ],
    }
    payload.update(overrides)
    return payload


@pytest.fixture()
def payload() -> dict:
    return make_payload()


def create_order(client: TestClient, payload: dict | None = None, **kwargs):
    response = client.post("/orders", json=payload or make_payload(), **kwargs)
    assert response.status_code == 201, response.text
    return response.json()
