"""OpenTelemetry tracing setup.

Exporter is chosen by env: ``console`` (local/compose demo), ``otlp``
(OTLP/HTTP to a collector) or ``none``. Disabled entirely unless
``OTEL_ENABLED=true``, so tests never emit spans.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI

from app.config import Settings

logger = logging.getLogger(__name__)


def setup_tracing(app: FastAPI, settings: Settings) -> bool:
    if not settings.otel_enabled or settings.otel_exporter == "none":
        return False
    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            ConsoleSpanExporter,
            SimpleSpanProcessor,
        )

        provider = TracerProvider(
            resource=Resource.create(
                {
                    "service.name": settings.app_name,
                    "deployment.environment": settings.app_env,
                }
            )
        )
        if settings.otel_exporter == "otlp":
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(endpoint=settings.otel_otlp_endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
        else:
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
    except Exception:  # noqa: BLE001 - tracing must never block startup
        logger.exception("tracing_setup_failed")
        return False
    logger.info("tracing_enabled", extra={"exporter": settings.otel_exporter})
    return True
