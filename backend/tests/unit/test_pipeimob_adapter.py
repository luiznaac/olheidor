from __future__ import annotations

import decimal

import httpx
import pytest
import pytest_httpserver

from olheidor.gateway.configuration import http_client
from olheidor.gateway.pipeimob import adapter as pipeimob_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures


def _criteria() -> tuple[watch_model.Criterion, ...]:
    return fixtures.apartment_criteria(price_min="400000", price_max="700000", area_min="50", area_max="90")


async def test_declares_the_apartment_attributes_it_supplies(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_pipeimob_portal(httpserver)
    async with http_client.build_http_client() as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price", "area", "neighbourhood", "rooms"}
    assert attributes["price"].value_type is model.ValueType.MONEY
    assert attributes["price"].unit == "BRL"
    assert attributes["area"].value_type is model.ValueType.AREA
    assert attributes["area"].unit == "m2"
    assert attributes["neighbourhood"].value_type is model.ValueType.ENUM
    assert attributes["rooms"].value_type is model.ValueType.INTEGER
    assert adapter.descriptor == fixtures.UNA_SOURCE
    assert adapter.read_path == "/venda/todos/curitiba/<bairro> → ?pagina=N"


async def test_sends_a_browser_user_agent_so_the_portal_waf_accepts_the_read(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    requests: list[dict[str, object]] = []
    base_url = fixtures.register_pipeimob_portal(httpserver, requests=requests)
    async with http_client.build_http_client() as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)
        await adapter.read(_criteria())

    assert str(requests[0]["user_agent"]).startswith("Mozilla/5.0")


async def test_sweeps_filtered_and_paged_listing_pages_dropping_a_from_price_card(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    requests: list[dict[str, object]] = []
    base_url = fixtures.register_pipeimob_portal(httpserver, requests=requests)
    async with http_client.build_http_client() as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)
        snapshot = await adapter.read(_criteria())

    assert snapshot.declared_total == 4
    assert [entity.source_entity_id for entity in snapshot.entities] == ["1001", "1002", "1004", "1005"]
    assert fixtures.listing_values(snapshot) == {
        "1001": {
            "price": decimal.Decimal("520000.00"),
            "area": decimal.Decimal("64.00"),
            "neighbourhood": "Água Verde",
            "rooms": 2,
        },
        "1002": {
            "price": decimal.Decimal("680000.00"),
            "area": decimal.Decimal("78.00"),
            "neighbourhood": "Água Verde",
            "rooms": 3,
        },
        "1004": {
            "price": decimal.Decimal("610000.00"),
            "area": decimal.Decimal("82.00"),
            "neighbourhood": "Água Verde",
            "rooms": 3,
        },
        "1005": {
            "price": decimal.Decimal("430000.00"),
            "area": decimal.Decimal("52.00"),
            "neighbourhood": "Água Verde",
            "rooms": 1,
        },
    }
    assert [request["path"] for request in requests] == ["/venda/todos/curitiba/agua-verde"] * 3
    assert requests[0]["query"] == {
        "precoMin": "400000",
        "precoMax": "700000",
        "areaMin": "50",
        "areaMax": "90",
        "pagina": "1",
    }
    assert requests[1]["query"] == {
        "precoMin": "400000",
        "precoMax": "700000",
        "areaMin": "50",
        "areaMax": "90",
        "pagina": "2",
    }
    assert requests[2]["query"] == {
        "precoMin": "400000",
        "precoMax": "700000",
        "areaMin": "50",
        "areaMax": "90",
        "pagina": "3",
    }
    assert snapshot.entities[0].url.endswith("/imovel/apartamento-rua-aurora-1001")
    assert snapshot.entities[0].title == "Apartamento na Rua Aurora"


async def test_maps_room_count_and_equality_price_criteria_to_query_filters(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    requests: list[dict[str, object]] = []
    page = (
        "<html><body><h1>Apartamentos à venda em Água Verde</h1>"
        "<h2>1 imóvel encontrado</h2>"
        '<article class="property-card" data-ref="9001">'
        '<a href="/imovel/apartamento-teste-9001"><h3>Apartamento Teste</h3></a>'
        '<p class="price">R$ 450.000</p><p class="details">60 m² · 2 quartos</p>'
        "</article></body></html>"
    )
    base_url = fixtures.register_pipeimob_portal(httpserver, pages={1: page}, requests=requests)
    criteria = (
        watch_model.Criterion(attribute="neighbourhood", operator="eq", value="Água Verde"),
        watch_model.Criterion(attribute="price", operator="eq", value=decimal.Decimal("450000")),
        watch_model.Criterion(attribute="rooms", operator="gte", value=2),
    )
    async with http_client.build_http_client() as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)
        snapshot = await adapter.read(criteria)

    assert requests[0]["query"] == {
        "precoMin": "450000",
        "precoMax": "450000",
        "quartos": "2",
        "pagina": "1",
    }
    assert [entity.source_entity_id for entity in snapshot.entities] == ["9001"]


async def test_without_a_neighbourhood_criterion_the_heading_names_the_neighbourhood(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    requests: list[dict[str, object]] = []
    base_url = fixtures.register_pipeimob_portal(httpserver, requests=requests)
    async with http_client.build_http_client() as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)
        snapshot = await adapter.read()

    assert requests[0]["path"] == "/venda/todos/curitiba"
    assert {values["neighbourhood"] for values in fixtures.listing_values(snapshot).values()} == {"Água Verde"}


async def test_a_repeated_result_page_fails_instead_of_closing_complete(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    page = (
        "<html><body><h1>Apartamentos à venda em Água Verde</h1>"
        "<h2>1 imóvel encontrado</h2>"
        '<article class="property-card" data-ref="9001">'
        '<a href="/imovel/apartamento-teste-9001"><h3>Apartamento Teste</h3></a>'
        '<p class="price">R$ 450.000</p><p class="details">60 m² · 2 quartos</p>'
        "</article></body></html>"
    )
    base_url = fixtures.register_pipeimob_portal(httpserver, pages={1: page, 2: page})
    async with httpx.AsyncClient(base_url=base_url) as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError, match="repeated"):
            await adapter.read()


def _property_page(card_id: str, total: int) -> str:
    return (
        "<html><body><h1>Apartamentos à venda em Água Verde</h1>"
        f"<h2>{total} imóveis encontrados</h2>"
        f'<article class="property-card" data-ref="{card_id}">'
        f'<a href="/imovel/apartamento-{card_id}"><h3>Apartamento {card_id}</h3></a>'
        '<p class="price">R$ 450.000</p><p class="details">60 m² · 2 quartos</p>'
        "</article></body></html>"
    )


async def test_a_drifting_total_keeps_walking_and_reports_the_highest_total(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_pipeimob_portal(
        httpserver,
        pages={1: _property_page("9001", 3), 2: _property_page("9002", 4)},
    )
    async with http_client.build_http_client() as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)
        snapshot = await adapter.read(_criteria())

    assert snapshot.declared_total == 4
    assert [entity.source_entity_id for entity in snapshot.entities] == ["9001", "9002"]


async def test_a_missing_total_fails_the_read(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_pipeimob_portal(
        httpserver,
        pages={1: "<html><body><h1>Sem total</h1></body></html>"},
    )
    async with httpx.AsyncClient(base_url=base_url) as client:
        adapter = pipeimob_adapter.PipeImobAdapter(client, source=fixtures.UNA_SOURCE, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError, match="total"):
            await adapter.read(_criteria())
