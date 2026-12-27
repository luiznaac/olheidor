"""Shared test builders — one stub checker and one metric/log reader per shape."""

from __future__ import annotations

import json
import pathlib
from datetime import UTC, datetime
from typing import Any

import werkzeug
from opentelemetry.sdk._logs import ReadableLogRecord
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from olheidor.application.settings import Settings
from olheidor.application.telemetry import Telemetry
from olheidor.usecase.health.checker import HealthCheckResult
from olheidor.usecase.observation import model as observation_model

BIXO_SOURCE = observation_model.SourceDescriptor(slug="bixo", name="Bixo Café", platform="nuvemshop")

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


def _nuvemshop_payload(name: str, base_url: str) -> str:
    text = (_NUVEMSHOP_PAYLOADS / name).read_text(encoding="utf-8")
    return text.replace("__BASE_URL__", base_url)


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
