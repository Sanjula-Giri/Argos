# One image for every Argos Python service.
#
# The service is chosen by the compose `command:` (uvicorn module path), so the
# image is built once and reused for ledger, policy, audit, control, sandbox and
# the backend. Dependencies are installed from pyproject.toml rather than a
# lock so the image also builds on a fresh checkout without uv.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN pip install --no-cache-dir \
    "fastapi>=0.115,<1" \
    "uvicorn>=0.30,<1" \
    "httpx>=0.27,<1" \
    "python-multipart>=0.0.9,<1"

COPY argos_core ./argos_core
COPY services ./services
COPY apps ./apps
COPY infra/data ./infra/data

# Data lives on a mounted volume in compose, never in the image layer.
RUN mkdir -p /data && useradd --system --uid 10001 argos && chown -R argos /data
USER argos

# Compose publishes the per-service loopback ports; nothing is exposed here.
