# syntax=docker/dockerfile:1
# Multi-stage build: dependencies in a venv, slim non-root runtime.
# The app runs from a venv; setuptools inherited from the base image is patched.

FROM python:3.13-slim AS builder
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r requirements.txt \
    && /opt/venv/bin/pip uninstall -y setuptools

FROM python:3.13-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
# Debian security updates, then patch setuptools before removing the base
# image's pip and ensurepip.
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/* \
    && /usr/local/bin/pip install --no-cache-dir --upgrade 'setuptools>=78.1.1' \
    && /usr/local/bin/pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.13/ensurepip
RUN groupadd --system app && useradd --system --gid app --home /app app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .
COPY scripts ./scripts
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=3)"
# Serve only. Migrations are a separate, explicit step: the PreSync Job
# in Kubernetes (k8s/base/migration-job.yaml) and the `migrate` service in
# docker-compose -- never a side effect of starting a replica.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
