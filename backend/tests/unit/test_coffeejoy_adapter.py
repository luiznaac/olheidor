from __future__ import annotations

import decimal

import pytest_httpserver

from olheidor.gateway.coffeejoy import adapter as coffeejoy_adapter
from olheidor.gateway.configuration import http_client
from olheidor.usecase.observation import model
from tests import fixtures

COFFEEJOY = model.SourceDescriptor(slug="coffeejoy", name="Coffee&Joy", platform="coffeejoy")


async def test_declares_price_only_and_declares_its_read_path(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_coffeejoy_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = coffeejoy_adapter.CoffeeJoyAdapter(client, store=COFFEEJOY, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price"}
    assert adapter.read_path == "/store/categorias/cafes → product page (JSON-LD)"
    assert adapter.descriptor == COFFEEJOY


async def test_reads_product_pages_from_the_category_listing(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_coffeejoy_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = coffeejoy_adapter.CoffeeJoyAdapter(client, store=COFFEEJOY, base_url=base_url)
        snapshot = await adapter.read()

    assert snapshot.declared_total is None
    assert len(snapshot.entities) == 1
    entity = snapshot.entities[0]
    assert entity.source_entity_id == "coffeejoy-01"
    assert entity.url.endswith("/store/categorias/cafes/coffeejoy-cafe-especial")
    assert entity.title == "Coffee&Joy Café Especial"
    assert entity.values == (model.AttributeValue("price", model.TypedValue(money=decimal.Decimal("47.50"))),)
