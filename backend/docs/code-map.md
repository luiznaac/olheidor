# Code map

Module → key files → seam index, plus the app entry points; seeded from the scaffold — re-author it with the `code-map` skill as the project's modules grow.

The layers are one package, `src/olheidor/`, with one sub-package each; `import-linter` enforces that dependencies point inward (`application → httpapi/persistence/gateway → usecase`).

## Modules

### `usecase/` — domain models, ports and services
**Purpose**: the pure core. Owns the health-check ports (`IHealthChecker`, `IHealthGateway`), the observation-store ports (`ISourceAdapter`, `IObservationStore`), the watch edit domain (`WatchDefinition`, revisions, subscriptions, the daily 06:00 scan clock), the `HealthCheckResult` and observation models, the transaction port and the cross-cutting helpers. Imports no framework — `import-linter` forbids `fastapi`, `sqlalchemy`, `httpx`, `uvicorn` and `pydantic` here.
**Files**: `src/olheidor/usecase/health/{checker,gateway,telemetry}.py`; `src/olheidor/usecase/observation/{model,adapter,store,recorder}.py`; `src/olheidor/usecase/watch/{model,gateway,validation,service}.py`; `src/olheidor/usecase/configuration/transaction.py`; `src/olheidor/usecase/commons/{time,logging,request_context,asyncx,exceptions}.py`
**Seam(s)**:
- **`IHealthChecker`** (`health/checker.py`) — the inbound port (`async get_health_status() -> HealthCheckResult`); `HealthController` takes a `Sequence[IHealthChecker]` and every adapter satisfies it structurally.
- **`IHealthGateway`** (`health/gateway.py`) — the outbound port (`async is_healthy() -> bool`), implemented by `gateway`'s `AppHealthGateway` and consumed by `HttpClientHealthCheck`.
- **`HealthTelemetry`** (`health/telemetry.py`) — records the last result per component into `health.check.status`, increments `health.check.failures`, and logs only WARN/INFO transitions; `HealthController` calls `record(...)`.
- **`ISourceAdapter`** (`observation/adapter.py`) — a platform adapter declares its `SourceDescriptor` and supplied `AttributeDefinition`s, then `read()`s a `SourceSnapshot` of variant-keyed `EntityObservation`s carrying typed `AttributeValue`s; `SourceReadError` is the domain failure.
- **`IObservationStore`** (`observation/store.py`) — the outbound port that ensures the source, attributes and coverage rows and records an `ObservationRecord`'s observation and current `entity_value` rows.
- **`RecordSourceSnapshot`** (`observation/recorder.py`) — reads an adapter outside the transaction, validates that every supplied value is in the adapter's declared coverage, then writes the whole snapshot in one `ITransactionTemplate.execute(...)`.
- **`request_context`** (`commons/request_context.py`) — the `ContextVar` carrier for `request.id` / `job.id`; the edge binds it and the outbound client propagates it.
- **Log bridge** (`commons/logging.py`) — structlog stays the API, stdlib is the chokepoint; the terminal processor splits event/attributes, and the redaction filter stamps `event.name` on plain framework logs.
- **`ITransactionTemplate`** (`configuration/transaction.py`) — lets a service compose several repository writes atomically without importing SQLAlchemy; implemented in `persistence`.
- **`IClock`** (`commons/time.py`) — the time seam; logic reads time from the injected clock, never `datetime.now()`, so tests can fix it.
- **Watch edit seam** — `WatchService` validates a `WatchDefinition` against the source/attribute catalog, appends a `watch_revision` on every create/edit, reconciles the watch-source subscriptions (retire removed, resume re-added) and owns pause/retire/resume; `next_daily_scan` is the pure 06:00 UTC clock.
- Domain models are frozen, slotted dataclasses (see `CODING_STANDARDS.md`); Pydantic belongs only to `httpapi/schema.py` and `application/settings.py`.

### `persistence/` — SQLAlchemy 2 async adapters
**Purpose**: implements the `usecase` ports against MySQL and owns the transaction olheidor and the declarative base.
**Files**: `src/olheidor/persistence/configuration/{base,database,transaction}.py`; `src/olheidor/persistence/observation/{entity,repository}.py`; `src/olheidor/persistence/watch/repository.py`; `src/olheidor/persistence/health/mysql_health_check.py`; `scripts/migrate.py`; `scripts/seed_acceptance.py`; `alembic/{env.py,versions/0001_baseline.py}`
**Seam(s)**:
- **Adapter seam** — `MySqlConnectionHealthCheck` is the worked example of a class satisfying `IHealthChecker`; `SqlAlchemyObservationStore` implements `IObservationStore`, upserting `entity`/`entity_value` and inserting each `observation`/`observation_value` inside the running transaction.
- **Transaction seam** — `SqlAlchemyTransactionTemplate` implements `ITransactionTemplate`; repositories call `current_session()` to get the session bound to the running transaction, and nested `execute(...)` calls join it.
- **Entity seam** — `configuration/base.py`'s `Base` is the declarative base; the observation store's 13 tables live in `observation/entity.py`, and `alembic/versions/0001_baseline.py` is their schema contract. Add entities under `persistence/<feature>/entity.py`, import each in `alembic/env.py`, then generate a revision with `uv run poe migrate:generate`.
- **Watch repository seam** — `persistence/watch/repository.py` holds `CatalogRepository`, `WatchRepository` (revision append + source reconciliation + pause/resume), `SubscriptionRepository` and `ScanRepository`, one adapter per `usecase/watch/gateway.py` port; all call `current_session()` inside the service's transaction.
- **Connection seam** — `configuration/database.py`'s `mysql_connect_args()` supplies the asyncmy `allow_public_key_retrieval` flag shared by the app, Alembic and `scripts/migrate.py`.
- **Migration seam** — `scripts/migrate.py` (`uv run poe migrate`) is the boot migration `deploy/entrypoint.sh` runs before the app serves; it upgrades head and stamps a pre-migration full schema at `0001_baseline`.

### `gateway/` — outbound HTTP
**Purpose**: adapters for external systems, over one shared `httpx.AsyncClient`.
**Files**: `src/olheidor/gateway/configuration/http_client.py`; `src/olheidor/gateway/health/{app_health_gateway,http_client_health_check}.py`; `src/olheidor/gateway/nuvemshop/adapter.py`
**Seam(s)**:
- **Client seam** — `configuration/http_client.py`'s `build_http_client()` produces the single `AsyncClient` the composition root injects everywhere, closes on shutdown, and adds an outbound `X-Request-ID` request hook.
- **Gateway seam** — `AppHealthGateway` implements `IHealthGateway` by calling the service's own `/health/internal`; `HttpClientHealthCheck` implements `IHealthChecker` on top of that port. A new integration adds the port in `usecase` and its adapter here. `HTTPXClientInstrumentor` supplies `http.client.request.duration` on this shared client.
- **Nuvemshop seam** — `NuvemshopAdapter` implements `ISourceAdapter`: it resolves the store's MCP endpoint from `/.well-known/ucp`, page-walks `search_catalog` reading `structuredContent` (never `content[0].text`), scopes entities to the collection pages the sitemap enumerates, makes one entity per variant id, maps each product to its collection page's `h1` category, carries `pagination.total_count` as the declared total, and declares only `price` and `category` in coverage.

### `httpapi/` — FastAPI edge
**Purpose**: the HTTP surface — controllers, the edge DTOs and the domain-exception handlers.
**Files**: `src/olheidor/httpapi/configuration/{server,telemetry}.py`; `src/olheidor/httpapi/controller/{base,health_controller,watch_controller}.py`; `src/olheidor/httpapi/schema.py`
**Seam(s)**:
- **Route seam** — `IController.router()` returns an `APIRouter`; `server.build_app` mounts every controller the composition root passes in, so adding an endpoint never edits the server wiring.
- **Request seam** — `server.RequestContextMiddleware` is added last (outermost): it validates/generates `X-Request-ID`, binds the `ContextVar`, echoes the response header, and owns the single 4xx WARN / 5xx ERROR boundary record. `configuration/telemetry.py` installs the FastAPI/ASGI instrumentation.
- **DTO seam** — Pydantic models in `schema.py` are the edge shape; in a generated project that also ships a frontend, a DTO change updates its `frontend/src/api/types.ts` in the same commit.
- **Error seam** — `server._install_exception_handlers` maps domain exceptions to the `{"code","detail"}` body and stamps `request.state.error_type`; a new domain exception is one handler branch there.
- **Watch edit endpoints** — `WatchController` exposes `/watches` CRUD, `/watches/{id}/{pause,resume}`, `/watches/{id}/revisions`, `/watch-revisions/{id}`, `/subscriptions` reads plus retire/resume, `/scans`, `/sources` and `/attributes`; `health_controller.py` and `watch_controller.py` both mount through the same `IController` seam.

### `application/` — composition root
**Purpose**: the one place that knows every concrete class — builds the object graph, telemetry, the FastAPI app and the settings.
**Files**: `src/olheidor/application/{settings,telemetry,container,boot}.py`
**Seam(s)**:
- **Telemetry seam** — `telemetry.build_telemetry(settings)` builds the resource, providers, views and exporters (or in-memory ones for `APP_ENV=test`), then `Telemetry.instrument_*` installs runtime/engine/client/app instrumentation and the pool series. `Telemetry.shutdown()` flushes on `Container.aclose()`.
- **Composition seam** — `Container.__init__` builds telemetry first, injects `HealthTelemetry`/`Meter`, then the engine, HTTP client, checkers, watch repositories/service and controllers; adding a checker or endpoint is writing the class and adding one line there.
- **Config seam** — `Settings` (pydantic-settings) reads `APP_ENV`, `HTTP_PORT`, `MYSQL__*`, `GATEWAYS__APP__HOST` and the three `telemetry.*` keys from the standard `OTEL_*` / `TELEMETRY_CONSOLE` names; nested env vars use `__` as the delimiter. `Settings.app_host` derives the self-health base URL from `HTTP_PORT` unless `GATEWAYS__APP__HOST` is set explicitly.
- **Entry seam** — `boot.py` exposes `app` (the uvicorn import target) and `main()`, which serves on `HTTP_PORT` with reload only in `dev` and `--no-access-log`; tests build their own `Container` with fakes and a `FixedClock`.

### `tests/` — the two test lanes
**Purpose**: unit specs (no Docker) and integration specs that boot the real app against a real MySQL.
**Files**: `tests/conftest.py`; `tests/fixtures.py`; `tests/payloads/nuvemshop/`; `tests/unit/{test_app_health_gateway,test_app_host,test_boot,test_telemetry,test_logging_bridge,test_health_telemetry,test_telemetry_http,test_nuvemshop_adapter,test_record_source_snapshot,test_observation_store_schema,test_entrypoint,test_watch_domain,test_watch_service}.py`; `tests/integration/conftest.py`; `tests/integration/{test_health,test_telemetry_db,test_migrations,test_nuvemshop_ingest,test_watches_http,test_seed_acceptance}.py`
**Seam(s)**: `tests/integration/conftest.py` starts MySQL through Testcontainers and drives the real app in-process over ASGI; unit specs construct fakes directly. The self-health base-URL derivation is pinned in `tests/unit/test_app_host.py`, and the module entrypoint's configured port and dev-only reload in `tests/unit/test_boot.py`. The telemetry contract is split by clause: `test_telemetry.py` (resource/config/runtime/pool), `test_logging_bridge.py` (record shape/correlation/redaction), `test_health_telemetry.py` (gauge/counter/transitions), and `test_telemetry_http.py` (ASGI boundary/catalog/buckets with a stub checker). `test_observation_store_schema.py` pins the 13-table/typed-value metadata contract without Docker, `test_entrypoint.py` pins migration-before-serve and the failed-migration abort, `test_watch_domain.py`/`test_watch_service.py` pin the daily clock, validation, revisions and pause/retire/resume, `test_watches_http.py` drives the edit surface over ASGI against MySQL, `test_seed_acceptance.py` proves the acceptance catalog fixture is idempotent, and `tests/integration/test_migrations.py` protects `Base.metadata` vs `alembic/versions`, rows-only new concerns and the boot migrate script. `tests/fixtures.py`'s `register_nuvemshop_store` serves the recorded Nuvemshop payloads to both `test_nuvemshop_adapter.py` (adapter parsing, UCP discovery, variant identity, collection category) and `test_nuvemshop_ingest.py` (real-MySQL entity/observation/entity_value/coverage rows). `tests/integration/test_telemetry_db.py` is DB-backed extra evidence. Put a shared builder next to `tests/conftest.py` rather than copying fixtures per spec. `uv run poe check` is the Docker-free fast gate; the integration lane runs against a real MySQL.

### Repo root — packaging, deploy, CI
**Purpose**: the toolchain, configuration and container story around the package.
**Files**: `pyproject.toml`; `Dockerfile`, `docker-compose.yml`, `.env.example`; `alembic.ini`; `docs/runbooks/acceptance.md`; `docs/acceptance/fixtures/seed.sql`; `.pre-commit-config.yaml`; `.github/workflows/ci.yml` (the publish workflow and root image live at the project root, composed by creation, not in the lane)
**Seam(s)**: `pyproject.toml` carries every tool's config and the `poe` task graph — `poe check` (lint, format-check, typecheck, contracts, unit tests) is the verification ladder's fast rung, and its `import-linter` contracts are the layer gate. `docker-compose.yml` provides the MySQL dependency for local dev, with no schema seed mounted; `alembic.ini` + `alembic/` hold the versioned schema and `scripts/migrate.py` applies it. `scripts/seed_acceptance.py` applies the committed `docs/acceptance/fixtures/seed.sql` catalog (sources and attributes) for the acceptance run only; the runbook is `docs/runbooks/acceptance.md`. `Dockerfile` is the creation-only backend build-stage fragment (uv resolves the venv) that a project's root image composes and creation keeps out of the lane. `.pre-commit-config.yaml` runs the branch guard plus the unit lane.

## Entry points

- `src/olheidor/application/boot.py` — the process: `app` is what uvicorn imports, `main()` runs uvicorn on `HTTP_PORT`; both build the `Container`.
- `src/olheidor/httpapi/configuration/server.py` — `build_app` mounts the controllers and installs the exception handlers.
- `tests/integration/conftest.py` — the integration lane's entry: Testcontainers MySQL plus the real app over ASGI.
- `scripts/migrate.py` — the boot migration command `deploy/entrypoint.sh` runs before the app serves.
- `Dockerfile` + `docker-compose.yml` — the container story: the `Dockerfile` is the creation-only backend build-stage fragment (the resolved venv) that a project's root image composes, and `docker-compose.yml` provides the MySQL sidecar for local runs.
