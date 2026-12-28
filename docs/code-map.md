# Code map

Repo navigation: each lane owns its exhaustive module map under its own `docs/code-map.md`; this page indexes the lanes, the seam between them and the repo-root entry points. Keep it an index — never restate a lane's map.

Vocabulary: **module**, **interface**, **seam**, **adapter**.

## Lanes

| Lane | Module map |
| --- | --- |
| `backend` | `backend/docs/code-map.md` |
| `frontend` | `frontend/docs/code-map.md` |

## Cross-lane seam

The HTTP JSON contract: `backend/src/olheidor/httpapi/schema.py` DTOs are mirrored by hand in
`frontend/src/api/types.ts` (and consumed by `frontend/src/api/client.ts`), so a DTO or endpoint
shape change crosses both lanes in the same commit.

## Entry points

Each lane's app entry points live in its module map; the repo-root entry points (the local stack, the composed image and the deploy files) belong here.

- `contracts/` — pinned copies of sibling-repo wire-contract fixtures (chameidor's periodic-task request).
- `docker-compose.yml` — full local stack: MySQL 26.10 (`olheidor`) plus the composed app image (API `8160`, web `8161`, MySQL `8162`). The app applies `backend/alembic/versions/*.py` at boot through `deploy/entrypoint.sh`.
- `Dockerfile` — composed root image: backend build stage (uv resolves `.venv` and copies `alembic.ini`, `alembic/`, `scripts/`), frontend build stage, and the nginx + uvicorn runtime.
- `deploy/entrypoint.sh` — runs `MIGRATE_CMD` (`python scripts/migrate.py`) under `set -e` before `APP_CMD`, aborting the container on a failed migration; `PAIR=1` then hands the foreground to nginx.
- `deploy/nginx.conf` — serves the built SPA and proxies `/api/` to uvicorn on `:8080`.
