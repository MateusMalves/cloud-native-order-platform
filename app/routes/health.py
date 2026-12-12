"""Liveness, readiness and Prometheus scrape endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import metrics
from app.cache import OrderCache
from app.dependencies import get_cache, get_db

router = APIRouter(tags=["ops"])

DbSession = Annotated[Session, Depends(get_db)]
Cache = Annotated[OrderCache, Depends(get_cache)]


@router.get("/")
def root(request: Request) -> dict[str, str]:
    return {"service": request.app.title, "status": "ok", "docs": "/docs"}


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: process is up. Deliberately checks no dependencies."""
    return {"status": "ok"}


@router.get("/ready")
def ready(session: DbSession, cache: Cache) -> JSONResponse:
    """Readiness: database must answer; Redis is optional (fallback)."""
    try:
        session.execute(text("SELECT 1"))
        database = "ok"
    except Exception:  # noqa: BLE001
        session.rollback()
        database = "unavailable"
    if not cache.enabled:
        redis_state = "disabled"
    elif cache.ping():
        redis_state = "ok"
    else:
        redis_state = "unavailable"
    is_ready = database == "ok"
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": "ready" if is_ready else "not_ready",
            "database": database,
            "redis": redis_state,
        },
    )


@router.get("/metrics")
def prometheus_metrics(session: DbSession) -> Response:
    metrics.refresh_orders_gauge(session)
    return Response(content=metrics.render_metrics(), media_type=metrics.CONTENT_TYPE_LATEST)
