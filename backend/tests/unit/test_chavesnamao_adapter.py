from __future__ import annotations

import decimal

import pytest_httpserver

from olheidor.gateway.chavesnamao import adapter as chavesnamao_adapter
from olheidor.gateway.configuration import http_client
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures


def _criteria() -> tuple[watch_model.Criterion, ...]:
    return fixtures.apartment_criteria(price_max="600000", area_min="50")


async def test_declares_the_apartment_attributes_it_supplies(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_chavesnamao_portal(httpserver)
    async with http_client.build_http_client() as client:
        adapter = chavesnamao_adapter.ChavesNaMaoAdapter(
            client,
            source=fixtures.CHAVES_SOURCE,
            base_url=base_url,
        )

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price", "area", "neighbourhood", "rooms"}
    assert attributes["price"].value_type is model.ValueType.MONEY
    assert attributes["price"].unit == "BRL"
    assert attributes["area"].value_type is model.ValueType.AREA
    assert attributes["area"].unit == "m2"
    assert adapter.descriptor == fixtures.CHAVES_SOURCE
    assert adapter.read_path == "/apartamentos-a-venda/pr-curitiba/<bairro>/ → ?pg=N"


async def test_sweeps_the_neighbourhood_path_facet_filtering_price_and_area_locally(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    requests: list[dict[str, object]] = []
    base_url = fixtures.register_chavesnamao_portal(httpserver, requests=requests)
    async with http_client.build_http_client() as client:
        adapter = chavesnamao_adapter.ChavesNaMaoAdapter(
            client,
            source=fixtures.CHAVES_SOURCE,
            base_url=base_url,
        )
        snapshot = await adapter.read(_criteria())

    assert snapshot.declared_total == 3721
    assert [entity.source_entity_id for entity in snapshot.entities] == ["2001", "2002", "2005"]
    assert fixtures.listing_values(snapshot) == {
        "2001": {
            "price": decimal.Decimal("450000.00"),
            "area": decimal.Decimal("60.00"),
            "neighbourhood": "Água Verde",
            "rooms": 2,
        },
        "2002": {
            "price": decimal.Decimal("550000.00"),
            "area": decimal.Decimal("70.00"),
            "neighbourhood": "Água Verde",
            "rooms": 3,
        },
        "2005": {
            "price": decimal.Decimal("500000.00"),
            "area": decimal.Decimal("65.00"),
            "neighbourhood": "Água Verde",
            "rooms": 2,
        },
    }
    assert [request["path"] for request in requests] == [
        "/apartamentos-a-venda/pr-curitiba/agua-verde/",
    ] * 3
    assert [request["query"] for request in requests] == [{"pg": "1"}, {"pg": "2"}, {"pg": "3"}]
    assert snapshot.entities[0].url.endswith("/imovel/apartamento-rua-esmeralda-2001")
    assert snapshot.entities[0].title == "Rua Esmeralda, 120"


async def test_room_count_narrows_the_path_facet_when_the_watch_names_one(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    requests: list[dict[str, object]] = []
    base_url = fixtures.register_chavesnamao_portal(httpserver, requests=requests)
    criteria = fixtures.apartment_criteria(rooms=2)
    async with http_client.build_http_client() as client:
        adapter = chavesnamao_adapter.ChavesNaMaoAdapter(
            client,
            source=fixtures.CHAVES_SOURCE,
            base_url=base_url,
        )
        await adapter.read(criteria)

    assert requests[0]["path"] == "/apartamentos-a-venda/pr-curitiba/agua-verde/2-quartos/"
