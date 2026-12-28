from __future__ import annotations

import decimal
import json

import httpx
import pytest
import pytest_httpserver
import werkzeug

from olheidor.gateway.configuration import http_client
from olheidor.gateway.woocommerce import adapter as woocommerce_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from tests import fixtures

UNIQUE = model.SourceDescriptor(slug="unique", name="Unique", platform="woocommerce")


async def test_declares_price_list_price_and_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_woocommerce_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = woocommerce_adapter.WooCommerceAdapter(client, store=UNIQUE, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price", "list_price"}
    assert attributes["price"].unit == "BRL"
    assert attributes["list_price"].unit == "BRL"
    assert adapter.read_path == "/wp-json/wc/store/v1/products"
    assert adapter.descriptor == UNIQUE


async def test_reads_the_store_api_and_records_the_declared_list_price_on_sale(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    _, snapshot = await fixtures.read_adapter_snapshot(
        woocommerce_adapter.WooCommerceAdapter,
        httpserver=httpserver,
        register_store=fixtures.register_woocommerce_store,
        store=UNIQUE,
    )

    assert [entity.source_entity_id for entity in snapshot.entities] == ["9001", "9002"]
    assert snapshot.declared_total == 2
    assert snapshot.entities[0].url.endswith("/product/unique-bourbon")
    assert snapshot.entities[0].title == "Unique Bourbon"
    assert fixtures.snapshot_values(snapshot) == {
        "9001": {
            "price": decimal.Decimal("39.90"),
            "list_price": decimal.Decimal("45.90"),
        },
        "9002": {
            "price": decimal.Decimal("68.90"),
        },
    }


async def test_raises_source_read_error_when_the_currency_is_not_brl(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/").rstrip("/")
    payload = [
        {
            "id": 1,
            "name": "Wrong currency",
            "permalink": f"{base_url}/product/wrong",
            "prices": {
                "price": "1000",
                "regular_price": "1000",
                "currency_code": "USD",
                "currency_minor_unit": 2,
            },
            "on_sale": False,
            "categories": [],
        }
    ]

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        products = payload if request.args.get("page", "1") == "1" else []
        return werkzeug.Response(
            json.dumps(products),
            status=200,
            content_type="application/json",
            headers={"X-WP-Total": "1", "X-WP-TotalPages": "1"},
        )

    httpserver.expect_request("/wp-json/wc/store/v1/products", method="GET").respond_with_handler(handler)
    async with httpx.AsyncClient(base_url=base_url) as client:
        adapter = woocommerce_adapter.WooCommerceAdapter(client, store=UNIQUE, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError, match="BRL"):
            await adapter.read()
