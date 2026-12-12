"""Application settings, read exclusively from environment variables.

No secrets live in code: local defaults are demo-only values (SQLite file,
no Redis, tracing off) and every real deployment injects its own values.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "cloud-native-order-platform"
    app_env: str = "local"
    log_level: str = "INFO"
    # PostgreSQL in production/compose, SQLite for local dev and tests.
    database_url: str = "sqlite:///./orders.db"
    # Empty string disables Redis; the app degrades gracefully without it.
    redis_url: str = ""
    cache_ttl_seconds: int = 60
    otel_enabled: bool = False
    # "console" | "otlp" | "none"
    otel_exporter: str = "console"
    otel_otlp_endpoint: str = "http://localhost:4318/v1/traces"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            app_name=os.getenv("APP_NAME", cls.app_name),
            app_env=os.getenv("APP_ENV", cls.app_env),
            log_level=os.getenv("LOG_LEVEL", cls.log_level),
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            redis_url=os.getenv("REDIS_URL", cls.redis_url),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", cls.cache_ttl_seconds)),
            otel_enabled=_as_bool(os.getenv("OTEL_ENABLED"), cls.otel_enabled),
            otel_exporter=os.getenv("OTEL_EXPORTER", cls.otel_exporter).lower(),
            otel_otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", cls.otel_otlp_endpoint),
        )


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
