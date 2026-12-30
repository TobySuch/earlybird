# ── Stage 1: Build frontend assets ───────────────────────────────────────────
FROM oven/bun:1.5-slim AS frontend
WORKDIR /build

COPY package.json bun.lock ./
RUN bun install --frozen-lockfile

COPY static/ static/
COPY templates/ templates/

RUN bun run build

# A named stage (not COPY --from=<image>) so Dependabot can bump the version.
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

# ── Stage 2: Python runtime ───────────────────────────────────────────────────
FROM python:3.15-slim
WORKDIR /app

COPY --from=uv /uv /usr/local/bin/uv

# ffmpeg joins the audio of episodes too long for a single TTS request
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies from lock file (no dev group)
COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --frozen

COPY app/ app/
COPY migrations/ migrations/
COPY alembic.ini ./
COPY templates/ templates/
COPY --from=frontend /build/static/ static/

EXPOSE 8000
CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
