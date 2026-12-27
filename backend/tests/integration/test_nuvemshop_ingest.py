from __future__ import annotations

import decimal

import pytest_httpserver
import sqlalchemy as sa

from olheidor.application import container as application_container
from olheidor.gateway.configuration import http_client
from olheidor.gateway.nuvemshop import adapter as nuvemshop_adapter
from olheidor.persistence.configuration import base as persistence_base
from olheidor.persistence.observation import entity as _entity  # noqa: F401
from olheidor.persistence.observation import repository as observation_repository
from olheidor.usecase.observation import recorder as observation_recorder
from tests import fixtures


async def _reset_schema(container: application_container.Container) -> None:
    async with container.engine.begin() as conn:
        await conn.run_sync(persistence_base.Base.metadata.drop_all)
        await conn.run_sync(persistence_base.Base.metadata.create_all)


async def _seed_scan(container: application_container.Container, scan_id: int = 1) -> None:
    async with container.engine.begin() as conn:
        statements = [
            "INSERT INTO source (id, slug, name, platform, created_at) "
            "VALUES (1, 'bixo', 'Bixo Café', 'nuvemshop', NOW(6))",
            "INSERT INTO watch (id, paused, created_at, updated_at) VALUES (1, 0, NOW(6), NOW(6))",
            "INSERT INTO subscription (id, watch_id, source_id, next_scan_at, created_at) "
            "VALUES (1, 1, 1, NOW(6), NOW(6))",
            f"INSERT INTO scan (id, subscription_id, started_at, status) VALUES ({scan_id}, 1, NOW(6), 'RUNNING')",
        ]
        for statement in statements:
            await conn.execute(sa.text(statement))


async def _read_store_once(
    container: application_container.Container,
    httpserver: pytest_httpserver.HTTPServer,
    scan_id: int = 1,
) -> None:
    base_url = fixtures.register_nuvemshop_store(httpserver)
    service = observation_recorder.RecordSourceSnapshot(
        observation_repository.SqlAlchemyObservationStore(),
        container.transaction_template,
        container.clock,
    )
    async with http_client.build_http_client() as client:
        adapter = nuvemshop_adapter.NuvemshopAdapter(
            client,
            store=fixtures.BIXO_SOURCE,
            base_url=base_url,
        )
        await service.execute(scan_id=scan_id, adapter=adapter)


async def _rows(container: application_container.Container, query: str) -> list[dict[str, object]]:
    async with container.engine.connect() as conn:
        result = await conn.execute(sa.text(query))
        return [dict(row) for row in result.mappings()]


async def test_one_nuvemshop_store_writes_entities_observations_and_entity_values(
    container: application_container.Container,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    await _reset_schema(container)
    await _seed_scan(container)

    await _read_store_once(container, httpserver)

    entities = await _rows(
        container,
        "SELECT id, source_id, source_entity_id, url, title FROM entity ORDER BY source_entity_id",
    )
    assert [row["source_entity_id"] for row in entities] == ["1001", "1002", "2001"]
    assert {row["source_id"] for row in entities} == {1}

    observations = await _rows(
        container,
        "SELECT o.id, o.scan_id, o.entity_id, o.is_suspect FROM observation o ORDER BY o.entity_id",
    )
    assert len(observations) == 3
    assert {row["scan_id"] for row in observations} == {1}
    assert {row["is_suspect"] for row in observations} == {0}

    attributes = await _rows(container, "SELECT id, code, value_type, unit FROM attribute ORDER BY code")
    assert {row["code"] for row in attributes} == {"price", "category"}

    coverage = await _rows(
        container,
        "SELECT a.code FROM coverage c JOIN attribute a ON a.id = c.attribute_id WHERE c.source_id = 1 ORDER BY a.code",
    )
    assert [row["code"] for row in coverage] == ["category", "price"]

    values = await _rows(
        container,
        "SELECT e.source_entity_id, a.code, ov.money_value, ov.enum_value "
        "FROM observation_value ov "
        "JOIN observation o ON o.id = ov.observation_id "
        "JOIN entity e ON e.id = o.entity_id "
        "JOIN attribute a ON a.id = ov.attribute_id "
        "ORDER BY e.source_entity_id, a.code",
    )
    assert len(values) == 6
    assert "list_price" not in {row["code"] for row in values}
    by_entity: dict[str, dict[str, dict[str, object]]] = {}
    for row in values:
        by_entity.setdefault(str(row["source_entity_id"]), {})[str(row["code"])] = row
    for entity_id in ("1001", "1002", "2001"):
        assert by_entity[entity_id]["category"]["enum_value"] == "CAFÉS ESPECIAIS"
    assert by_entity["1001"]["price"]["money_value"] == decimal.Decimal("68.90")
    assert by_entity["1002"]["price"]["money_value"] == decimal.Decimal("189.90")
    assert by_entity["2001"]["price"]["money_value"] == decimal.Decimal("155.72")

    entity_values = await _rows(
        container,
        "SELECT e.source_entity_id, a.code, ev.money_value, ev.enum_value, ev.observation_id "
        "FROM entity_value ev "
        "JOIN entity e ON e.id = ev.entity_id "
        "JOIN attribute a ON a.id = ev.attribute_id "
        "ORDER BY e.source_entity_id, a.code",
    )
    assert len(entity_values) == 6
    assert {row["observation_id"] for row in entity_values} == {row["id"] for row in observations}


async def test_a_1kg_variant_and_its_own_1kg_product_stay_two_entities(
    container: application_container.Container,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    await _reset_schema(container)
    await _seed_scan(container)

    await _read_store_once(container, httpserver)

    rows = await _rows(
        container,
        "SELECT e.source_entity_id, ev.money_value "
        "FROM entity_value ev "
        "JOIN entity e ON e.id = ev.entity_id "
        "JOIN attribute a ON a.id = ev.attribute_id "
        "WHERE a.code = 'price' AND e.source_entity_id IN ('1002', '2001') "
        "ORDER BY e.source_entity_id",
    )
    assert [(row["source_entity_id"], row["money_value"]) for row in rows] == [
        ("1002", decimal.Decimal("189.90")),
        ("2001", decimal.Decimal("155.72")),
    ]


async def test_repeat_scan_keeps_one_entity_and_moves_entity_value_to_the_new_observation(
    container: application_container.Container,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    await _reset_schema(container)
    await _seed_scan(container, scan_id=1)
    await _read_store_once(container, httpserver, scan_id=1)
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text("INSERT INTO scan (id, subscription_id, started_at, status) VALUES (2, 1, NOW(6), 'RUNNING')")
        )

    await _read_store_once(container, httpserver, scan_id=2)

    entities = await _rows(container, "SELECT id, source_entity_id FROM entity ORDER BY source_entity_id")
    assert [row["source_entity_id"] for row in entities] == ["1001", "1002", "2001"]
    observations = await _rows(container, "SELECT id, scan_id FROM observation ORDER BY id")
    assert len(observations) == 6
    second_scan_observations = {row["id"] for row in observations if row["scan_id"] == 2}
    entity_values = await _rows(container, "SELECT observation_id FROM entity_value")
    assert len(entity_values) == 6
    assert {row["observation_id"] for row in entity_values} == second_scan_observations
