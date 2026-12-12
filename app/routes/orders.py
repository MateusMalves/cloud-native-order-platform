"""Order endpoints: create (idempotent), list, get, transition, delete."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app import services
from app.cache import OrderCache
from app.dependencies import get_cache, get_db
from app.models import OrderStatus
from app.schemas import OrderCreate, OrderOut, OrderPage, StatusTransition

router = APIRouter(prefix="/orders", tags=["orders"])

DbSession = Annotated[Session, Depends(get_db)]
Cache = Annotated[OrderCache, Depends(get_cache)]


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreate,
    session: DbSession,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
) -> OrderOut:
    try:
        order, created = services.create_order(session, payload, idempotency_key)
    except services.IdempotencyConflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if not created:
        # Idempotent replay of the original creation.
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotent-Replay"] = "true"
    return OrderOut.model_validate(order)


@router.get("", response_model=OrderPage)
def list_orders(
    session: DbSession,
    status_filter: Annotated[OrderStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderPage:
    orders, total = services.list_orders(session, status=status_filter, limit=limit, offset=offset)
    return OrderPage(
        items=[OrderOut.model_validate(order) for order in orders],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: str, session: DbSession, cache: Cache, response: Response) -> OrderOut:
    cached = cache.get_order(order_id)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return OrderOut.model_validate(cached)
    # Capture the cache generation before the DB read: if a concurrent
    # update invalidates while we read, our populate lands under the old
    # generation and is never served (see app/cache.py).
    generation = cache.generation(order_id)
    try:
        order = services.get_order(session, order_id)
    except services.OrderNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "order not found") from exc
    payload = OrderOut.model_validate(order)
    cache.set_order(order_id, payload.model_dump(mode="json"), generation=generation)
    response.headers["X-Cache"] = "MISS"
    return payload


@router.patch("/{order_id}/status", response_model=OrderOut)
def transition_order(
    order_id: str,
    payload: StatusTransition,
    session: DbSession,
    cache: Cache,
) -> OrderOut:
    try:
        order = services.transition_order(session, order_id, payload.status)
    except services.OrderNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "order not found") from exc
    except services.InvalidTransition as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    cache.invalidate(order_id)
    return OrderOut.model_validate(order)


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_order(order_id: str, session: DbSession, cache: Cache) -> Response:
    try:
        services.delete_order(session, order_id)
    except services.OrderNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "order not found") from exc
    except services.InvalidTransition as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "only CANCELLED orders can be deleted; cancel the order first",
        ) from exc
    cache.invalidate(order_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
