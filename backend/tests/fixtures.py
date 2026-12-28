"""Shared test builders — one stub checker and one metric/log reader per shape."""

from __future__ import annotations

import asyncio
import decimal
import json
import pathlib
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
import werkzeug
from opentelemetry.sdk._logs import ReadableLogRecord
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from olheidor.application.settings import Settings
from olheidor.application.telemetry import Telemetry
from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.health.checker import HealthCheckResult
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.observation import model as observation_model

BIXO_SOURCE = observation_model.SourceDescriptor(slug="bixo", name="Bixo Café", platform="nuvemshop")
MUFFATO_SOURCE = observation_model.SourceDescriptor(slug="muffato", name="Muffato", platform="vtex")
FESTVAL_SOURCE = observation_model.SourceDescriptor(slug="festval", name="Festval", platform="vtex")
HITS_AT = datetime(2026, 12, 28, 6, 0, tzinfo=UTC)


def money_value(amount: str) -> observation_model.TypedValue:
    return observation_model.TypedValue(money=decimal.Decimal(amount))


def naive_time(instant: datetime) -> datetime:
    return instant.astimezone(UTC).replace(tzinfo=None)


def observation_snapshot(
    observation_id: int,
    values: Mapping[str, observation_model.TypedValue],
    *,
    is_suspect: bool = False,
) -> hits_model.ObservationSnapshot:
    return hits_model.ObservationSnapshot(
        id=observation_id,
        observed_at=HITS_AT,
        is_suspect=is_suspect,
        values=dict(values),
    )


async def query_rows(
    container: Any,
    query: str,
    params: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    async with container.engine.connect() as conn:
        result = await conn.execute(sa.text(query), params or {})
        return [dict(row) for row in result.mappings()]


OBSERVATION_STORE_TABLES = frozenset(
    {
        "source",
        "attribute",
        "coverage",
        "entity",
        "entity_value",
        "observation",
        "observation_value",
        "watch",
        "watch_revision",
        "criterion",
        "trigger",
        "subscription",
        "scan",
        "briefing_error",
    }
)
TYPED_VALUE_COLUMNS = frozenset({"money_value", "area_value", "integer_value", "text_value", "enum_value"})


class StubHealthChecker:
    def __init__(self, service_name: str = "app-health", *, is_healthy: bool = True) -> None:
        self._service_name = service_name
        self._is_healthy = is_healthy

    async def get_health_status(self) -> HealthCheckResult:
        return HealthCheckResult(
            service_name=self._service_name,
            is_healthy=self._is_healthy,
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        )


def build_test_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, app_env="test", **overrides)  # type: ignore[arg-type]


def log_records(telemetry: Telemetry) -> list[ReadableLogRecord]:
    exporter = telemetry.log_exporter
    assert isinstance(exporter, InMemoryLogRecordExporter)
    return list(exporter.get_finished_logs())


def new_log_records(telemetry: Telemetry, start: int) -> list[ReadableLogRecord]:
    return log_records(telemetry)[start:]


def metrics_by_name(telemetry: Telemetry) -> dict[str, Any]:
    reader = telemetry.metric_reader
    assert isinstance(reader, InMemoryMetricReader)
    data = reader.get_metrics_data()
    return {
        metric.name: metric
        for resource_metric in data.resource_metrics
        for scope_metric in resource_metric.scope_metrics
        for metric in scope_metric.metrics
    }


def metric_names(telemetry: Telemetry) -> set[str]:
    return set(metrics_by_name(telemetry))


def metric(telemetry: Telemetry, name: str) -> Any:
    metrics = metrics_by_name(telemetry)
    assert name in metrics, f"metric {name} not exported"
    return metrics[name]


_NUVEMSHOP_PAYLOADS = pathlib.Path(__file__).parent / "payloads" / "nuvemshop"
_VTEX_PAYLOADS = pathlib.Path(__file__).parent / "payloads" / "vtex"


def _nuvemshop_payload(name: str, base_url: str) -> str:
    text = (_NUVEMSHOP_PAYLOADS / name).read_text(encoding="utf-8")
    return text.replace("__BASE_URL__", base_url)


def _vtex_payload(name: str, base_url: str) -> str:
    text = (_VTEX_PAYLOADS / name).read_text(encoding="utf-8")
    return text.replace("__BASE_URL__", base_url)


def register_vtex_store(httpserver: Any, *, slug: str, payload: str) -> str:
    """Serve a recorded VTEX catalog under `/<slug>`; returns the store's base URL."""
    base_url = httpserver.url_for(f"/{slug}").rstrip("/")
    products = json.loads(_vtex_payload(payload, base_url))
    page_size = 50

    def search_handler(request: werkzeug.Request) -> werkzeug.Response:
        start = int(request.args.get("_from", "0"))
        page = products[start : start + page_size]
        resources = f"{start}-{start + len(page) - 1}/{len(products)}" if page else f"0--1/{len(products)}"
        return werkzeug.Response(
            json.dumps(page),
            status=206,
            content_type="application/json",
            headers={"resources": resources},
        )

    httpserver.expect_request(
        f"/{slug}/api/catalog_system/pub/products/search",
        method="GET",
    ).respond_with_handler(search_handler)
    return base_url


def register_nuvemshop_store(httpserver: Any) -> str:
    """Serve the recorded Bixo Nuvemshop store; returns its base URL."""
    base_url = httpserver.url_for("/").rstrip("/")
    well_known = json.loads(_nuvemshop_payload("well_known_ucp.json", base_url))
    page_one = json.loads(_nuvemshop_payload("search_page_1.json", base_url))
    page_two = json.loads(_nuvemshop_payload("search_page_2.json", base_url))

    def mcp_handler(request: werkzeug.Request) -> werkzeug.Response:
        body = request.get_json(force=True)
        pagination = body["params"]["arguments"]["catalog"]["pagination"]
        payload = page_two if pagination.get("cursor") == "cursor-2" else page_one
        return werkzeug.Response(
            json.dumps(payload),
            status=200,
            content_type="application/json",
        )

    httpserver.expect_request("/.well-known/ucp", method="GET").respond_with_json(well_known)
    httpserver.expect_request("/ucp/mcp", method="POST").respond_with_handler(mcp_handler)
    httpserver.expect_request("/sitemap.xml", method="GET").respond_with_data(
        _nuvemshop_payload("sitemap.xml", base_url),
        content_type="application/xml",
    )
    httpserver.expect_request("/cafes-especiais/", method="GET").respond_with_data(
        _nuvemshop_payload("collections/cafes-especiais.html", base_url),
        content_type="text/html; charset=utf-8",
    )
    httpserver.expect_request("/contato/", method="GET").respond_with_data(
        _nuvemshop_payload("pages/contato.html", base_url),
        content_type="text/html; charset=utf-8",
    )
    return base_url


class MutableClock:
    def __init__(self, instant: datetime) -> None:
        self.instant = instant

    def now(self) -> datetime:
        return self.instant


class StubSourceAdapter:
    def __init__(
        self,
        descriptor: observation_model.SourceDescriptor,
        *,
        entities: int = 2,
        declared_total: int | None = 2,
        error: Exception | None = None,
        delay: float = 0.0,
    ) -> None:
        self._descriptor = descriptor
        self._entities = entities
        self._declared_total = declared_total
        self._error = error
        self._delay = delay
        self.read_calls = 0

    @property
    def descriptor(self) -> observation_model.SourceDescriptor:
        return self._descriptor

    @property
    def attributes(self) -> tuple[observation_model.AttributeDefinition, ...]:
        return (observation_model.AttributeDefinition("price", "Price", observation_model.ValueType.MONEY, "BRL"),)

    async def read(self) -> observation_model.SourceSnapshot:
        self.read_calls += 1
        if self._delay:
            await asyncio.sleep(self._delay)
        if self._error is not None:
            raise self._error
        return observation_model.SourceSnapshot(
            entities=tuple(
                observation_model.EntityObservation(
                    source_entity_id=f"entity-{index}",
                    url=f"https://{self._descriptor.slug}.example/{index}",
                    title=f"Item {index}",
                    values=(
                        observation_model.AttributeValue(
                            "price",
                            observation_model.TypedValue(money=decimal.Decimal("10.00")),
                        ),
                    ),
                )
                for index in range(self._entities)
            ),
            declared_total=self._declared_total,
        )


class StubSourceAdapterResolver:
    def __init__(self, adapters: Mapping[str, StubSourceAdapter]) -> None:
        self.adapters = adapters
        self.resolve_calls: list[str] = []

    def resolve(self, source: observation_model.SourceDescriptor) -> StubSourceAdapter:
        self.resolve_calls.append(source.slug)
        return self.adapters[source.slug]


class StubBriefingGateway:
    def __init__(self) -> None:
        self.sent: list[tuple[briefing_model.Briefing, datetime]] = []

    async def send(self, briefing: briefing_model.Briefing, *, sent_at: datetime) -> None:
        self.sent.append((briefing, sent_at))
