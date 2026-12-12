"""Health, readiness, metrics, request-id and JSON logging."""

from __future__ import annotations

import json
import logging

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.cache import OrderCache
from app.config import Settings
from app.logging_config import JsonFormatter, request_id_var
from app.main import create_app
from tests.conftest import create_order


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_reports_database_and_disabled_redis(client):
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok", "redis": "disabled"}


def test_ready_fails_when_database_is_down():
    broken_factory = sessionmaker(bind=create_engine("sqlite:////nonexistent-dir-xyz/orders.db"))
    app = create_app(
        settings=Settings(otel_enabled=False),
        session_factory=broken_factory,
        cache=OrderCache(None),
    )
    with TestClient(app, raise_server_exceptions=False) as broken_client:
        response = broken_client.get("/ready")
        assert response.status_code == 503
        assert response.json()["database"] == "unavailable"
        # Liveness must stay green even when a dependency is down.
        assert broken_client.get("/health").status_code == 200


def test_metrics_expose_http_and_order_series(client):
    order = create_order(client)
    client.patch(f"/orders/{order['id']}/status", json={"status": "PAID"})
    client.get(f"/orders/{order['id']}")

    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    body = response.text
    assert "http_requests_total" in body
    assert 'route="/orders"' in body  # template label, not raw ids
    assert "http_request_duration_seconds_bucket" in body
    assert "orders_created_total" in body
    assert 'order_status_transitions_total{from_status="PENDING",to_status="PAID"}' in body
    assert 'orders_by_status{status="PAID"} 1.0' in body
    assert 'orders_by_status{status="PENDING"} 0.0' in body


def test_request_id_is_echoed_and_generated(client):
    echoed = client.get("/health", headers={"X-Request-ID": "req-abc"})
    assert echoed.headers["X-Request-ID"] == "req-abc"
    generated = client.get("/health")
    assert generated.headers["X-Request-ID"]


def test_json_formatter_emits_structured_record():
    token = request_id_var.set("req-123")
    try:
        record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "order_created", (), None)
        record.order_id = "order-1"
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert payload["level"] == "INFO"
    assert payload["message"] == "order_created"
    assert payload["request_id"] == "req-123"
    assert payload["order_id"] == "order-1"
    assert payload["timestamp"]
