"""FastAPI dependencies backed by ``app.state`` (easy to override in tests)."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from app.cache import OrderCache
from app.db import session_scope


def get_db(request: Request) -> Iterator[Session]:
    yield from session_scope(request.app.state.session_factory)


def get_cache(request: Request) -> OrderCache:
    return request.app.state.cache
