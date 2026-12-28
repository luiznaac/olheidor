"""Every remaining coffee shop stores observations through its platform adapter."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

import httpx
import pytest_httpserver
import sqlalchemy as sa

from olheidor.application import container as application_container
from olheidor.application import settings as application_settings
from tests import fixtures

type StoreRegistrar = Callable[..., str]


@dataclasses.dataclass(frozen=True, slots=True)
class Shop:
    slug: str
    name: str
    platform: str
    registrar: StoreRegistrar
    expected_entities: int


SHOPS: tuple[Shop, ...] = (
    Shop("prosperium", "Prosperium", "shopify", fixtures.register_shopify_store, 3),
    Shop("cafellow", "Cafellow", "shopify", fixtures.register_shopify_store, 3),
    Shop("dropit", "Dropit", "shopify", fixtures.register_shopify_store, 3),
    Shop("velvy", "Velvy", "shopify", fixtures.register_shopify_store, 3),
    Shop("unique", "Unique", "woocommerce", fixtures.register_woocommerce_store, 2),
    Shop("dora", "Dora", "loja_integrada", fixtures.register_loja_integrada_store, 1),
    Shop("fuzz", "Fuzz", "tray", fixtures.register_tray_store, 1),
    Shop("certo", "Certo", "wix", fixtures.register_wix_store, 1),
    Shop("manifesto", "Manifesto", "manifesto", fixtures.register_manifesto_store, 1),
    Shop("veroo", "Veroo", "veroo", fixtures.register_veroo_store, 1),
    Shop("coffeejoy", "Coffee&Joy", "coffeejoy", fixtures.register_coffeejoy_store, 1),
)
EXPECTED_ENTITIES = {shop.slug: shop.expected_entities for shop in SHOPS}


def _register_stores() -> tuple[dict[str, str], list[pytest_httpserver.HTTPServer]]:
    base_urls: dict[str, str] = {}
    servers: list[pytest_httpserver.HTTPServer] = []
    for shop in SHOPS:
        server = pytest_httpserver.HTTPServer(host="127.0.0.1", port=0)
        server.start()
        servers.append(server)
        base_urls[shop.slug] = shop.registrar(server)
    return base_urls, servers


async def _seed_watch(container: application_container.Container) -> None:
    async with container.engine.begin() as conn:
        for shop in SHOPS:
            await conn.execute(
                sa.text(
                    "INSERT INTO source (slug, name, platform, created_at) VALUES (:slug, :name, :platform, NOW(6))"
                ),
                {"slug": shop.slug, "name": shop.name, "platform": shop.platform},
            )
        await conn.execute(
            sa.text(
                "INSERT INTO watch (id, paused, created_at, updated_at) VALUES (1, 0, '2026-12-27 05:00:00', "
                "'2026-12-27 05:00:00')"
            )
        )
        await conn.execute(
            sa.text(
                "INSERT INTO watch_revision (watch_id, revision, name, concern, created_at) VALUES "
                "(1, 1, 'Coffee', 'coffee', '2026-12-27 05:00:00')"
            )
        )
        source_rows = (await conn.execute(sa.text("SELECT id, slug FROM source"))).all()
        for source_id, slug in source_rows:
            if slug not in EXPECTED_ENTITIES:
                continue
            await conn.execute(
                sa.text(
                    "INSERT INTO subscription (watch_id, source_id, next_scan_at, created_at) VALUES "
                    "(1, :source_id, '2020-01-01 06:00:00', '2026-12-27 05:00:00')"
                ),
                {"source_id": source_id},
            )


async def test_every_coffee_shop_stores_observations_and_its_coverage(
    container: application_container.Container,
    client: httpx.AsyncClient,
    settings: application_settings.Settings,
    watch_database: object,
) -> None:
    base_urls, servers = _register_stores()
    try:
        settings.sources.base_urls.update(base_urls)
        await _seed_watch(container)

        response = await client.post(
            "/sweep",
            headers={"Authorization": "Bearer dev-chameidor-fixture-token"},
        )

        assert response.status_code == 200, response.text
        assert response.json() == {"scanned": 11, "succeeded": 11, "failed": 0}
        counts = {
            str(row["slug"]): int(row["count"])
            for row in await fixtures.query_rows(
                container,
                "SELECT s.slug, COUNT(o.id) AS count "
                "FROM source s JOIN subscription sub ON sub.source_id = s.id "
                "JOIN scan sc ON sc.subscription_id = sub.id "
                "JOIN observation o ON o.scan_id = sc.id GROUP BY s.slug",
            )
        }
        assert counts == EXPECTED_ENTITIES

        coverage: dict[str, list[str]] = {}
        for row in await fixtures.query_rows(
            container,
            "SELECT s.slug, a.code FROM coverage c "
            "JOIN source s ON s.id = c.source_id JOIN attribute a ON a.id = c.attribute_id "
            "WHERE s.slug IN :slugs ORDER BY s.slug, a.code",
            {"slugs": tuple(EXPECTED_ENTITIES)},
        ):
            coverage.setdefault(str(row["slug"]), []).append(str(row["code"]))
        listed_shop = ["list_price", "price"]
        price_only = ["price"]
        expected_coverage = {
            shop.slug: listed_shop if shop.platform in {"shopify", "woocommerce"} else price_only for shop in SHOPS
        }
        assert coverage == expected_coverage

        list_price_sources = await fixtures.query_rows(
            container,
            "SELECT DISTINCT s.slug FROM observation_value ov "
            "JOIN observation o ON o.id = ov.observation_id "
            "JOIN scan sc ON sc.id = o.scan_id "
            "JOIN subscription sub ON sub.id = sc.subscription_id "
            "JOIN source s ON s.id = sub.source_id "
            "JOIN attribute a ON a.id = ov.attribute_id "
            "WHERE a.code = 'list_price' ORDER BY s.slug",
        )
        assert [row["slug"] for row in list_price_sources] == [
            "cafellow",
            "dropit",
            "prosperium",
            "unique",
            "velvy",
        ]
    finally:
        for server in servers:
            server.stop()
