"""Production configuration must fail fast, never degrade silently."""

from __future__ import annotations

import pytest

from app.config import Settings

POSTGRES = "postgresql+psycopg://orders:secret@rds.example:5432/orders?sslmode=require"
REDIS = "rediss://:secret@redis.example:6379/0"


def test_prod_with_postgres_and_redis_starts():
    settings = Settings(app_env="prod", database_url=POSTGRES, redis_url=REDIS)
    assert settings.app_env == "prod"


def test_prod_refuses_sqlite_fallback():
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        Settings(app_env="prod", database_url="sqlite:///./orders.db", redis_url=REDIS)


def test_prod_refuses_missing_redis():
    with pytest.raises(RuntimeError, match="REDIS_URL"):
        Settings(app_env="prod", database_url=POSTGRES, redis_url="")


def test_prod_defaults_refuse_to_start():
    # Exactly the missing-Secret scenario: every default in place.
    with pytest.raises(RuntimeError, match="DATABASE_URL.*REDIS_URL|REDIS_URL"):
        Settings(app_env="prod")


def test_local_defaults_still_work():
    settings = Settings()
    assert settings.database_url.startswith("sqlite")
    assert settings.redis_url == ""


def test_environment_alias_triggers_prod_checks(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "prod")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        Settings.from_env()
