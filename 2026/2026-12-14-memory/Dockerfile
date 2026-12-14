# --- Stage 1: build frontend ---
FROM node:24-alpine AS frontend-builder

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# --- Stage 2: backend ---
FROM python:3.14-slim

# tools the agent can use from bash
RUN apt-get update && apt-get install -y --no-install-recommends curl jq git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV AGENT_WORKDIR=/workspace
ENV MEMORY_DIR=/data/memories

COPY tools.py agent.py renderer.py schemas.py app.py ./
COPY memory/ ./memory/
COPY --from=frontend-builder /app/dist ./static

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
