# syntax=docker/dockerfile:1
# One image for every role: the API (default command) and Celery workers (override the command).

# --- Frontend build ---------------------------------------------------------
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- Python dependencies ----------------------------------------------------
FROM python:3.12-slim AS backend
COPY --from=ghcr.io/astral-sh/uv:0.8.0 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first, so code changes don't invalidate this layer.
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY backend/ ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

# --- Runtime ----------------------------------------------------------------
FROM python:3.12-slim AS runtime
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=backend /app/.venv /app/.venv
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY --from=frontend /frontend/dist /app/static
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    CLEARWISE_STATIC_DIR=/app/static
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health/live', timeout=2)"
CMD ["uvicorn", "clearwise.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

# --- Hosted demo (docs/hosted-demo.md) --------------------------------------
# `docker build --target demo`: the app with a throwaway Postgres inside, already filled with
# simulated history. Every container starts from that same state. Never use it for real data.
FROM frontend AS frontend-demo
RUN VITE_DEMO=true npm run build

FROM runtime AS demo
USER root
RUN apt-get update \
  && apt-get install -y --no-install-recommends postgresql-common \
  && echo "create_main_cluster = false" >> /etc/postgresql-common/createcluster.conf \
  && apt-get install -y --no-install-recommends postgresql \
  && ln -s /usr/lib/postgresql/*/bin /opt/postgresql \
  && rm -rf /var/lib/apt/lists/* \
  && install -d -o app -g app /demo
COPY docker/demo-start.sh /usr/local/bin/demo-start
COPY --from=frontend-demo /frontend/dist /app/static
ENV PATH="/opt/postgresql:$PATH" \
    PGDATA=/demo/db \
    CLEARWISE_ENVIRONMENT=demo \
    CLEARWISE_DEV_AUTH=true \
    CLEARWISE_DATABASE_URL=postgresql+psycopg://app@127.0.0.1:5432/postgres
USER app
RUN initdb --auth=trust --encoding=UTF8 --locale=C.UTF-8 >/dev/null \
  && printf '%s\n' "listen_addresses = '127.0.0.1'" "unix_socket_directories = '/tmp'" \
    "fsync = off" "max_wal_size = 128MB" "min_wal_size = 32MB" \
    "dynamic_shared_memory_type = mmap" >> "$PGDATA/postgresql.conf" \
  && pg_ctl -w start >/dev/null \
  && alembic upgrade head \
  && python -m clearwise.sim.hosted_demo fill \
  && pg_ctl -w stop
CMD ["demo-start"]

# The default target stays the normal image.
FROM runtime
