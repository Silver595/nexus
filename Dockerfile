FROM node:26-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.12 AS uv
FROM python:3.14-slim-bookworm AS backend
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev
COPY backend/app ./app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
RUN install -d -m 0700 -o 10001 -g 10001 /run/nexus-vault
USER 10001:10001
EXPOSE 8000
# Let the API loop take the GIL sooner during CPU-heavy spreadsheet work.
CMD ["python", "-c", "import sys, uvicorn; sys.setswitchinterval(0.0005); uvicorn.main()", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log"]

FROM backend AS app
COPY --from=frontend /build/dist /app/frontend
ENV NEXUS_FRONTEND_DIST=/app/frontend
