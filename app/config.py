"""Application settings, read exclusively from environment variables.

No secrets live in code: local defaults are demo-only values (SQLite file,
no Redis, tracing off) and every real deployment injects its own values.

Production fails fast: with ``APP_ENV=prod`` (or ``ENVIRONMENT=prod``) the
process refuses to start unless ``DATABASE_URL`` points at PostgreSQL and
``REDIS_URL`` is set. A missing Secret therefore crash-loops loudly instead
of silently serving from a local SQLite file with the cache disabled.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

PROD_ENVS = {"prod", "production"}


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
    # Empty string disables Redis outside prod; prod requires it (below).
    redis_url: str = ""
    cache_ttl_seconds: int = 60
    otel_enabled: bool = False
    # "console" | "otlp" | "none"
    otel_exporter: str = "console"
    otel_otlp_endpoint: str = "http://localhost:4318/v1/traces"

    def __post_init__(self) -> None:
        if self.app_env.strip().lower() not in PROD_ENVS:
            return
        problems = []
        if not self.database_url.startswith(("postgresql://", "postgresql+")):
            problems.append(
                "DATABASE_URL must be a PostgreSQL URL in prod "
                f"(got scheme {self.database_url.split(':', 1)[0]!r}); "
                "refusing to fall back to SQLite"
            )
        if not self.redis_url.startswith(("redis://", "rediss://")):
            problems.append(
                "REDIS_URL must be set (redis:// or rediss://) in prod; "
                "refusing to run with the cache silently disabled"
            )
        if problems:
            raise RuntimeError("Invalid production configuration: " + "; ".join(problems))

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            app_name=os.getenv("APP_NAME", cls.app_name),
            app_env=os.getenv("APP_ENV") or os.getenv("ENVIRONMENT", cls.app_env),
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
