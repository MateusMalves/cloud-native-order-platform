"""FastAPI application factory.

Run locally:  uvicorn app.main:app --reload
In compose/Kubernetes the same image runs behind the platform's ingress;
schema changes are applied with Alembic before the process starts.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from sqlalchemy.orm import Session, sessionmaker

from app import metrics
from app.cache import OrderCache
from app.config import Settings, get_settings
from app.db import make_session_factory
from app.logging_config import configure_logging, request_id_var
from app.routes import health, orders
from app.tracing import setup_tracing

logger = logging.getLogger(__name__)

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return path
    # Fallback (e.g. 404s): normalise ids so cardinality stays bounded.
    return _UUID_RE.sub("{id}", request.url.path)


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    cache: OrderCache | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Orders API: FastAPI + SQLAlchemy + PostgreSQL + Redis.",
    )
    app.state.settings = settings
    app.state.session_factory = session_factory or make_session_factory(settings.database_url)
    app.state.cache = cache or OrderCache.from_url(settings.redis_url, settings.cache_ttl_seconds)

    @app.middleware("http")
    async def observability_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled_error", extra={"path": request.url.path})
            raise
        finally:
            duration = time.perf_counter() - started
        route = _route_template(request)
        metrics.HTTP_REQUESTS.labels(
            method=request.method, route=route, status=str(response.status_code)
        ).inc()
        metrics.HTTP_LATENCY.labels(method=request.method, route=route).observe(duration)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "http_request",
            extra={
                "method": request.method,
                "route": route,
                "status_code": response.status_code,
                "duration_ms": round(duration * 1000, 2),
            },
        )
        request_id_var.reset(token)
        return response

    app.include_router(health.router)
    app.include_router(orders.router)
    setup_tracing(app, settings)
    return app


app = create_app()
