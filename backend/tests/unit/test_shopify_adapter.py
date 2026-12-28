from __future__ import annotations

import decimal
import json

import httpx
import pytest
import pytest_httpserver
import werkzeug

from olheidor.gateway.configuration import http_client
from olheidor.gateway.shopify import adapter as shopify_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from tests import fixtures

PROSPERIUM = model.SourceDescriptor(slug="prosperium", name="Prosperium", platform="shopify")


async def test_declares_price_list_price_and_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_shopify_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = shopify_adapter.ShopifyAdapter(client, store=PROSPERIUM, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price", "list_price"}
    assert attributes["price"].value_type is model.ValueType.MONEY
    assert attributes["price"].unit == "BRL"
    assert attributes["list_price"].value_type is model.ValueType.MONEY
    assert attributes["list_price"].unit == "BRL"
    assert adapter.read_path == "/products.json"
    assert adapter.descriptor == PROSPERIUM


async def test_reads_every_page_and_one_entity_per_variant(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    _, snapshot = await fixtures.read_adapter_snapshot(
        shopify_adapter.ShopifyAdapter,
        httpserver=httpserver,
        register_store=fixtures.register_shopify_store,
        store=PROSPERIUM,
    )

    assert [entity.source_entity_id for entity in snapshot.entities] == ["8001", "8002", "8003"]
    assert snapshot.declared_total is None
    assert snapshot.entities[0].url.endswith("/products/prosa-cafe-especial")
    assert snapshot.entities[0].title == "Prosa Café Especial — 250g"
    assert snapshot.entities[2].title == "Prosa Tradicional"


async def test_records_compare_at_price_as_list_price_only_when_higher(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    _, snapshot = await fixtures.read_adapter_snapshot(
        shopify_adapter.ShopifyAdapter,
        httpserver=httpserver,
        register_store=fixtures.register_shopify_store,
        store=PROSPERIUM,
    )

    assert fixtures.snapshot_values(snapshot) == {
        "8001": {
            "price": decimal.Decimal("68.90"),
            "list_price": decimal.Decimal("84.90"),
        },
        "8002": {"price": decimal.Decimal("189.90")},
        "8003": {"price": decimal.Decimal("39.90")},
    }


async def test_raises_source_read_error_on_a_variant_without_a_price(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/").rstrip("/")

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        page = request.args.get("page", "1")
        payload = (
            {"products": [{"id": 1, "title": "Bad", "handle": "bad", "variants": [{"id": 2, "title": "x"}]}]}
            if page == "1"
            else {"products": []}
        )
        return werkzeug.Response(json.dumps(payload), status=200, content_type="application/json")

    httpserver.expect_request("/products.json", method="GET").respond_with_handler(handler)
    async with httpx.AsyncClient(base_url=base_url) as client:
        adapter = shopify_adapter.ShopifyAdapter(client, store=PROSPERIUM, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError, match="price"):
            await adapter.read()
