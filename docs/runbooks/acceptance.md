# Acceptance runbook — olheidor

Bootstrap-only runbook for the `self-served-acceptance` runner: one section per service, in start
order. The runner owns its browser, so no browser section lives here.

## Setup prose

- **Clean-checkout prerequisites**: Docker with a reachable daemon, `uv` (the backend toolchain),
  and Node 22 + npm. The `build` cells install dependencies on the host, the sanctioned acceptance
  exception.
- **Database**: MySQL starts empty under an isolated compose project (`olheidor-acceptance`); the
  `backend` start applies the Alembic schema then the idempotent acceptance catalog fixture
  (`docs/acceptance/fixtures/seed.sql`, applied by `uv run poe seed:acceptance`) so the SPA's watch
  editor has sources and attributes to choose from. No watches are seeded — the manifest creates
  them.
- **Env fixtures**: every backend setting has a dev default; MySQL runs as `root` with an empty
  password. Chameidor is not booted: `GATEWAYS__CHAMEIDOR__TOKEN` stays unset so boot skips
  sweep-task registration, and `CHAMEIDOR_TOKEN` defaults to the dev fixture that protects
  `POST /sweep`. A scan of a source needs its base URL in `SOURCES__BASE_URLS`; the `vtex-stub`
  service serves the recorded Muffato and Festval catalog payloads so the backend points its VTEX
  base URLs at it without network access. Hermes is not
  booted: `GATEWAYS__HERMES__URL` and `WATCHER_WEBHOOK_SECRET` keep their dev defaults; a briefing
  POST to the absent route records one `briefing_error` row and is not retried.
- **SPA / API wiring**: the Vite dev server proxies `/api/*` to the backend on `<api-port>`
  (`VITE_API_TARGET`); its bind port is the canonical dev-tool port `5273`. Browser `start_url` is
  `http://localhost:5273/`.
- **Port contention**: port `5273` must be free; stops are port- or process-scoped.

## mysql

| | |
|---|---|
| start | `docker compose -p olheidor-acceptance -f backend/docker-compose.yml up -d mysql` |
| ready | `docker compose -p olheidor-acceptance -f backend/docker-compose.yml exec -T mysql mysqladmin ping -h 127.0.0.1` |
| port  | `<mysql-port>` |
| stop  | `docker compose -p olheidor-acceptance -f backend/docker-compose.yml down -v` |
| build | `docker compose -p olheidor-acceptance -f backend/docker-compose.yml down -v` |
| env   | `MYSQL__PORT=<mysql-port>` |
| cwd   | `.` |

## vtex-stub

| | |
|---|---|
| start | `python3 docs/acceptance/fixtures/vtex_stub.py <vtex-stub-port>` |
| ready | `curl -fsS http://127.0.0.1:<vtex-stub-port>/health` |
| port  | `<vtex-stub-port>` |
| stop  | `pkill -f "[v]tex_stub.py" \|\| true` |
| build | — |
| cwd   | `.` |

## backend

| | |
|---|---|
| start | `uv run poe migrate && uv run poe seed:acceptance && uv run uvicorn olheidor.application.boot:app --host 0.0.0.0 --port <api-port> --no-access-log` |
| ready | `curl -fsS http://127.0.0.1:<api-port>/health/internal` |
| port  | `<api-port>` |
| stop  | `pkill -f "[u]vicorn olheidor.application.boot" \|\| true` |
| build | `uv sync` |
| env   | `HTTP_PORT=<api-port>`<br>`MYSQL__HOST=127.0.0.1`<br>`MYSQL__PORT=<mysql-port>`<br>`MYSQL__USER=root`<br>`MYSQL__PASSWORD=`<br>`MYSQL__DATABASE=olheidor`<br>`SOURCES__BASE_URLS={"muffato":"http://127.0.0.1:<vtex-stub-port>/muffato","festval":"http://127.0.0.1:<vtex-stub-port>/festval"}` |
| cwd   | `backend` |

## frontend

| | |
|---|---|
| start | `npm run dev` |
| ready | `curl -fsS http://127.0.0.1:5273/` |
| port  | `5273` |
| stop  | `fuser -k 5273/tcp \|\| true` |
| build | `npm ci` |
| env   | `FRONTEND_DEV_PORT=5273`<br>`VITE_API_TARGET=http://127.0.0.1:<api-port>` |
| cwd   | `frontend` |
