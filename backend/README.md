# olheidor

A Python backend service for a project's HTTP API, with MySQL persistence, built on FastAPI and SQLAlchemy with a hexagonal layout.

## Quickstart

Python 3.12 and Docker.

```bash
uv sync
docker compose up -d mysql
uv run poe migrate
uv run poe run
```

Or boot the full stack (backend + built SPA + MySQL) with `docker compose up --build` from the repo root.

The API listens on `http://localhost:8160`; MySQL publishes on `localhost:8162`.

The daily sweep is triggered by one shared chameidor periodic task (`0 6 * * *`) calling `POST /sweep`; configure the chameidor gateway, callback credentials and source base URLs as listed in `.env.example`. Without the gateway token the app boots and skips registration. Each watch's hits are POSTed signed to the Hermes `watcher-brief` route at `GATEWAYS__HERMES__URL` with the HMAC secret in `WATCHER_WEBHOOK_SECRET` (Vault key `watcher_webhook_secret`), which writes the briefing to #pingos.

<!-- TODO: replace the prerequisites with the product's own and paste the real /health output transcript here. -->

## Checks

```bash
uv run poe lint       # Ruff
uv run poe typecheck  # mypy --strict
uv run poe test       # pytest, integration suite included (needs Docker)
uv run poe check && uv run poe test-integration   # the canonical all-checks command
```

<!-- TODO: name any extra check the product adds. -->

## Docs

- [Code map](docs/code-map.md) — module, seam and entry-point navigation; open it when you need to find where a change lands.
- [Repository conventions](AGENTS.md) — architecture, wiring rules and the feature walkthrough; open it before adding a feature.
- [Domain glossary](CONTEXT.md) — the project's vocabulary; open it when a term is unclear.
- [Coding standards — Python lane](CODING_STANDARDS.md) — the idiom rules the tooling does not enforce; open it before writing code.
- Added on use: `docs/adr/` with the first ADR, `docs/runbooks/` with the first operational story, and `docs/research/` and topical docs as they are written.

<!-- TODO: add the product's topical docs here as they are born. -->
