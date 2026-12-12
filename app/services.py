"""Order business logic: creation, idempotency and status transitions."""

from __future__ import annotations

import hashlib
import json
import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import metrics
from app.models import ALLOWED_TRANSITIONS, Order, OrderItem, OrderStatus
from app.schemas import OrderCreate

logger = logging.getLogger(__name__)


class OrderNotFound(Exception):
    pass


class InvalidTransition(Exception):
    def __init__(self, current: OrderStatus, target: OrderStatus) -> None:
        self.current = current
        self.target = target
        allowed = sorted(s.value for s in ALLOWED_TRANSITIONS[current])
        super().__init__(
            f"cannot transition order from {current.value} to {target.value}; "
            f"allowed: {allowed or 'none (terminal state)'}"
        )


class IdempotencyConflict(Exception):
    pass


def _payload_hash(payload: OrderCreate) -> str:
    canonical = json.dumps(payload.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _find_by_idempotency_key(session: Session, key: str) -> Order | None:
    return session.scalar(select(Order).where(Order.idempotency_key == key))


def create_order(
    session: Session, payload: OrderCreate, idempotency_key: str | None
) -> tuple[Order, bool]:
    """Create an order, or replay the original for a repeated key.

    Returns ``(order, created)``. Same key + same payload replays the
    original order; same key + different payload raises
    :class:`IdempotencyConflict`.
    """
    request_hash = _payload_hash(payload)
    if idempotency_key:
        existing = _find_by_idempotency_key(session, idempotency_key)
        if existing is not None:
            if existing.request_hash != request_hash:
                raise IdempotencyConflict("Idempotency-Key already used with a different payload")
            return existing, False

    items = [
        OrderItem(
            sku=item.sku,
            name=item.name,
            quantity=item.quantity,
            unit_price_cents=item.unit_price_cents,
            line_total_cents=item.quantity * item.unit_price_cents,
        )
        for item in payload.items
    ]
    order = Order(
        customer_email=payload.customer_email,
        currency=payload.currency,
        status=OrderStatus.PENDING.value,
        # Total is computed server-side from the items, in integer cents.
        total_cents=sum(item.line_total_cents for item in items),
        idempotency_key=idempotency_key,
        request_hash=request_hash if idempotency_key else None,
        items=items,
    )
    session.add(order)
    try:
        session.commit()
    except IntegrityError:
        # Concurrent request with the same idempotency key won the race.
        session.rollback()
        if idempotency_key:
            existing = _find_by_idempotency_key(session, idempotency_key)
            if existing is not None:
                if existing.request_hash != request_hash:
                    raise IdempotencyConflict(
                        "Idempotency-Key already used with a different payload"
                    ) from None
                return existing, False
        raise
    session.refresh(order)
    metrics.ORDERS_CREATED.inc()
    logger.info(
        "order_created",
        extra={"order_id": order.id, "total_cents": order.total_cents},
    )
    return order, True


def get_order(session: Session, order_id: str) -> Order:
    order = session.get(Order, order_id)
    if order is None:
        raise OrderNotFound(order_id)
    return order


def list_orders(
    session: Session,
    *,
    status: OrderStatus | None,
    limit: int,
    offset: int,
) -> tuple[list[Order], int]:
    filters = []
    if status is not None:
        filters.append(Order.status == status.value)
    total = session.scalar(select(func.count()).select_from(Order).where(*filters)) or 0
    orders = list(
        session.scalars(
            select(Order)
            .where(*filters)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return orders, total


def transition_order(session: Session, order_id: str, target: OrderStatus) -> Order:
    order = get_order(session, order_id)
    current = OrderStatus(order.status)
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransition(current, target)
    order.status = target.value
    session.commit()
    session.refresh(order)
    metrics.ORDER_TRANSITIONS.labels(from_status=current.value, to_status=target.value).inc()
    logger.info(
        "order_status_changed",
        extra={"order_id": order.id, "from_status": current.value, "to_status": target.value},
    )
    return order


def delete_order(session: Session, order_id: str) -> None:
    """Hard-delete is only allowed for CANCELLED orders (audit trail)."""
    order = get_order(session, order_id)
    if OrderStatus(order.status) is not OrderStatus.CANCELLED:
        raise InvalidTransition(OrderStatus(order.status), OrderStatus.CANCELLED)
    session.delete(order)
    session.commit()
    logger.info("order_deleted", extra={"order_id": order_id})
