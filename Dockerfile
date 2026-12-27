# syntax=docker/dockerfile:1
#
# Root image, composed at creation from each chosen stack's build-stage fragment plus one
# shared runtime stage. `docker build .` builds the final `runtime` stage. It is recomposed
# whenever creation adds a lane, so a hand edit here is replaced on the next lane creation —
# change the stack's fragment (or runtime) in environments instead.

# ===== backend build stage (python) =====
# Backend build-stage fragment for a project's root image. It is creation-only (declared as
# `instantiate.dockerfile`): creation keeps it out of the lane, and the project's root image
# composes this stage with the chosen stacks' stages and the shared runtime. The COPY paths are
# relative to the project root (`backend/` is python's default lane) and follow that lane; a
# `--lane` override is normalized when the root image is composed.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS backend
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Resolve dependencies first so a source-only change keeps this layer cached.
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

COPY backend/ ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev
# -> /app/.venv and /app/src

# ===== frontend build stage (react) =====
# Frontend build-stage fragment for a project's root image. It is creation-only (declared as
# `instantiate.dockerfile`): creation keeps it out of the lane, and the project's root image
# composes this stage with the chosen stacks' stages and the shared runtime. The COPY paths are
# relative to the project root (`frontend/` is react's default lane) and follow that lane; a
# `--lane` override is normalized when the root image is composed.
FROM node:22-slim AS frontend
WORKDIR /fe

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# Served at the nginx root; the API is reached through nginx's /api proxy, so the client's API base
# stays "/api" and the router base stays "/".
ENV VITE_BASE=/ \
    VITE_API_BASE=/api
RUN npm run build
# -> /fe/dist

# ===== runtime stage =====
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx \
    && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/default
WORKDIR /app
COPY --from=backend /app/.venv /app/.venv
COPY --from=backend /app/src /app/src
COPY --from=backend /app/alembic.ini /app/alembic.ini
COPY --from=backend /app/alembic /app/alembic
COPY --from=backend /app/scripts /app/scripts
COPY --from=backend /app/pyproject.toml /app/pyproject.toml
COPY --from=frontend /fe/dist /usr/share/nginx/html
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY deploy/entrypoint.sh /usr/local/bin/entrypoint.sh
ENV HTTP_PORT=8080
ENV APP_CMD=".venv/bin/python -m olheidor.application.boot"
ENV MIGRATE_CMD=".venv/bin/python scripts/migrate.py"
ENV PAIR=1
EXPOSE 80 8080
ENTRYPOINT ["sh", "/usr/local/bin/entrypoint.sh"]
