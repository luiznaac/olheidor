from __future__ import annotations

import decimal

import pytest_httpserver

from olheidor.gateway.configuration import http_client
from olheidor.gateway.wix import adapter as wix_adapter
from olheidor.usecase.observation import model
from tests import fixtures

CERTO = model.SourceDescriptor(slug="certo", name="Certo", platform="wix")


async def test_declares_price_only_without_a_list_price_and_declares_its_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_wix_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = wix_adapter.WixAdapter(client, store=CERTO, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price"}
    assert "list_price" not in attributes
    assert adapter.read_path == "/sitemap.xml → product page (rendered JSON-LD)"
    assert adapter.descriptor == CERTO


async def test_reads_the_rendered_product_page(httpserver: pytest_httpserver.HTTPServer) -> None:
    base_url = fixtures.register_wix_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = wix_adapter.WixAdapter(client, store=CERTO, base_url=base_url)
        snapshot = await adapter.read()

    assert snapshot.declared_total is None
    assert len(snapshot.entities) == 1
    entity = snapshot.entities[0]
    assert entity.source_entity_id == "certo-001"
    assert entity.url.endswith("/product-page/certo-cafe-especial")
    assert entity.title == "Certo Café Especial"
    assert entity.values == (model.AttributeValue("price", model.TypedValue(money=decimal.Decimal("62.00"))),)
