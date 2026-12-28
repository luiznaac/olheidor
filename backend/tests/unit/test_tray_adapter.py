from __future__ import annotations

import decimal

import pytest_httpserver

from olheidor.gateway.configuration import http_client
from olheidor.gateway.tray import adapter as tray_adapter
from olheidor.usecase.observation import model
from tests import fixtures

FUZZ = model.SourceDescriptor(slug="fuzz", name="Fuzz", platform="tray")


async def test_declares_price_only_without_a_list_price_and_declares_its_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_tray_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = tray_adapter.TrayAdapter(client, store=FUZZ, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price"}
    assert "list_price" not in attributes
    assert adapter.read_path == "/sitemap.xml → product page (rendered JSON-LD)"
    assert adapter.descriptor == FUZZ


async def test_reads_the_rendered_price_and_ignores_the_struck_price(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_tray_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = tray_adapter.TrayAdapter(client, store=FUZZ, base_url=base_url)
        snapshot = await adapter.read()

    assert snapshot.declared_total is None
    assert len(snapshot.entities) == 1
    entity = snapshot.entities[0]
    assert entity.source_entity_id == "fuzz-67890"
    assert entity.url.endswith("/produto/67890/fuzz-cafe-especial")
    assert entity.title == "Fuzz Café Especial"
    assert entity.values == (model.AttributeValue("price", model.TypedValue(money=decimal.Decimal("39.00"))),)
