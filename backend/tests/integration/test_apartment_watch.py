"""The apartment watch over UNA/PipeImob and Chaves na Mão against real MySQL and HTTP stubs."""

from __future__ import annotations

import datetime
import decimal

import pytest_httpserver
import sqlalchemy as sa

from olheidor.application import container as application_container
from olheidor.application import settings as application_settings
from olheidor.usecase.watch import model as watch_model
from tests import fixtures

NOW = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)
NEXT_DAY = datetime.datetime(2026, 12, 29, 6, 0, 5, tzinfo=datetime.UTC)


def _definition(sources: tuple[str, ...]) -> watch_model.WatchDefinition:
    return watch_model.WatchDefinition(
        name="Apartments",
        concern="apartments",
        criteria=fixtures.apartment_criteria(
            price_min="400000",
            price_max="700000",
            area_min="50",
            area_max="90",
        ),
        triggers=(watch_model.Trigger(type="new"),),
        sources=sources,
    )


async def _seed_portal_sources(container: application_container.Container) -> None:
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO source (slug, name, platform, created_at) VALUES "
                "('una', 'UNA', 'pipeimob', NOW(6)), "
                "('chavesnamao', 'Chaves na Mão', 'chavesnamao', NOW(6))"
            )
        )


def _value_rows(
    rows: list[dict[str, object]],
) -> dict[tuple[str, str], dict[str, dict[str, object]]]:
    grouped: dict[tuple[str, str], dict[str, dict[str, object]]] = {}
    for row in rows:
        slug = str(row["slug"])
        entity_id = str(row["source_entity_id"])
        code = str(row["code"])
        grouped.setdefault((slug, entity_id), {})[code] = row
    return grouped


async def test_both_portals_store_listings_and_una_closes_complete_on_the_filtered_total(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    una_requests: list[dict[str, object]] = []
    chaves_requests: list[dict[str, object]] = []
    settings.sources.base_urls["una"] = fixtures.register_pipeimob_portal(httpserver, requests=una_requests)
    settings.sources.base_urls["chavesnamao"] = fixtures.register_chavesnamao_portal(
        httpserver,
        requests=chaves_requests,
    )
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    container = application_container.Container(
        settings,
        clock=clock,
        briefing_gateway=fixtures.StubBriefingGateway(),
    )
    try:
        await _seed_portal_sources(container)
        watch = await container.watch_service.create_watch(_definition(("una", "chavesnamao")))
        clock.instant = NOW
        summary = await container.sweep_service.run()

        assert summary.scanned == 2
        assert summary.succeeded == 2
        assert summary.failed == 0
        assert watch.revision.triggers == (watch_model.Trigger(type="new"),)

        assert una_requests[0]["path"] == "/venda/todos/curitiba/agua-verde"
        assert una_requests[0]["query"] == {
            "precoMin": "400000",
            "precoMax": "700000",
            "areaMin": "50",
            "areaMax": "90",
            "pagina": "1",
        }
        assert chaves_requests[0]["path"] == "/apartamentos-a-venda/pr-curitiba/agua-verde/"
        assert chaves_requests[0]["query"] == {"pg": "1"}

        rows = await fixtures.query_rows(
            container,
            "SELECT s.slug, e.source_entity_id, a.code, ov.money_value, ov.area_value, ov.enum_value "
            "FROM observation_value ov "
            "JOIN observation o ON o.id = ov.observation_id "
            "JOIN entity e ON e.id = o.entity_id "
            "JOIN source s ON s.id = e.source_id "
            "JOIN attribute a ON a.id = ov.attribute_id "
            "ORDER BY s.slug, e.source_entity_id, a.code",
        )
        by_listing = _value_rows(rows)
        una_ids = {entity_id for slug, entity_id in by_listing if slug == "una"}
        chaves_ids = {entity_id for slug, entity_id in by_listing if slug == "chavesnamao"}
        assert una_ids == {"1001", "1002", "1004", "1005"}
        assert chaves_ids == {"2001", "2002", "2005"}
        assert "1003" not in una_ids
        assert "2004" not in chaves_ids
        for (slug, entity_id), values in by_listing.items():
            assert values["price"]["money_value"] is not None, (slug, entity_id)
            assert values["area"]["area_value"] is not None, (slug, entity_id)
            assert values["neighbourhood"]["enum_value"] == "Água Verde", (slug, entity_id)
        assert by_listing[("una", "1001")]["price"]["money_value"] == decimal.Decimal("520000.00")
        assert by_listing[("una", "1001")]["area"]["area_value"] == decimal.Decimal("64.00")
        assert by_listing[("chavesnamao", "2001")]["price"]["money_value"] == decimal.Decimal("450000.00")
        assert by_listing[("chavesnamao", "2001")]["area"]["area_value"] == decimal.Decimal("60.00")

        scans = await fixtures.query_rows(
            container,
            "SELECT s.slug, sc.status, sc.coverage, sc.hit_count "
            "FROM scan sc "
            "JOIN subscription sub ON sub.id = sc.subscription_id "
            "JOIN source s ON s.id = sub.source_id "
            "ORDER BY s.slug",
        )
        scans_by_slug = {str(row["slug"]): row for row in scans}
        assert scans_by_slug["una"]["status"] == "SUCCESS"
        assert scans_by_slug["una"]["coverage"] == "COMPLETE"
        assert scans_by_slug["una"]["hit_count"] == 4
        assert scans_by_slug["chavesnamao"]["status"] == "SUCCESS"
        assert scans_by_slug["chavesnamao"]["coverage"] == "PARTIAL"
        assert scans_by_slug["chavesnamao"]["hit_count"] == 3
    finally:
        await container.aclose()


def _una_page(cards: list[tuple[str, str, str, int, int]]) -> str:
    articles = "".join(
        f'<article class="property-card" data-ref="{list_id}">'
        f'<a href="/imovel/apartamento-{list_id}"><h3>{title}</h3></a>'
        f'<p class="price">R$ {price}</p>'
        f'<p class="details">{area} m² · {rooms} quartos</p>'
        f"</article>"
        for list_id, title, price, area, rooms in cards
    )
    return (
        "<html><body><h1>Apartamentos à venda em Água Verde</h1>"
        f"<h2>{len(cards)} imóveis encontrados</h2>{articles}</body></html>"
    )


async def test_a_listing_that_disappears_is_not_reported(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    pages: dict[int, str | None] = {
        1: _una_page(
            [
                ("1001", "Apartamento Aurora", "520.000", 64, 2),
                ("1002", "Apartamento Boreal", "680.000", 78, 3),
                ("1003", "Apartamento Cristal", "610.000", 82, 3),
            ]
        )
    }
    settings.sources.base_urls["una"] = fixtures.register_pipeimob_portal(httpserver, pages=pages)
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    gateway = fixtures.StubBriefingGateway()
    container = application_container.Container(settings, clock=clock, briefing_gateway=gateway)
    try:
        await _seed_portal_sources(container)
        await container.watch_service.create_watch(_definition(("una",)))
        clock.instant = NOW
        first = await container.sweep_service.run()
        assert first.scanned == 1
        assert len(gateway.sent) == 1

        pages[1] = _una_page(
            [
                ("1001", "Apartamento Aurora", "520.000", 64, 2),
                ("1003", "Apartamento Cristal", "610.000", 82, 3),
                ("1004", "Apartamento Delta", "430.000", 52, 1),
            ]
        )
        clock.instant = NEXT_DAY
        second = await container.sweep_service.run()
        assert second.scanned == 1
        assert second.succeeded == 1

        scans = await fixtures.query_rows(container, "SELECT id, coverage, hit_count FROM scan ORDER BY id")
        assert [(row["coverage"], row["hit_count"]) for row in scans] == [
            ("COMPLETE", 3),
            ("COMPLETE", 1),
        ]
        second_scan_id = int(scans[1]["id"])
        observed = await fixtures.query_rows(
            container,
            "SELECT e.source_entity_id FROM observation o "
            "JOIN entity e ON e.id = o.entity_id "
            "WHERE o.scan_id = :scan_id ORDER BY e.source_entity_id",
            {"scan_id": second_scan_id},
        )
        assert [str(row["source_entity_id"]) for row in observed] == ["1001", "1003", "1004"]
        briefing = gateway.sent[-1][0]
        reported_titles = [hit.title for group in briefing.groups for hit in group.hits]
        assert reported_titles == ["Apartamento Delta"]
        assert "Apartamento Boreal" not in reported_titles
    finally:
        await container.aclose()
