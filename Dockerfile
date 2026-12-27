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

# ===== runtime stage =====
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS runtime
WORKDIR /app
COPY --from=backend /app/.venv /app/.venv
COPY --from=backend /app/src /app/src
COPY --from=backend /app/pyproject.toml /app/pyproject.toml
EXPOSE 8080
ENV HTTP_PORT=8080
CMD ["sh", "-c", ".venv/bin/python -m olheidor.application.boot"]
