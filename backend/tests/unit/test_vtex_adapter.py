from __future__ import annotations

import asyncio
import decimal
import json
from typing import Any

import httpx
import pytest
import pytest_httpserver
import werkzeug

from olheidor.gateway.configuration import http_client
from olheidor.gateway.sources import registry as source_registry
from olheidor.gateway.vtex import adapter as vtex_adapter
from olheidor.usecase.observation import adapter as observation_adapter
from olheidor.usecase.observation import model
from olheidor.usecase.sweep import gateway as sweep_gateway
from olheidor.usecase.watch import model as watch_model
from tests import fixtures


async def _read_at(
    *,
    source: model.SourceDescriptor,
    base_url: str,
) -> model.SourceSnapshot:
    async with http_client.build_http_client() as client:
        adapter = vtex_adapter.VtexAdapter(client, store=source, base_url=base_url)
        return await adapter.read()


async def _read(
    httpserver: pytest_httpserver.HTTPServer,
    *,
    source: model.SourceDescriptor,
    payload: str,
) -> model.SourceSnapshot:
    base_url = fixtures.register_vtex_store(httpserver, slug=source.slug, payload=payload)
    return await _read_at(source=source, base_url=base_url)


def _values(snapshot: model.SourceSnapshot) -> dict[str, dict[str, object]]:
    return {
        entity.source_entity_id: {
            value.attribute_code: next(
                field for field in (value.value.money, value.value.enum, value.value.text) if field is not None
            )
            for value in entity.values
        }
        for entity in snapshot.entities
    }


async def test_declares_price_list_price_category_and_unit(httpserver: pytest_httpserver.HTTPServer) -> None:
    async with http_client.build_http_client() as client:
        adapter = vtex_adapter.VtexAdapter(
            client,
            store=fixtures.MUFFATO_SOURCE,
            base_url=httpserver.url_for("/muffato").rstrip("/"),
        )

    attributes = {attribute.code: attribute for attribute in adapter.attributes}

    assert set(attributes) == {"price", "list_price", "category", "unit"}
    assert attributes["price"].value_type is model.ValueType.MONEY
    assert attributes["price"].unit == "BRL"
    assert attributes["list_price"].value_type is model.ValueType.MONEY
    assert attributes["list_price"].unit == "BRL"
    assert attributes["category"].value_type is model.ValueType.ENUM
    assert attributes["unit"].value_type is model.ValueType.ENUM
    assert adapter.descriptor == fixtures.MUFFATO_SOURCE


async def test_reads_price_list_price_where_present_category_and_unit_from_muffato(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    snapshot = await _read(httpserver, source=fixtures.MUFFATO_SOURCE, payload="muffato_search.json")

    assert snapshot.declared_total == 2
    assert _values(snapshot) == {
        "6403": {
            "price": decimal.Decimal("8.00"),
            "list_price": decimal.Decimal("8.00"),
            "category": "Pães",
            "unit": "kg",
        },
        "835": {
            "price": decimal.Decimal("6.46"),
            "list_price": decimal.Decimal("7.20"),
            "category": "Bananas",
            "unit": "kg",
        },
    }


async def test_reads_both_stores_and_keeps_unavailable_items(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    snapshot = await _read(httpserver, source=fixtures.FESTVAL_SOURCE, payload="festval_search.json")

    assert snapshot.declared_total == 3
    by_id = {entity.source_entity_id: entity for entity in snapshot.entities}
    assert set(by_id) == {"7672", "1429", "25323"}
    assert _values(snapshot) == {
        "7672": {
            "price": decimal.Decimal("14.99"),
            "list_price": decimal.Decimal("14.99"),
            "category": "Pão Francês e Baguetes",
            "unit": "kg",
        },
        "1429": {
            "price": decimal.Decimal("1.89"),
            "list_price": decimal.Decimal("2.19"),
            "category": "Refrigerantes",
            "unit": "un",
        },
        "25323": {
            "price": decimal.Decimal("99.90"),
            "list_price": decimal.Decimal("99.90"),
            "category": "Fórmulas Infantis",
            "unit": "un",
        },
    }
    assert by_id["7672"].url.endswith("/pao-frances-kg-/p")


async def test_unit_supplied_items_keep_their_unit(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    snapshot = await _read(httpserver, source=fixtures.FESTVAL_SOURCE, payload="festval_search.json")

    values = _values(snapshot)
    unit_by_id = {entity.source_entity_id: values[entity.source_entity_id]["unit"] for entity in snapshot.entities}

    assert unit_by_id == {"7672": "kg", "1429": "un", "25323": "un"}


def _synthetic_product(index: int) -> dict[str, Any]:
    item_id = str(10_000 + index)
    return {
        "productId": item_id,
        "productName": f"Product {index}",
        "linkText": f"product-{index}",
        "categories": ["/A/B/", "/A/"],
        "link": f"__BASE_URL__/product-{index}/p",
        "items": [
            {
                "itemId": item_id,
                "name": f"Product {index}",
                "measurementUnit": "un",
                "unitMultiplier": 1.0,
                "sellers": [
                    {
                        "sellerId": "1",
                        "sellerDefault": True,
                        "commertialOffer": {
                            "Price": 10.0 + index,
                            "ListPrice": 10.0 + index,
                            "PriceWithoutDiscount": 10.0 + index,
                            "IsAvailable": True,
                        },
                    }
                ],
            }
        ],
    }


async def test_list_price_falls_back_to_price_without_discount_when_list_price_is_zero(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/muffato").rstrip("/")
    product = _synthetic_product(2)
    product["link"] = product["link"].replace("__BASE_URL__", base_url)
    product["items"][0]["sellers"][0]["commertialOffer"].update(
        {"Price": 10.0, "ListPrice": 0.0, "PriceWithoutDiscount": 12.5}
    )
    httpserver.expect_request("/muffato/api/catalog_system/pub/products/search").respond_with_json(
        [product],
        status=206,
        headers={"resources": "0-0/1"},
    )
    snapshot = await _read_at(source=fixtures.MUFFATO_SOURCE, base_url=base_url)

    assert _values(snapshot)["10002"]["list_price"] == decimal.Decimal("12.50")


async def test_omits_list_price_when_list_price_and_price_without_discount_are_zero(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/muffato").rstrip("/")
    product = _synthetic_product(4)
    product["link"] = product["link"].replace("__BASE_URL__", base_url)
    product["items"][0]["sellers"][0]["commertialOffer"].update(
        {"Price": 10.0, "ListPrice": 0.0, "PriceWithoutDiscount": 0.0}
    )
    httpserver.expect_request("/muffato/api/catalog_system/pub/products/search").respond_with_json(
        [product],
        status=206,
        headers={"resources": "0-0/1"},
    )
    snapshot = await _read_at(source=fixtures.MUFFATO_SOURCE, base_url=base_url)

    assert "list_price" not in _values(snapshot)["10004"]


async def test_each_item_is_its_own_entity_with_its_own_unit(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/muffato").rstrip("/")
    product = _synthetic_product(3)
    product["link"] = product["link"].replace("__BASE_URL__", base_url)
    product["items"].append(
        {
            "itemId": "20003",
            "name": "Family pack",
            "measurementUnit": "kg",
            "unitMultiplier": 0.5,
            "sellers": [
                {
                    "sellerId": "1",
                    "sellerDefault": True,
                    "commertialOffer": {
                        "Price": 20.0,
                        "ListPrice": 20.0,
                        "IsAvailable": False,
                    },
                }
            ],
        }
    )
    httpserver.expect_request("/muffato/api/catalog_system/pub/products/search").respond_with_json(
        [product],
        status=206,
        headers={"resources": "0-0/1"},
    )
    snapshot = await _read_at(source=fixtures.MUFFATO_SOURCE, base_url=base_url)

    assert [
        (entity.source_entity_id, _values(snapshot)[entity.source_entity_id]["unit"]) for entity in snapshot.entities
    ] == [
        ("10003", "un"),
        ("20003", "kg"),
    ]


async def test_pages_the_catalog_by_from_and_to_and_carries_the_resources_total(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/muffato").rstrip("/")
    products = [
        json.loads(json.dumps(_synthetic_product(index)).replace("__BASE_URL__", base_url)) for index in range(51)
    ]
    requested_starts: list[int] = []

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        start = int(request.args["_from"])
        requested_starts.append(start)
        page = products[start : start + 50]
        return werkzeug.Response(
            json.dumps(page),
            status=206,
            content_type="application/json",
            headers={"resources": f"{start}-{start + len(page) - 1}/{len(products)}"},
        )

    httpserver.expect_request(
        "/muffato/api/catalog_system/pub/products/search",
        method="GET",
    ).respond_with_handler(handler)
    snapshot = await _read_at(source=fixtures.MUFFATO_SOURCE, base_url=base_url)

    assert requested_starts == [0, 50]
    assert snapshot.declared_total == 51
    assert len(snapshot.entities) == 51
    assert snapshot.entities[0].source_entity_id == "10000"
    assert snapshot.entities[-1].source_entity_id == "10050"


async def test_walks_the_remaining_pages_concurrently_once_the_total_is_known() -> None:
    base_url = "https://muffato.example"
    products = [_synthetic_product(index) for index in range(120)]
    for product in products:
        product["link"] = product["link"].replace("__BASE_URL__", base_url)
    starts: list[int] = []
    in_flight = 0
    max_in_flight = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, max_in_flight
        start = int(request.url.params["_from"])
        starts.append(start)
        page = products[start : start + 50]
        if start != 0:
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            await asyncio.sleep(0.05)
            in_flight -= 1
        return httpx.Response(
            206,
            json=page,
            headers={"resources": f"{start}-{start + len(page) - 1}/{len(products)}"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
        snapshot = await adapter.read()

    assert sorted(starts) == [0, 50, 100]
    assert max_in_flight >= 2
    assert snapshot.declared_total == 120
    assert [entity.source_entity_id for entity in snapshot.entities] == [str(10_000 + index) for index in range(120)]


async def test_retries_a_transient_upstream_error_on_a_page(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/muffato").rstrip("/")
    product = _synthetic_product(0)
    product["link"] = product["link"].replace("__BASE_URL__", base_url)
    attempts = 0

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return werkzeug.Response("upstream failed", status=500)
        return werkzeug.Response(
            json.dumps([product]),
            status=206,
            content_type="application/json",
            headers={"resources": "0-0/1"},
        )

    httpserver.expect_request(
        "/muffato/api/catalog_system/pub/products/search",
        method="GET",
    ).respond_with_handler(handler)
    snapshot = await _read_at(source=fixtures.MUFFATO_SOURCE, base_url=base_url)

    assert attempts == 2
    assert [entity.source_entity_id for entity in snapshot.entities] == ["10000"]


async def test_a_repeated_page_in_a_declared_total_walk_fails_instead_of_truncating() -> None:
    base_url = "https://muffato.example"
    products = [_synthetic_product(index) for index in range(120)]
    for product in products:
        product["link"] = product["link"].replace("__BASE_URL__", base_url)

    def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["_from"])
        page = products[:50]
        return httpx.Response(
            206,
            json=page,
            headers={"resources": f"{start}-{start + len(page) - 1}/{len(products)}"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError, match="repeated"):
            await adapter.read()


async def test_a_failed_page_cancels_its_sibling_page_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(vtex_adapter, "_PAGE_ATTEMPTS", 1)
    base_url = "https://muffato.example"
    products = [_synthetic_product(index) for index in range(120)]
    for product in products:
        product["link"] = product["link"].replace("__BASE_URL__", base_url)
    sibling_started = asyncio.Event()
    sibling_cancelled = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["_from"])
        if start == 0:
            page = products[:50]
            return httpx.Response(
                206,
                json=page,
                headers={"resources": f"0-{len(page) - 1}/{len(products)}"},
            )
        if start == 50:
            await sibling_started.wait()
            return httpx.Response(500, text="upstream failed")
        sibling_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            sibling_cancelled.set()
            raise
        raise AssertionError("the sibling page request must be cancelled")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
        with pytest.raises(observation_adapter.SourceReadError):
            await adapter.read()

    assert sibling_cancelled.is_set()


async def test_narrows_the_read_to_a_category_equality_criterion() -> None:
    base_url = "https://muffato.example"
    tree = [
        {
            "id": 53,
            "name": "Bebidas",
            "children": [
                {
                    "id": 674,
                    "name": "Bebidas não Alcoólicas",
                    "children": [{"id": 55, "name": "Refrigerantes", "children": []}],
                }
            ],
        }
    ]
    products = [_synthetic_product(index) for index in range(60)]
    for product in products:
        product["link"] = product["link"].replace("__BASE_URL__", base_url)
    search_requests: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/category/tree/10"):
            return httpx.Response(200, json=tree)
        search_requests.append(dict(request.url.params))
        start = int(request.url.params["_from"])
        page = products[start : start + 50]
        return httpx.Response(
            206,
            json=page,
            headers={"resources": f"{start}-{start + len(page) - 1}/{len(products)}"},
        )

    criteria = (watch_model.Criterion(attribute="category", operator="eq", value="Refrigerantes"),)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
        snapshot = await adapter.read(criteria)

    assert snapshot.declared_total == 60
    assert len(snapshot.entities) == 60
    assert [request["fq"] for request in search_requests] == ["C:/53/674/55/", "C:/53/674/55/"]


async def test_an_unmatched_category_criterion_reads_no_products() -> None:
    base_url = "https://muffato.example"
    tree = [{"id": 53, "name": "Bebidas", "children": []}]
    search_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/category/tree/10"):
            return httpx.Response(200, json=tree)
        search_requests.append(request)
        return httpx.Response(500)

    criteria = (watch_model.Criterion(attribute="category", operator="eq", value="No Such Category"),)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
        snapshot = await adapter.read(criteria)

    assert snapshot.declared_total == 0
    assert snapshot.entities == ()
    assert search_requests == []


async def test_keeps_the_highest_total_seen_when_a_catalog_drifts_upward() -> None:
    base_url = "https://muffato.example"
    products = [_synthetic_product(index) for index in range(60)]
    for product in products:
        product["link"] = product["link"].replace("__BASE_URL__", base_url)

    def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["_from"])
        page = products[start : start + 50]
        total = 70 if start > 0 else 60
        return httpx.Response(
            206,
            json=page,
            headers={"resources": f"{start}-{start + len(page) - 1}/{total}"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
        snapshot = await adapter.read()

    assert len(snapshot.entities) == 60
    assert snapshot.declared_total == 70


async def test_splits_a_catalog_above_the_search_result_cap_by_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(vtex_adapter, "_MAX_SEARCH_RESULTS", 100)
    base_url = "https://muffato.example"
    tree = [
        {
            "id": 181,
            "name": "Mercearia",
            "children": [
                {"id": 66, "name": "Doces", "children": []},
                {"id": 89, "name": "Condimentos", "children": []},
            ],
        }
    ]
    products = [_synthetic_product(index) for index in range(150)]
    for product in products:
        product["link"] = product["link"].replace("__BASE_URL__", base_url)
    by_category = {"C:/181/66/": products[:90], "C:/181/89/": products[90:]}
    search_requests: list[httpx.QueryParams] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/category/tree/10"):
            return httpx.Response(200, json=tree)
        params = request.url.params
        search_requests.append(params)
        fq = params.get("fq")
        if fq is None or fq == "C:/181/":
            selected = products
            total = len(products)
        else:
            selected = by_category[str(fq)]
            total = len(selected)
        start = int(params["_from"])
        page = selected[start : start + 50]
        return httpx.Response(
            206,
            json=page,
            headers={"resources": f"{start}-{start + len(page) - 1}/{total}"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
        snapshot = await adapter.read()

    assert snapshot.declared_total == 150
    assert [entity.source_entity_id for entity in snapshot.entities] == [str(10_000 + index) for index in range(150)]
    filtered_requests = [params for params in search_requests if params.get("fq") is not None]
    assert {params.get("fq") for params in filtered_requests} == {"C:/181/", "C:/181/66/", "C:/181/89/"}
    assert all(int(params["_from"]) <= 50 for params in filtered_requests)


async def test_raises_source_read_error_when_the_catalog_call_fails(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/muffato").rstrip("/")
    httpserver.expect_request("/muffato/api/catalog_system/pub/products/search").respond_with_data(
        "upstream failed",
        status=500,
    )
    with pytest.raises(observation_adapter.SourceReadError, match="muffato"):
        await _read_at(source=fixtures.MUFFATO_SOURCE, base_url=base_url)


async def test_raises_source_read_error_when_an_item_has_no_price(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = httpserver.url_for("/muffato").rstrip("/")
    product = _synthetic_product(1)
    product["link"] = product["link"].replace("__BASE_URL__", base_url)
    product["items"][0]["sellers"][0]["commertialOffer"].pop("Price")
    httpserver.expect_request("/muffato/api/catalog_system/pub/products/search").respond_with_json(
        [product],
        status=206,
        headers={"resources": "0-0/1"},
    )
    with pytest.raises(observation_adapter.SourceReadError, match="price"):
        await _read_at(source=fixtures.MUFFATO_SOURCE, base_url=base_url)


async def test_registry_resolves_vtex_from_the_configured_source_base_urls() -> None:
    async with http_client.build_http_client() as client:
        registry = source_registry.build_source_adapters(client, {"muffato": "http://muffato.example"})

        adapter = registry.resolve(fixtures.MUFFATO_SOURCE)

        assert isinstance(adapter, vtex_adapter.VtexAdapter)
        assert adapter.descriptor == fixtures.MUFFATO_SOURCE
        with pytest.raises(sweep_gateway.SourceNotConfiguredError, match="festval"):
            registry.resolve(fixtures.FESTVAL_SOURCE)
