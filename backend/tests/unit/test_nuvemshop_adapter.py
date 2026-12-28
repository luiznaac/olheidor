from __future__ import annotations

import decimal

import httpx
import pytest
import pytest_httpserver

from olheidor.gateway.configuration import http_client
from olheidor.gateway.nuvemshop import adapter as nuvemshop_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from tests import fixtures


async def _read(httpserver: pytest_httpserver.HTTPServer) -> model.SourceSnapshot:
    base_url = fixtures.register_nuvemshop_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = nuvemshop_adapter.NuvemshopAdapter(client, store=fixtures.BIXO_SOURCE, base_url=base_url)
        return await adapter.read()


def _values(snapshot: model.SourceSnapshot) -> dict[str, dict[str, object]]:
    return {
        entity.source_entity_id: {
            value.attribute_code: next(field for field in (value.value.money, value.value.enum) if field is not None)
            for value in entity.values
        }
        for entity in snapshot.entities
    }


_EXPECTED_BIXO_VALUES: dict[str, dict[str, object]] = {
    "1001": {"price": decimal.Decimal("68.90"), "category": "CAFÉS ESPECIAIS"},
    "1002": {"price": decimal.Decimal("189.90"), "category": "CAFÉS ESPECIAIS"},
    "2001": {"price": decimal.Decimal("155.72"), "category": "CAFÉS ESPECIAIS"},
}


async def test_declares_price_and_category_but_no_list_price(httpserver: pytest_httpserver.HTTPServer) -> None:
    base_url = fixtures.register_nuvemshop_store(httpserver)
    async with http_client.build_http_client() as client:
        adapter = nuvemshop_adapter.NuvemshopAdapter(client, store=fixtures.BIXO_SOURCE, base_url=base_url)

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price", "category"}
    assert "list_price" not in attributes
    assert attributes["price"].value_type is model.ValueType.MONEY
    assert attributes["price"].unit == "BRL"
    assert attributes["category"].value_type is model.ValueType.ENUM
    assert adapter.read_path == "/.well-known/ucp → MCP search_catalog"
    assert adapter.descriptor == fixtures.BIXO_SOURCE


async def test_reads_the_ucp_mcp_endpoint_and_prefers_structured_content_across_pages(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    snapshot = await _read(httpserver)

    assert [entity.source_entity_id for entity in snapshot.entities] == ["1001", "1002", "2001"]
    assert [entity.source_entity_id for entity in snapshot.entities] != ["9999"]
    assert snapshot.declared_total == 2
    assert _values(snapshot)["1001"]["price"] == decimal.Decimal("68.90")
    assert _values(snapshot)["1002"]["price"] == decimal.Decimal("189.90")
    assert _values(snapshot)["2001"]["price"] == decimal.Decimal("155.72")
    assert snapshot.entities[0].url.endswith("/produtos/vira-lata-caramelo/")
    assert "Vira-lata Caramelo" in snapshot.entities[0].title
    assert "250 g" in snapshot.entities[0].title


async def test_a_1kg_variant_and_its_own_1kg_product_stay_two_entities(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    snapshot = await _read(httpserver)

    by_id = {entity.source_entity_id: entity for entity in snapshot.entities}
    assert set(by_id) == {"1001", "1002", "2001"}
    assert _values(snapshot)["1002"]["price"] == decimal.Decimal("189.90")
    assert _values(snapshot)["2001"]["price"] == decimal.Decimal("155.72")
    assert by_id["1002"].url != by_id["2001"].url


async def test_category_comes_from_the_collection_page_not_the_payload(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    snapshot = await _read(httpserver)

    assert _values(snapshot) == _EXPECTED_BIXO_VALUES


@pytest.mark.parametrize("gone_status", [404, 410])
async def test_a_gone_collection_page_is_skipped_and_other_collections_still_categorise(
    httpserver: pytest_httpserver.HTTPServer,
    gone_status: int,
) -> None:
    base_url = fixtures.register_nuvemshop_store(
        httpserver,
        gone_pages=("/receitas/",),
        gone_status=gone_status,
    )
    async with http_client.build_http_client() as client:
        adapter = nuvemshop_adapter.NuvemshopAdapter(client, store=fixtures.BIXO_SOURCE, base_url=base_url)
        snapshot = await adapter.read()

    assert [entity.source_entity_id for entity in snapshot.entities] == ["1001", "1002", "2001"]
    assert _values(snapshot) == _EXPECTED_BIXO_VALUES


async def test_raises_source_read_error_when_no_mcp_service_is_advertised(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/").rstrip("/")
    httpserver.expect_request("/.well-known/ucp").respond_with_json(
        {"ucp": {"services": {"dev.ucp.shopping": [{"transport": "rest", "endpoint": f"{base_url}/ucp/rest"}]}}}
    )
    async with httpx.AsyncClient(base_url=base_url) as client:
        adapter = nuvemshop_adapter.NuvemshopAdapter(client, store=fixtures.BIXO_SOURCE, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError, match="mcp"):
            await adapter.read()
