"""Composition root — the hand-written replacement for Spring's component scan.

This is the ONE place that knows every concrete class. It builds the object
graph once at startup, builds telemetry first, injects the meter and applies
the instrumentation, and exposes:

* `health_checkers` — every `IHealthChecker` implementation (like `Set<HealthChecker>`)
* `controllers`     — every `IController` implementation (like `Set<ControllerTemplate>`)
* `app`             — the wired FastAPI application

Tests build their own `Container` with fakes / a `FixedClock` and never touch
global state.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from olheidor.application.settings import Settings
from olheidor.application.telemetry import Telemetry, build_telemetry
from olheidor.gateway.chameidor import tasks as chameidor_tasks
from olheidor.gateway.configuration.http_client import build_http_client
from olheidor.gateway.health.app_health_gateway import AppHealthGateway
from olheidor.gateway.health.http_client_health_check import HttpClientHealthCheck
from olheidor.gateway.hermes import briefing_gateway as hermes_briefing_gateway
from olheidor.gateway.sources import registry as source_registry
from olheidor.httpapi.configuration.server import build_app, install_request_context_middleware
from olheidor.httpapi.controller import sweep_controller
from olheidor.httpapi.controller.base import IController
from olheidor.httpapi.controller.health_controller import HealthController
from olheidor.httpapi.controller.watch_controller import WatchController
from olheidor.persistence.briefing import repository as briefing_repository
from olheidor.persistence.configuration.database import build_engine, build_session_factory
from olheidor.persistence.configuration.transaction import SqlAlchemyTransactionTemplate
from olheidor.persistence.health.mysql_health_check import MySqlConnectionHealthCheck
from olheidor.persistence.hits import repository as hits_repository
from olheidor.persistence.observation import repository as observation_repository
from olheidor.persistence.sweep import repository as sweep_repository
from olheidor.persistence.watch import repository as watch_repository
from olheidor.usecase.briefing import gateway as briefing_gateway_port
from olheidor.usecase.briefing import service as briefing_service
from olheidor.usecase.commons.logging import get_logger
from olheidor.usecase.commons.time import IClock, SystemClock
from olheidor.usecase.health.checker import IHealthChecker
from olheidor.usecase.health.telemetry import HealthTelemetry
from olheidor.usecase.hits import service as hits_service
from olheidor.usecase.observation import recorder as observation_recorder
from olheidor.usecase.sweep import gateway as sweep_gateway
from olheidor.usecase.sweep import registration as sweep_registration
from olheidor.usecase.sweep import service as sweep_service
from olheidor.usecase.watch.service import WatchService

_log = get_logger(__name__)


class Container:
    def __init__(
        self,
        settings: Settings,
        *,
        clock: IClock | None = None,
        telemetry: Telemetry | None = None,
        health_checkers: Sequence[IHealthChecker] | None = None,
        source_adapters: sweep_gateway.ISourceAdapterResolver | None = None,
        briefing_gateway: briefing_gateway_port.IBriefingGateway | None = None,
    ) -> None:
        self.settings = settings
        self.clock: IClock = clock or SystemClock()
        self.telemetry: Telemetry = telemetry or build_telemetry(settings)

        # --- infrastructure singletons -------------------------------------
        self.engine: AsyncEngine = build_engine(settings.mysql.url)
        self.telemetry.instrument_engine(self.engine)
        self._session_factory = build_session_factory(self.engine)
        self.transaction_template = SqlAlchemyTransactionTemplate(self._session_factory)
        self.http_client: httpx.AsyncClient = build_http_client()
        self.telemetry.instrument_http_client()

        # --- health slice ------------------------------------------------
        self.health_telemetry = HealthTelemetry(self.telemetry.meter)
        if health_checkers is None:
            self._app_health_gateway = AppHealthGateway(self.http_client, settings.app_host)
            self.health_checkers: list[IHealthChecker] = [
                MySqlConnectionHealthCheck(self.engine, self.clock),
                HttpClientHealthCheck(self._app_health_gateway, self.clock),
            ]
        else:
            self.health_checkers = list(health_checkers)

        # --- watch edit surface ----------------------------------------
        self.watch_service = WatchService(
            watches=watch_repository.WatchRepository(),
            subscriptions=watch_repository.SubscriptionRepository(),
            scans=watch_repository.ScanRepository(),
            catalog=watch_repository.CatalogRepository(),
            transactions=self.transaction_template,
            clock=self.clock,
        )

        # --- sweep -----------------------------------------------------
        if source_adapters is not None:
            self.source_adapters: sweep_gateway.ISourceAdapterResolver = source_adapters
        else:
            self.source_adapters = source_registry.build_source_adapters(
                self.http_client,
                settings.sources.base_urls,
            )
        self.hit_evaluator = hits_service.EvaluateScanHits(
            repository=hits_repository.SqlAlchemyHitRepository(),
            transactions=self.transaction_template,
        )
        self.briefing_gateway: briefing_gateway_port.IBriefingGateway = (
            briefing_gateway
            if briefing_gateway is not None
            else hermes_briefing_gateway.HermesBriefingGateway(
                self.http_client,
                url=settings.gateways.hermes.url,
                secret=settings.briefing_webhook_secret,
            )
        )
        self.briefing_delivery = briefing_service.DeliverBriefings(
            gateway=self.briefing_gateway,
            errors=briefing_repository.SqlAlchemyBriefingErrorRepository(),
            transactions=self.transaction_template,
            clock=self.clock,
        )
        self.sweep_service = sweep_service.SweepService(
            repository=sweep_repository.SqlAlchemySweepRepository(),
            adapters=self.source_adapters,
            recorder=observation_recorder.RecordSourceSnapshot(
                observation_repository.SqlAlchemyObservationStore(),
                self.transaction_template,
                self.clock,
            ),
            hit_evaluator=self.hit_evaluator,
            briefing_delivery=self.briefing_delivery,
            transactions=self.transaction_template,
            clock=self.clock,
        )
        self.chameidor_tasks = chameidor_tasks.ChameidorTaskGateway(
            self.http_client,
            base_url=settings.gateways.chameidor.host,
            token=settings.gateways.chameidor.token,
        )
        self.ensure_sweep_task = sweep_registration.EnsureSweepTask(
            self.chameidor_tasks,
            host=settings.chameidor_callback_host,
        )

        # --- http layer ------------------------------------------------
        self.controllers: list[IController] = [
            HealthController(self.health_checkers, self.health_telemetry),
            WatchController(self.watch_service),
            sweep_controller.SweepController(self.sweep_service, callback_token=settings.sweep_callback_token),
        ]

        @asynccontextmanager
        async def lifespan(_: FastAPI) -> AsyncIterator[None]:
            await self._register_sweep_task()
            yield
            await self.aclose()

        self.app = build_app(self.controllers, lifespan=lifespan)
        self.telemetry.instrument_app(self.app)
        install_request_context_middleware(self.app)
        self.telemetry.instrument_runtime()

    async def _register_sweep_task(self) -> None:
        if not self.settings.gateways.chameidor.token:
            _log.warning("sweep.task_registration_skipped", reason="token_not_configured")
            return
        try:
            await self.ensure_sweep_task.ensure()
        except Exception as error:
            _log.warning("sweep.task_registration_failed", **{"error.type": type(error).__name__})

    async def aclose(self) -> None:
        await self.http_client.aclose()
        await self.engine.dispose()
        await self.telemetry.async_shutdown()
