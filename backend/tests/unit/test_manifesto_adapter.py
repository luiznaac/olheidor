from __future__ import annotations

import decimal

import pytest_httpserver

from olheidor.gateway.configuration import http_client
from olheidor.gateway.manifesto import adapter as manifesto_adapter
from olheidor.usecase.observation import model
from tests import fixtures

MANIFESTO = model.SourceDescriptor(slug="manifesto", name="Manifesto", platform="manifesto")


async def test_declares_price_only_and_declares_its_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_manifesto_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = manifesto_adapter.ManifestoAdapter(client, store=MANIFESTO, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price"}
    assert adapter.read_path == "/sitemap.xml → /produto/{slug} (JSON-LD)"
    assert adapter.descriptor == MANIFESTO


async def test_reads_product_pages_from_the_sitemap(httpserver: pytest_httpserver.HTTPServer) -> None:
    base_url = fixtures.register_manifesto_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = manifesto_adapter.ManifestoAdapter(client, store=MANIFESTO, base_url=base_url)
        snapshot = await adapter.read()

    assert snapshot.declared_total is None
    assert len(snapshot.entities) == 1
    entity = snapshot.entities[0]
    assert entity.source_entity_id == "manifesto-01"
    assert entity.url.endswith("/produto/manifesto-cafe-especial")
    assert entity.title == "Manifesto Café Especial"
    assert entity.values == (model.AttributeValue("price", model.TypedValue(money=decimal.Decimal("58.00"))),)
