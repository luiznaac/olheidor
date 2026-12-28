"""VTEX supermarket ingestion over real MySQL: both stores, list price, category and unit."""

from __future__ import annotations

import datetime
import decimal

import pytest_httpserver
import sqlalchemy as sa

from olheidor.application import container as application_container
from olheidor.application import settings as application_settings
from olheidor.gateway.configuration import http_client
from olheidor.gateway.vtex import adapter as vtex_adapter
from olheidor.persistence.observation import repository as observation_repository
from olheidor.usecase.observation import recorder as observation_recorder
from olheidor.usecase.sweep import model as sweep_model
from tests import fixtures

NOW = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)


async def _seed_supermarket_watch(
    container: application_container.Container,
    *,
    now: datetime.datetime,
) -> None:
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO source (slug, name, platform, created_at) VALUES "
                "('muffato', 'Muffato', 'vtex', :now), ('festval', 'Festval', 'vtex', :now)"
            ),
            {"now": fixtures.naive_time(now)},
        )
        rows = await conn.execute(sa.text("SELECT id, slug FROM source WHERE slug IN ('muffato', 'festval')"))
        source_ids = {str(row.slug): int(row.id) for row in rows}
        await conn.execute(
            sa.text("INSERT INTO watch (id, paused, created_at, updated_at) VALUES (1, 0, :now, :now)"),
            {"now": fixtures.naive_time(now)},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO watch_revision (watch_id, revision, name, concern, created_at) "
                "VALUES (1, 1, 'Supermarket', 'supermarket', :now)"
            ),
            {"now": fixtures.naive_time(now)},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO subscription (watch_id, source_id, next_scan_at, retired_at, created_at) VALUES "
                "(1, :muffato, :now, NULL, :now), (1, :festval, :now, NULL, :now)"
            ),
            {
                "muffato": source_ids["muffato"],
                "festval": source_ids["festval"],
                "now": fixtures.naive_time(now),
            },
        )


async def test_a_supermarket_watch_scans_muffato_and_festval(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    settings.sources.base_urls.update(
        {
            "muffato": fixtures.register_vtex_store(httpserver, slug="muffato", payload="muffato_search.json"),
            "festval": fixtures.register_vtex_store(httpserver, slug="festval", payload="festval_search.json"),
        }
    )
    clock = fixtures.MutableClock(NOW)
    container = application_container.Container(settings, clock=clock)
    try:
        await _seed_supermarket_watch(container, now=NOW)

        summary = await container.sweep_service.run()

        assert summary == sweep_model.SweepSummary(scanned=2, succeeded=2, failed=0)
        scans = await fixtures.query_rows(
            container,
            "SELECT s.slug, sc.status, sc.coverage "
            "FROM scan sc "
            "JOIN subscription sub ON sub.id = sc.subscription_id "
            "JOIN source s ON s.id = sub.source_id "
            "ORDER BY s.slug",
        )
        assert [(row["slug"], row["status"], row["coverage"]) for row in scans] == [
            ("festval", "SUCCESS", "COMPLETE"),
            ("muffato", "SUCCESS", "COMPLETE"),
        ]
        assert len(await fixtures.query_rows(container, "SELECT id FROM observation")) == 5

        coverage = await fixtures.query_rows(
            container,
            "SELECT s.slug, a.code "
            "FROM coverage c "
            "JOIN source s ON s.id = c.source_id "
            "JOIN attribute a ON a.id = c.attribute_id "
            "WHERE s.slug IN ('muffato', 'festval') "
            "ORDER BY s.slug, a.code",
        )
        coverage_by_source: dict[str, set[str]] = {}
        for row in coverage:
            coverage_by_source.setdefault(str(row["slug"]), set()).add(str(row["code"]))
        assert coverage_by_source == {
            "festval": {"category", "list_price", "price", "unit"},
            "muffato": {"category", "list_price", "price", "unit"},
        }

        rows = await fixtures.query_rows(
            container,
            "SELECT s.slug AS source_slug, e.source_entity_id, a.code, ov.money_value, ov.enum_value "
            "FROM observation_value ov "
            "JOIN observation o ON o.id = ov.observation_id "
            "JOIN entity e ON e.id = o.entity_id "
            "JOIN source s ON s.id = e.source_id "
            "JOIN attribute a ON a.id = ov.attribute_id "
            "ORDER BY s.slug, e.source_entity_id, a.code",
        )
        values: dict[tuple[str, str], dict[str, object]] = {}
        for row in rows:
            values.setdefault((str(row["source_slug"]), str(row["source_entity_id"])), {})[str(row["code"])] = row
        assert set(values) == {
            ("festval", "7672"),
            ("festval", "1429"),
            ("festval", "25323"),
            ("muffato", "6403"),
            ("muffato", "835"),
        }
        assert values[("muffato", "6403")]["price"]["money_value"] == decimal.Decimal("8.00")
        assert values[("muffato", "6403")]["list_price"]["money_value"] == decimal.Decimal("8.00")
        assert values[("muffato", "6403")]["category"]["enum_value"] == "Pães"
        assert values[("muffato", "6403")]["unit"]["enum_value"] == "kg"
        assert values[("muffato", "835")]["list_price"]["money_value"] == decimal.Decimal("7.20")
        assert values[("festval", "7672")]["price"]["money_value"] == decimal.Decimal("14.99")
        assert values[("festval", "7672")]["list_price"]["money_value"] == decimal.Decimal("14.99")
        assert values[("festval", "7672")]["unit"]["enum_value"] == "kg"
        assert values[("festval", "1429")]["list_price"]["money_value"] == decimal.Decimal("2.19")
        assert values[("festval", "1429")]["category"]["enum_value"] == "Refrigerantes"
        assert values[("festval", "1429")]["unit"]["enum_value"] == "un"
        assert values[("festval", "25323")]["list_price"]["money_value"] == decimal.Decimal("99.90")
    finally:
        await container.aclose()


async def test_recording_an_unseeded_vtex_source_creates_its_source_row(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_vtex_store(httpserver, slug="muffato", payload="muffato_search.json")
    clock = fixtures.MutableClock(NOW)
    container = application_container.Container(settings, clock=clock)
    try:
        async with container.engine.begin() as conn:
            shop_a = int((await conn.execute(sa.text("SELECT id FROM source WHERE slug = 'shop-a'"))).scalar_one())
            await conn.execute(
                sa.text("INSERT INTO watch (id, paused, created_at, updated_at) VALUES (1, 0, :now, :now)"),
                {"now": fixtures.naive_time(NOW)},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO watch_revision (watch_id, revision, name, concern, created_at) "
                    "VALUES (1, 1, 'Supermarket', 'supermarket', :now)"
                ),
                {"now": fixtures.naive_time(NOW)},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO subscription (id, watch_id, source_id, next_scan_at, created_at) "
                    "VALUES (1, 1, :source_id, :now, :now)"
                ),
                {"source_id": shop_a, "now": fixtures.naive_time(NOW)},
            )
            await conn.execute(
                sa.text("INSERT INTO scan (id, subscription_id, started_at, status) VALUES (1, 1, :now, 'RUNNING')"),
                {"now": fixtures.naive_time(NOW)},
            )
        service = observation_recorder.RecordSourceSnapshot(
            observation_repository.SqlAlchemyObservationStore(),
            container.transaction_template,
            clock,
        )
        async with http_client.build_http_client() as client:
            adapter = vtex_adapter.VtexAdapter(client, store=fixtures.MUFFATO_SOURCE, base_url=base_url)
            recorded = await service.execute(scan_id=1, adapter=adapter)

        assert recorded.unique_entity_ids == 2
        sources = await fixtures.query_rows(
            container,
            "SELECT slug, name, platform FROM source WHERE slug = 'muffato'",
        )
        assert sources == [{"slug": "muffato", "name": "Muffato", "platform": "vtex"}]
        coverage = await fixtures.query_rows(
            container,
            "SELECT a.code "
            "FROM coverage c "
            "JOIN source s ON s.id = c.source_id "
            "JOIN attribute a ON a.id = c.attribute_id "
            "WHERE s.slug = 'muffato' "
            "ORDER BY a.code",
        )
        assert [row["code"] for row in coverage] == ["category", "list_price", "price", "unit"]
    finally:
        await container.aclose()


async def test_two_watches_scanning_the_same_vtex_sources_concurrently_do_not_duplicate_entities(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    settings.sources.base_urls.update(
        {
            "muffato": fixtures.register_vtex_store(httpserver, slug="muffato", payload="muffato_search.json"),
            "festval": fixtures.register_vtex_store(httpserver, slug="festval", payload="festval_search.json"),
        }
    )
    clock = fixtures.MutableClock(NOW)
    container = application_container.Container(settings, clock=clock)
    try:
        await _seed_supermarket_watch(container, now=NOW)
        async with container.engine.begin() as conn:
            rows = await conn.execute(sa.text("SELECT id, slug FROM source WHERE slug IN ('muffato', 'festval')"))
            source_ids = {str(row.slug): int(row.id) for row in rows}
            await conn.execute(
                sa.text("INSERT INTO watch (id, paused, created_at, updated_at) VALUES (2, 0, :now, :now)"),
                {"now": fixtures.naive_time(NOW)},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO watch_revision (watch_id, revision, name, concern, created_at) "
                    "VALUES (2, 1, 'Supermarket 2', 'supermarket', :now)"
                ),
                {"now": fixtures.naive_time(NOW)},
            )
            await conn.execute(
                sa.text(
                    "INSERT INTO subscription (watch_id, source_id, next_scan_at, retired_at, created_at) VALUES "
                    "(2, :muffato, :now, NULL, :now), (2, :festval, :now, NULL, :now)"
                ),
                {
                    "muffato": source_ids["muffato"],
                    "festval": source_ids["festval"],
                    "now": fixtures.naive_time(NOW),
                },
            )

        summary = await container.sweep_service.run()

        assert summary == sweep_model.SweepSummary(scanned=4, succeeded=4, failed=0)
        scans = await fixtures.query_rows(container, "SELECT status, coverage FROM scan")
        assert [(row["status"], row["coverage"]) for row in scans] == [("SUCCESS", "COMPLETE")] * 4
        assert len(await fixtures.query_rows(container, "SELECT id FROM entity")) == 5
        assert len(await fixtures.query_rows(container, "SELECT id FROM observation")) == 10
    finally:
        await container.aclose()
