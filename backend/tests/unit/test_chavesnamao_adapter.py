from __future__ import annotations

import decimal

import httpx
import pytest_httpserver

from olheidor.gateway.chavesnamao import adapter as chavesnamao_adapter
from olheidor.gateway.configuration import http_client
from olheidor.gateway.sources import markup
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


def _listing_page(card_id: str, total: int) -> str:
    return (
        "<html><body><h1>Apartamentos à venda em Água Verde</h1>"
        f"<h2>{total} imóveis encontrados</h2>"
        f'<article class="property-card" data-ref="{card_id}">'
        f'<a href="/imovel/apartamento-{card_id}"><h3>Apartamento {card_id}</h3></a>'
        '<p class="price">R$ 450.000</p><p class="details">60 m² · 2 quartos</p>'
        "</article></body></html>"
    )


async def test_a_drifting_total_keeps_walking_and_reports_the_latest_total() -> None:
    pages = {1: _listing_page("2001", 3), 2: _listing_page("2002", 4)}

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("pg", "1"))
        if page not in pages:
            return httpx.Response(404, text="not found")
        return httpx.Response(200, text=pages[page])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = chavesnamao_adapter.ChavesNaMaoAdapter(
            client,
            source=fixtures.CHAVES_SOURCE,
            base_url="https://chaves.example/apartamentos-a-venda/pr-curitiba",
        )
        snapshot = await adapter.read(_criteria())

    assert snapshot.declared_total == 4
    assert [entity.source_entity_id for entity in snapshot.entities] == ["2001", "2002"]


async def test_a_blocked_deep_page_ends_the_walk_keeping_the_cards_read() -> None:
    requested_pages: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("pg", "1"))
        requested_pages.append(page)
        if page == 1:
            return httpx.Response(200, text=_listing_page("2001", 5))
        return httpx.Response(403, text="blocked")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = chavesnamao_adapter.ChavesNaMaoAdapter(
            client,
            source=fixtures.CHAVES_SOURCE,
            base_url="https://chaves.example/apartamentos-a-venda/pr-curitiba",
        )
        snapshot = await adapter.read(_criteria())

    assert requested_pages == [1, 2]
    assert snapshot.declared_total == 5
    assert [entity.source_entity_id for entity in snapshot.entities] == ["2001"]


async def test_a_card_without_a_private_area_is_dropped_instead_of_failing_the_read() -> None:
    page = (
        "<html><body><h1>Apartamentos à venda em Água Verde</h1>"
        "<h2>2 imóveis encontrados</h2>"
        '<article class="property-card" data-ref="2001">'
        '<a href="/imovel/apartamento-2001"><h3>Apartamento 2001</h3></a>'
        '<p class="price">R$ 450.000</p><p class="details">60 m² · 2 quartos</p>'
        "</article>"
        '<article class="property-card" data-ref="2002">'
        '<a href="/imovel/apartamento-2002"><h3>Apartamento 2002</h3></a>'
        '<p class="price">R$ 350.000</p><p class="details">2 quartos</p>'
        "</article></body></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("pg", "1") != "1":
            return httpx.Response(404, text="not found")
        return httpx.Response(200, text=page)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = chavesnamao_adapter.ChavesNaMaoAdapter(
            client,
            source=fixtures.CHAVES_SOURCE,
            base_url="https://chaves.example/apartamentos-a-venda/pr-curitiba",
        )
        snapshot = await adapter.read(_criteria())

    assert snapshot.declared_total == 2
    assert [entity.source_entity_id for entity in snapshot.entities] == ["2001"]


async def test_parses_dot_decimal_area_and_unformatted_money_from_a_card_title() -> None:
    page = (
        "<html><body><h1>Apartamentos à venda em Cajuru</h1>"
        "<h2>1 imóvel encontrado</h2>"
        '<article class="property-card" data-ref="42099695">'
        '<a href="/imovel/apartamento-42099695">'
        "<h3>Apartamento Garden com 2 quartos à venda, 43.74 m2 por R$429900.00 - Cajuru - Curitiba/PR</h3>"
        "</a></article></body></html>"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("pg", "1") != "1":
            return httpx.Response(404, text="not found")
        return httpx.Response(200, text=page)

    criteria = fixtures.apartment_criteria(neighbourhood="Cajuru", price_max="500000")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = chavesnamao_adapter.ChavesNaMaoAdapter(
            client,
            source=fixtures.CHAVES_SOURCE,
            base_url="https://chaves.example/apartamentos-a-venda/pr-curitiba",
        )
        snapshot = await adapter.read(criteria)

    assert fixtures.listing_values(snapshot) == {
        "42099695": {
            "price": decimal.Decimal("429900.00"),
            "area": decimal.Decimal("43.74"),
            "neighbourhood": "Cajuru",
            "rooms": 2,
        }
    }


def test_parses_brazilian_currency_and_area_with_comma_decimals() -> None:
    assert markup.parse_money("por R$ 1.250.000,50") == decimal.Decimal("1250000.50")
    assert markup.parse_money("por R$ 429.000") == decimal.Decimal("429000.00")
    assert markup.parse_area("60,50 m² privativos") == decimal.Decimal("60.50")
