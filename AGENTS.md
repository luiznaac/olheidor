# AGENTS.md

## Code map

- [Code map](docs/code-map.md)
- [`backend` code map](backend/docs/code-map.md)
- [`frontend` code map](frontend/docs/code-map.md)

## User-facing surface declaration

Surfaces: **HTTP + Browser**.

Run story: the local dev stack — MySQL in Docker, then the backend (`uv run poe migrate`,
`uv run poe seed:acceptance`, `uv run poe run`), then the Vite dev server (`npm run dev`). Boot and
check commands live in the [acceptance runbook](docs/runbooks/acceptance.md) and each lane's
`README.md`; app entry points live in [`docs/code-map.md`](docs/code-map.md).

Runbook: [`docs/runbooks/acceptance.md`](docs/runbooks/acceptance.md). Browser `start_url`:
`http://localhost:5273/`.
