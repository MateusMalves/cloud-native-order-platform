"""Prometheus metrics (prometheus-client, default registry).

Route labels use the matched path template (e.g. ``/orders/{order_id}``),
never the raw URL, to keep label cardinality bounded.
"""

from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Order, OrderStatus

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "Total HTTP requests by method, route template and status code.",
    ["method", "route", "status"],
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds by method and route template.",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
ORDERS_CREATED = Counter(
    "orders_created_total",
    "Total orders created (idempotent replays are not counted).",
)
ORDER_TRANSITIONS = Counter(
    "order_status_transitions_total",
    "Order status transitions by source and target status.",
    ["from_status", "to_status"],
)
ORDERS_BY_STATUS = Gauge(
    "orders_by_status",
    "Current number of orders per status, refreshed on each scrape.",
    ["status"],
)

__all__ = [
    "CONTENT_TYPE_LATEST",
    "HTTP_LATENCY",
    "HTTP_REQUESTS",
    "ORDERS_BY_STATUS",
    "ORDERS_CREATED",
    "ORDER_TRANSITIONS",
    "refresh_orders_gauge",
    "render_metrics",
]


def refresh_orders_gauge(session: Session) -> None:
    """Set the per-status gauge from the database; never fail a scrape."""
    try:
        rows = session.execute(select(Order.status, func.count()).group_by(Order.status)).all()
    except Exception:  # noqa: BLE001 - metrics must not take the app down
        session.rollback()
        return
    counts = {str(status): count for status, count in rows}
    for status in OrderStatus:
        ORDERS_BY_STATUS.labels(status=status.value).set(counts.get(status.value, 0))


def render_metrics() -> bytes:
    return generate_latest()
