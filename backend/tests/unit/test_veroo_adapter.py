from __future__ import annotations

import decimal

import pytest_httpserver

from olheidor.gateway.configuration import http_client
from olheidor.gateway.veroo import adapter as veroo_adapter
from olheidor.usecase.observation import model
from tests import fixtures

VEROO = model.SourceDescriptor(slug="veroo", name="Veroo", platform="veroo")


async def test_declares_price_only_and_declares_its_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_veroo_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = veroo_adapter.VerooAdapter(client, store=VEROO, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price"}
    assert adapter.read_path == "/loja/cafes → product page (JSON-LD)"
    assert adapter.descriptor == VEROO


async def test_records_the_regular_price_and_not_the_club_price(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_veroo_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = veroo_adapter.VerooAdapter(client, store=VEROO, base_url=base_url)
        snapshot = await adapter.read()

    assert snapshot.declared_total is None
    assert len(snapshot.entities) == 1
    entity = snapshot.entities[0]
    assert entity.source_entity_id == "veroo-01"
    assert entity.url.endswith("/loja/cafes/veroo-cafe-especial")
    assert entity.title == "Veroo Café Especial"
    assert entity.values == (model.AttributeValue("price", model.TypedValue(money=decimal.Decimal("42.90"))),)
