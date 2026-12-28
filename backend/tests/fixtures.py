"""Shared test builders — one stub checker and one metric/log reader per shape."""

from __future__ import annotations

import asyncio
import decimal
import json
import pathlib
import re
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
import werkzeug
from opentelemetry.sdk._logs import ReadableLogRecord
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from olheidor.application.settings import Settings
from olheidor.application.telemetry import Telemetry
from olheidor.gateway.configuration import http_client
from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.health.checker import HealthCheckResult
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.watch import model as watch_model

BIXO_SOURCE = observation_model.SourceDescriptor(slug="bixo", name="Bixo Café", platform="nuvemshop")
MUFFATO_SOURCE = observation_model.SourceDescriptor(slug="muffato", name="Muffato", platform="vtex")
FESTVAL_SOURCE = observation_model.SourceDescriptor(slug="festval", name="Festval", platform="vtex")
UNA_SOURCE = observation_model.SourceDescriptor(slug="una", name="UNA", platform="pipeimob")
CHAVES_SOURCE = observation_model.SourceDescriptor(
    slug="chavesnamao",
    name="Chaves na Mão",
    platform="chavesnamao",
)
HITS_AT = datetime(2026, 12, 28, 6, 0, tzinfo=UTC)


def money_value(amount: str) -> observation_model.TypedValue:
    return observation_model.TypedValue(money=decimal.Decimal(amount))


def naive_time(instant: datetime) -> datetime:
    return instant.astimezone(UTC).replace(tzinfo=None)


def apartment_criteria(
    *,
    neighbourhood: str = "Água Verde",
    price_min: str | None = None,
    price_max: str | None = None,
    area_min: str | None = None,
    area_max: str | None = None,
    rooms: int | None = None,
) -> tuple[watch_model.Criterion, ...]:
    criteria = [watch_model.Criterion(attribute="neighbourhood", operator="eq", value=neighbourhood)]
    if price_min is not None:
        criteria.append(watch_model.Criterion(attribute="price", operator="gte", value=decimal.Decimal(price_min)))
    if price_max is not None:
        criteria.append(watch_model.Criterion(attribute="price", operator="lte", value=decimal.Decimal(price_max)))
    if area_min is not None:
        criteria.append(watch_model.Criterion(attribute="area", operator="gte", value=decimal.Decimal(area_min)))
    if area_max is not None:
        criteria.append(watch_model.Criterion(attribute="area", operator="lte", value=decimal.Decimal(area_max)))
    if rooms is not None:
        criteria.append(watch_model.Criterion(attribute="rooms", operator="eq", value=rooms))
    return tuple(criteria)


def listing_values(snapshot: observation_model.SourceSnapshot) -> dict[str, dict[str, object]]:
    return {
        entity.source_entity_id: {
            value.attribute_code: next(
                field
                for field in (value.value.money, value.value.area, value.value.integer, value.value.enum)
                if field is not None
            )
            for value in entity.values
        }
        for entity in snapshot.entities
    }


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


_PAYLOADS = pathlib.Path(__file__).parent / "payloads"


def _payload(platform: str, name: str, base_url: str) -> str:
    text = (_PAYLOADS / platform / name).read_text(encoding="utf-8")
    return text.replace("__BASE_URL__", base_url)


def _shop_base_url(httpserver: Any, prefix: str) -> str:
    return httpserver.url_for(prefix or "/").rstrip("/")


def _shop_route(prefix: str, path: str) -> str:
    return f"{prefix}{path}"


def register_vtex_store(httpserver: Any, *, slug: str, payload: str) -> str:
    """Serve a recorded VTEX catalog under `/<slug>`; returns the store's base URL."""
    prefix = f"/{slug}"
    base_url = _shop_base_url(httpserver, prefix)
    products = json.loads(_payload("vtex", payload, base_url))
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
        _shop_route(prefix, "/api/catalog_system/pub/products/search"),
        method="GET",
    ).respond_with_handler(search_handler)
    return base_url


def register_nuvemshop_store(
    httpserver: Any,
    *,
    gone_pages: tuple[str, ...] = (),
    gone_status: int = 404,
) -> str:
    """Serve the recorded Bixo Nuvemshop store; returns its base URL.

    ``gone_pages`` are sitemap paths that answer ``gone_status``, as a live store's stale sitemap does.
    """
    base_url = _shop_base_url(httpserver, "")
    well_known = json.loads(_payload("nuvemshop", "well_known_ucp.json", base_url))
    page_one = json.loads(_payload("nuvemshop", "search_page_1.json", base_url))
    page_two = json.loads(_payload("nuvemshop", "search_page_2.json", base_url))
    sitemap = _payload("nuvemshop", "sitemap.xml", base_url)
    extra_locs = "".join(f"<url><loc>{base_url}{path}</loc></url>" for path in gone_pages)
    sitemap = sitemap.replace("</urlset>", f"{extra_locs}</urlset>")
    for path in gone_pages:
        httpserver.expect_request(path, method="GET").respond_with_data("gone", status=gone_status)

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
        sitemap,
        content_type="application/xml",
    )
    httpserver.expect_request("/cafes-especiais/", method="GET").respond_with_data(
        _payload("nuvemshop", "collections/cafes-especiais.html", base_url),
        content_type="text/html; charset=utf-8",
    )
    httpserver.expect_request("/contato/", method="GET").respond_with_data(
        _payload("nuvemshop", "pages/contato.html", base_url),
        content_type="text/html; charset=utf-8",
    )
    return base_url


def register_shopify_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded Shopify store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    page_one = json.loads(_payload("shopify", "products_page_1.json", base_url))
    page_two = json.loads(_payload("shopify", "products_page_2.json", base_url))

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        page = request.args.get("page", "1")
        payload = page_one if page == "1" else page_two if page == "2" else {"products": []}
        return werkzeug.Response(json.dumps(payload), status=200, content_type="application/json")

    httpserver.expect_request(_shop_route(prefix, "/products.json"), method="GET").respond_with_handler(handler)
    return base_url


def register_woocommerce_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded WooCommerce store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    page_one = json.loads(_payload("woocommerce", "products_page_1.json", base_url))

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        page = request.args.get("page", "1")
        payload = page_one if page == "1" else []
        return werkzeug.Response(
            json.dumps(payload),
            status=200,
            content_type="application/json",
            headers={"X-WP-Total": "2", "X-WP-TotalPages": "1"},
        )

    httpserver.expect_request(
        _shop_route(prefix, "/wp-json/wc/store/v1/products"),
        method="GET",
    ).respond_with_handler(handler)
    return base_url


def _register_page(httpserver: Any, route: str, payload: str, content_type: str) -> None:
    httpserver.expect_request(route, method="GET").respond_with_data(payload, content_type=content_type)


def register_loja_integrada_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded Loja Integrada store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    _register_page(
        httpserver,
        _shop_route(prefix, "/sitemap/product-1.xml"),
        _payload("loja_integrada", "sitemap_product_1.xml", base_url),
        "application/xml",
    )
    _register_page(
        httpserver,
        _shop_route(prefix, "/produto/12345/dora-cafe-especial"),
        _payload("loja_integrada", "product.html", base_url),
        "text/html; charset=utf-8",
    )
    return base_url


def register_tray_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded Tray store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    _register_page(
        httpserver,
        _shop_route(prefix, "/sitemap.xml"),
        _payload("tray", "sitemap.xml", base_url),
        "application/xml",
    )
    _register_page(
        httpserver,
        _shop_route(prefix, "/produto/67890/fuzz-cafe-especial"),
        _payload("tray", "product.html", base_url),
        "text/html; charset=utf-8",
    )
    return base_url


def register_wix_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded Wix store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    _register_page(
        httpserver,
        _shop_route(prefix, "/sitemap.xml"),
        _payload("wix", "sitemap.xml", base_url),
        "application/xml",
    )
    _register_page(
        httpserver,
        _shop_route(prefix, "/product-page/certo-cafe-especial"),
        _payload("wix", "product.html", base_url),
        "text/html; charset=utf-8",
    )
    return base_url


def register_manifesto_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded Manifesto store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    _register_page(
        httpserver,
        _shop_route(prefix, "/sitemap.xml"),
        _payload("manifesto", "sitemap.xml", base_url),
        "application/xml",
    )
    _register_page(
        httpserver,
        _shop_route(prefix, "/produto/manifesto-cafe-especial"),
        _payload("manifesto", "product.html", base_url),
        "text/html; charset=utf-8",
    )
    return base_url


def register_veroo_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded Veroo store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    _register_page(
        httpserver,
        _shop_route(prefix, "/loja/cafes"),
        _payload("veroo", "listing.html", base_url),
        "text/html; charset=utf-8",
    )
    _register_page(
        httpserver,
        _shop_route(prefix, "/loja/cafes/veroo-cafe-especial"),
        _payload("veroo", "product.html", base_url),
        "text/html; charset=utf-8",
    )
    return base_url


def register_coffeejoy_store(httpserver: Any, *, prefix: str = "") -> str:
    """Serve the recorded coffee&joy store; returns its base URL."""
    base_url = _shop_base_url(httpserver, prefix)
    _register_page(
        httpserver,
        _shop_route(prefix, "/store/categorias/cafes"),
        _payload("coffeejoy", "listing.html", base_url),
        "text/html; charset=utf-8",
    )
    _register_page(
        httpserver,
        _shop_route(prefix, "/store/categorias/cafes/coffeejoy-cafe-especial"),
        _payload("coffeejoy", "product.html", base_url),
        "text/html; charset=utf-8",
    )
    return base_url


def snapshot_values(snapshot: observation_model.SourceSnapshot) -> dict[str, dict[str, object]]:
    """Map each entity id to its attribute code → scalar value."""
    return {
        entity.source_entity_id: {
            value.attribute_code: next(field for field in (value.value.money, value.value.enum) if field is not None)
            for value in entity.values
        }
        for entity in snapshot.entities
    }


async def read_adapter_snapshot(
    adapter_class: Callable[..., Any],
    *,
    httpserver: Any,
    register_store: Callable[..., str],
    store: observation_model.SourceDescriptor,
) -> tuple[Any, observation_model.SourceSnapshot]:
    """Build an adapter against a registered fixture store and read it once."""
    base_url = register_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = adapter_class(client, store=store, base_url=base_url)
        return adapter, await adapter.read()


_PIPEIMOB_PAYLOADS = pathlib.Path(__file__).parent / "payloads" / "pipeimob"
_CHAVES_PAYLOADS = pathlib.Path(__file__).parent / "payloads" / "chavesnamao"


def _paged_portal(
    httpserver: Any,
    *,
    path: str,
    payload_dir: pathlib.Path,
    page_param: str,
    pattern: str,
    pages: dict[int, str | None] | None = None,
    requests: list[dict[str, object]] | None = None,
) -> str:
    def handler(request: werkzeug.Request) -> werkzeug.Response:
        page = int(request.args.get(page_param, "1"))
        if requests is not None:
            requests.append(
                {
                    "path": request.path,
                    "query": dict(request.args),
                    "user_agent": request.headers.get("User-Agent", ""),
                }
            )
        html = pages.get(page) if pages is not None else _read_page(payload_dir, page)
        if html is None:
            return werkzeug.Response("not found", status=404, content_type="text/plain")
        return werkzeug.Response(html, status=200, content_type="text/html; charset=utf-8")

    httpserver.expect_request(re.compile(pattern), method="GET").respond_with_handler(handler)
    return httpserver.url_for(path).rstrip("/")


def _read_page(payload_dir: pathlib.Path, page: int) -> str | None:
    candidate = payload_dir / f"page_{page}.html"
    if not candidate.exists():
        return None
    return candidate.read_text(encoding="utf-8")


def register_pipeimob_portal(
    httpserver: Any,
    *,
    pages: dict[int, str | None] | None = None,
    requests: list[dict[str, object]] | None = None,
) -> str:
    """Serve the recorded UNA/PipeImob result pages; returns the search base URL."""
    return _paged_portal(
        httpserver,
        path="/venda/todos/curitiba",
        payload_dir=_PIPEIMOB_PAYLOADS,
        page_param="pagina",
        pattern=r"^/venda/todos/curitiba(?:/.*)?$",
        pages=pages,
        requests=requests,
    )


def register_chavesnamao_portal(
    httpserver: Any,
    *,
    pages: dict[int, str | None] | None = None,
    requests: list[dict[str, object]] | None = None,
) -> str:
    """Serve the recorded Chaves na Mão result pages; returns the search base URL."""
    return _paged_portal(
        httpserver,
        path="/apartamentos-a-venda/pr-curitiba",
        payload_dir=_CHAVES_PAYLOADS,
        page_param="pg",
        pattern=r"^/apartamentos-a-venda/pr-curitiba(?:/.*)?$",
        pages=pages,
        requests=requests,
    )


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

    @property
    def read_path(self) -> str:
        return "/stub"

    async def read(self, criteria: object = ()) -> observation_model.SourceSnapshot:
        del criteria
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
