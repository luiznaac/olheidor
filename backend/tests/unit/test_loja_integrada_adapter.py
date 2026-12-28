from __future__ import annotations

import decimal

import httpx
import pytest
import pytest_httpserver

from olheidor.gateway.configuration import http_client
from olheidor.gateway.loja_integrada import adapter as loja_integrada_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from tests import fixtures

DORA = model.SourceDescriptor(slug="dora", name="Dora", platform="loja_integrada")


async def _read(
    httpserver: pytest_httpserver.HTTPServer,
) -> tuple[loja_integrada_adapter.LojaIntegradaAdapter, model.SourceSnapshot]:
    base_url = fixtures.register_loja_integrada_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = loja_integrada_adapter.LojaIntegradaAdapter(client, store=DORA, base_url=base_url)
        return adapter, await adapter.read()


async def test_declares_price_only_without_a_list_price_and_declares_its_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_loja_integrada_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = loja_integrada_adapter.LojaIntegradaAdapter(client, store=DORA, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price"}
    assert attributes["price"].unit == "BRL"
    assert adapter.read_path == "/sitemap/product-1.xml → product page (JSON-LD)"
    assert adapter.descriptor == DORA


async def test_reads_the_sitemap_then_each_product_page(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    _, snapshot = await _read(httpserver)

    assert snapshot.declared_total is None
    assert len(snapshot.entities) == 1
    entity = snapshot.entities[0]
    assert entity.source_entity_id == "dora-12345"
    assert entity.url.endswith("/produto/12345/dora-cafe-especial")
    assert entity.title == "Dora Café Especial"
    assert entity.values == (model.AttributeValue("price", model.TypedValue(money=decimal.Decimal("54.90"))),)


async def test_raises_source_read_error_when_a_product_page_has_no_product_json_ld(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/").rstrip("/")
    httpserver.expect_request("/sitemap/product-1.xml", method="GET").respond_with_data(
        f'<?xml version="1.0"?><urlset><url><loc>{base_url}/produto/1/bad</loc></url></urlset>',
        content_type="application/xml",
    )
    httpserver.expect_request("/produto/1/bad", method="GET").respond_with_data(
        "<html><body>no product data</body></html>",
        content_type="text/html; charset=utf-8",
    )
    async with httpx.AsyncClient(base_url=base_url) as client:
        adapter = loja_integrada_adapter.LojaIntegradaAdapter(client, store=DORA, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError):
            await adapter.read()
