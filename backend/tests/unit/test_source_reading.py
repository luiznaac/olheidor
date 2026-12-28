from __future__ import annotations

import decimal

import pytest

from olheidor.gateway.sources import reading
from olheidor.usecase.observation import adapter as observation_adapter


def test_money_parses_and_quantizes_to_cents() -> None:
    assert reading.money("68.90") == decimal.Decimal("68.90")
    assert reading.money("39.9") == decimal.Decimal("39.90")
    assert reading.money(12) == decimal.Decimal("12.00")


@pytest.mark.parametrize("raw", [None, True, "", "not-a-number", "NaN"])
def test_money_rejects_missing_or_non_numeric_values(raw: object) -> None:
    with pytest.raises(observation_adapter.SourceReadError):
        reading.money(raw)


def test_product_page_from_html_reads_a_product_inside_a_graph() -> None:
    html = (
        '<script type="application/ld+json">'
        '{"@graph": [{"@type": "Organization", "name": "Shop"},'
        ' {"@type": ["Product"], "name": "Bean", "productID": "42",'
        ' "offers": [{"@type": "Offer", "price": "19.90", "priceCurrency": "BRL"}]}]}'
        "</script>"
    )

    page = reading.product_page_from_html(html)

    assert page.title == "Bean"
    assert page.identifier == "42"
    assert page.price == decimal.Decimal("19.90")


def test_product_page_from_html_rejects_a_missing_product_or_wrong_currency() -> None:
    with pytest.raises(observation_adapter.SourceReadError, match="Product"):
        reading.product_page_from_html("<html><body>nothing</body></html>")
    wrong_currency = (
        '<script type="application/ld+json">'
        '{"@type": "Product", "name": "Bean", "offers": {"price": "19.90", "priceCurrency": "USD"}}'
        "</script>"
    )
    with pytest.raises(observation_adapter.SourceReadError, match="BRL"):
        reading.product_page_from_html(wrong_currency)


def test_page_links_returns_every_href() -> None:
    html = (
        '<a href="/loja/cafes/bean">A</a>'
        '<a href="/loja/cafes/bean">A again</a>'
        '<a href="/loja/clube">Club</a>'
        '<a href="/loja/cafes">Listing</a>'
    )

    assert reading.page_links(html) == (
        "/loja/cafes/bean",
        "/loja/cafes/bean",
        "/loja/clube",
        "/loja/cafes",
    )
