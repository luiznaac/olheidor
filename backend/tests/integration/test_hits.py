"""Hit evaluation over real MySQL: history loading, suspect marking, baseline and remainder."""

from __future__ import annotations

import datetime
import decimal
from collections.abc import Sequence

import sqlalchemy as sa

from olheidor.application import settings as application_settings
from olheidor.application.container import Container
from olheidor.persistence.hits import repository as hits_repository
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.hits import service as hits_service
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures

AT = datetime.datetime(2026, 12, 28, 6, 0)
NOW = datetime.datetime(2026, 12, 28, 5, 0)


async def _attribute_ids(container: Container) -> dict[str, int]:
    rows = await fixtures.query_rows(container, "SELECT id, code FROM attribute")
    return {str(row["code"]): int(row["id"]) for row in rows}


async def _insert_watch(
    container: Container,
    *,
    criteria: list[tuple[str, str, object]],
    triggers: list[tuple[str, ...]],
    coverage: list[str],
) -> None:
    attributes = await _attribute_ids(container)
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text("INSERT INTO watch (id, paused, created_at, updated_at) VALUES (1, 0, :now, :now)"),
            {"now": NOW},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO watch_revision (id, watch_id, revision, name, concern, created_at) "
                "VALUES (1, 1, 1, 'Coffee', 'coffee', :now)"
            ),
            {"now": NOW},
        )
        for attribute_code, operator, value in criteria:
            await conn.execute(
                sa.text(
                    "INSERT INTO criterion (watch_revision_id, attribute_id, operator, money_value, integer_value) "
                    "VALUES (1, :attribute_id, :operator, :money_value, :integer_value)"
                ),
                {
                    "attribute_id": attributes[attribute_code],
                    "operator": operator,
                    "money_value": value if attribute_code == "price" else None,
                    "integer_value": value if attribute_code == "rooms" else None,
                },
            )
        for trigger in triggers:
            trigger_type = trigger[0]
            if trigger_type == "drop":
                await conn.execute(
                    sa.text(
                        "INSERT INTO `trigger` (watch_revision_id, attribute_id, trigger_type, percent_threshold) "
                        "VALUES (1, :attribute_id, 'drop', :percent)"
                    ),
                    {"attribute_id": attributes["price"], "percent": decimal.Decimal(trigger[1])},
                )
            elif trigger_type == "below":
                await conn.execute(
                    sa.text(
                        "INSERT INTO `trigger` (watch_revision_id, attribute_id, trigger_type, money_value) "
                        "VALUES (1, :attribute_id, 'below', :value)"
                    ),
                    {"attribute_id": attributes["price"], "value": decimal.Decimal(trigger[1])},
                )
            else:
                await conn.execute(
                    sa.text(
                        "INSERT INTO `trigger` (watch_revision_id, attribute_id, trigger_type) VALUES (1, NULL, 'new')"
                    )
                )
        await conn.execute(
            sa.text(
                "INSERT INTO subscription (id, watch_id, source_id, next_scan_at, created_at) "
                "SELECT 1, 1, id, :now, :now FROM source WHERE slug = 'shop-a'"
            ),
            {"now": NOW},
        )
        for source_slug in coverage:
            await conn.execute(
                sa.text(
                    "INSERT INTO coverage (source_id, attribute_id) "
                    "SELECT s.id, a.id FROM source s CROSS JOIN attribute a "
                    "WHERE s.slug = 'shop-a' AND a.code = :code"
                ),
                {"code": source_slug},
            )
        await conn.execute(
            sa.text(
                "INSERT INTO scan (id, subscription_id, started_at, status, hit_count) VALUES (1, 1, :at, 'RUNNING', 0)"
            ),
            {"at": AT},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO scan (id, subscription_id, started_at, status, hit_count) "
                "VALUES (90, 1, :at, 'SUCCESS', 0), (91, 1, :at, 'SUCCESS', 0)"
            ),
            {"at": AT - datetime.timedelta(days=2)},
        )


async def _insert_entity(container: Container, entity_id: int) -> None:
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO entity (id, source_id, source_entity_id, url, title, first_seen_at, last_seen_at) "
                "SELECT :entity_id, id, :source_entity_id, :url, :title, :at, :at FROM source WHERE slug = 'shop-a'"
            ),
            {
                "entity_id": entity_id,
                "source_entity_id": f"entity-{entity_id}",
                "url": f"https://shop.example/{entity_id}",
                "title": f"Item {entity_id}",
                "at": AT,
            },
        )


async def _insert_observation(
    container: Container,
    observation_id: int,
    entity_id: int,
    scan_id: int,
    price: str,
    *,
    list_price: str | None = None,
    is_suspect: bool = False,
) -> None:
    attributes = await _attribute_ids(container)
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO observation (id, scan_id, entity_id, observed_at, is_suspect) "
                "VALUES (:id, :scan_id, :entity_id, :observed_at, :is_suspect)"
            ),
            {
                "id": observation_id,
                "scan_id": scan_id,
                "entity_id": entity_id,
                "observed_at": AT,
                "is_suspect": 1 if is_suspect else 0,
            },
        )
        await conn.execute(
            sa.text(
                "INSERT INTO observation_value (observation_id, attribute_id, money_value) "
                "VALUES (:observation_id, :attribute_id, :price)"
            ),
            {
                "observation_id": observation_id,
                "attribute_id": attributes["price"],
                "price": decimal.Decimal(price),
            },
        )
        if list_price is not None:
            await conn.execute(
                sa.text(
                    "INSERT INTO observation_value (observation_id, attribute_id, money_value) "
                    "VALUES (:observation_id, :attribute_id, :list_price)"
                ),
                {
                    "observation_id": observation_id,
                    "attribute_id": attributes["list_price"],
                    "list_price": decimal.Decimal(list_price),
                },
            )


def _service(container: Container) -> hits_service.EvaluateScanHits:
    return hits_service.EvaluateScanHits(
        repository=hits_repository.SqlAlchemyHitRepository(),
        transactions=container.transaction_template,
    )


async def test_evaluates_stored_observations_marks_suspects_and_never_uses_them_as_baseline(
    container: Container,
    watch_database: object,
) -> None:
    await _insert_watch(
        container,
        criteria=[("price", "lte", decimal.Decimal("500"))],
        triggers=[("new",), ("drop", "20"), ("below", "75")],
        coverage=["price"],
    )
    for entity_id in range(1, 6):
        await _insert_entity(container, entity_id)
    for observation_id, entity_id in [(101, 1), (102, 2), (103, 3), (105, 4), (106, 5)]:
        await _insert_observation(container, observation_id, entity_id, 90, "100.00")
    await _insert_observation(container, 104, 3, 91, "180.00", is_suspect=True)
    await _insert_observation(container, 201, 1, 1, "80.00")
    await _insert_observation(container, 202, 2, 1, "110.00")
    await _insert_observation(container, 203, 3, 1, "105.00")
    await _insert_observation(container, 204, 4, 1, "50.00")
    await _insert_observation(container, 205, 5, 1, "161.00")

    evaluation = await _service(container).execute(1)

    assert [hit.entity_id for hit in evaluation.hits] == [1, 4]
    drop_hit = evaluation.hits[0]
    assert [trigger.type for trigger in drop_hit.triggers] == ["drop"]
    assert drop_hit.drop_amount == decimal.Decimal("20.00")
    both_hit = evaluation.hits[1]
    assert [trigger.type for trigger in both_hit.triggers] == ["drop", "below"]
    assert [suspect.observation_id for suspect in evaluation.suspects] == [205]
    assert evaluation.remainder == ()
    assert evaluation.unmatched_criteria == 0

    suspects = await fixtures.query_rows(
        container, "SELECT id, is_suspect FROM observation WHERE id IN (203, 205) ORDER BY id"
    )
    assert [(row["id"], row["is_suspect"]) for row in suspects] == [(203, 0), (205, 1)]


class ScriptedAdapter:
    def __init__(
        self,
        descriptor: observation_model.SourceDescriptor,
        readings: Sequence[dict[str, str]],
    ) -> None:
        self._descriptor = descriptor
        self._readings = list(readings)
        self.read_calls = 0

    @property
    def descriptor(self) -> observation_model.SourceDescriptor:
        return self._descriptor

    @property
    def attributes(self) -> tuple[observation_model.AttributeDefinition, ...]:
        return (
            observation_model.AttributeDefinition(
                "price",
                "Price",
                observation_model.ValueType.MONEY,
                "BRL",
            ),
        )

    @property
    def read_path(self) -> str:
        return "/stub"

    async def read(self, criteria: object = ()) -> observation_model.SourceSnapshot:
        del criteria
        reading = self._readings[self.read_calls]
        self.read_calls += 1
        return observation_model.SourceSnapshot(
            entities=tuple(
                observation_model.EntityObservation(
                    source_entity_id=entity_id,
                    url=f"https://shop.example/{entity_id}",
                    title=f"Item {entity_id}",
                    values=(
                        observation_model.AttributeValue(
                            "price",
                            observation_model.TypedValue(money=decimal.Decimal(price)),
                        ),
                    ),
                )
                for entity_id, price in reading.items()
            ),
            declared_total=len(reading),
        )


class ScriptedResolver:
    def __init__(self, adapter: ScriptedAdapter) -> None:
        self._adapter = adapter

    def resolve(self, source: observation_model.SourceDescriptor) -> ScriptedAdapter:
        assert source.slug == self._adapter.descriptor.slug
        return self._adapter


async def test_the_sweep_turns_changing_prices_into_hits_and_marks_suspects(
    settings: application_settings.Settings,
    watch_database: object,
) -> None:
    descriptor = observation_model.SourceDescriptor(slug="shop-a", name="Shop A", platform="nuvemshop")
    adapter = ScriptedAdapter(
        descriptor,
        [
            {"entity-1": "100.00", "entity-2": "100.00"},
            {"entity-1": "80.00", "entity-2": "110.00"},
            {"entity-1": "50.00", "entity-2": "200.00"},
            {"entity-1": "60.00", "entity-2": "105.00"},
        ],
    )
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    container = Container(
        settings,
        clock=clock,
        source_adapters=ScriptedResolver(adapter),
        briefing_gateway=fixtures.StubBriefingGateway(),
    )
    try:
        await container.watch_service.create_watch(
            watch_model.WatchDefinition(
                name="Coffee",
                concern="coffee",
                criteria=(
                    watch_model.Criterion(
                        attribute="price",
                        operator="lte",
                        value=decimal.Decimal("500"),
                    ),
                ),
                triggers=(
                    watch_model.Trigger(type="new"),
                    watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("20")),
                    watch_model.Trigger(type="below", attribute="price", value=decimal.Decimal("55")),
                ),
                sources=("shop-a",),
            )
        )
        for day in range(28, 32):
            clock.instant = datetime.datetime(2026, 12, day, 6, 0, 5, tzinfo=datetime.UTC)
            summary = await container.sweep_service.run()
            assert summary.succeeded == 1

        scans = await fixtures.query_rows(container, "SELECT id, status, coverage, hit_count FROM scan ORDER BY id")
        assert [(row["status"], row["coverage"], row["hit_count"]) for row in scans] == [
            ("SUCCESS", "COMPLETE", 2),
            ("SUCCESS", "COMPLETE", 1),
            ("SUCCESS", "COMPLETE", 1),
            ("SUCCESS", "COMPLETE", 0),
        ]
        stored_increase = await fixtures.query_rows(
            container,
            "SELECT ov.money_value FROM observation o "
            "JOIN observation_value ov ON ov.observation_id = o.id "
            "JOIN entity e ON e.id = o.entity_id "
            "WHERE o.scan_id = :scan_id AND e.source_entity_id = 'entity-2'",
            {"scan_id": scans[1]["id"]},
        )
        assert [row["money_value"] for row in stored_increase] == [decimal.Decimal("110.00")]
        suspect_flags = await fixtures.query_rows(
            container,
            "SELECT o.scan_id, o.is_suspect FROM observation o "
            "JOIN entity e ON e.id = o.entity_id "
            "WHERE e.source_entity_id = 'entity-2' ORDER BY o.scan_id",
        )
        assert [row["is_suspect"] for row in suspect_flags] == [0, 0, 1, 0]
    finally:
        await container.aclose()


async def test_another_subscription_on_the_same_source_is_not_the_previous_observation(
    container: Container,
    watch_database: object,
) -> None:
    await _insert_watch(
        container,
        criteria=[("price", "lte", decimal.Decimal("500"))],
        triggers=[("drop", "20")],
        coverage=["price"],
    )
    await _insert_entity(container, 1)
    await _insert_observation(container, 101, 1, 90, "100.00")
    await _insert_observation(container, 201, 1, 1, "80.00")
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text("INSERT INTO watch (id, paused, created_at, updated_at) VALUES (2, 0, :now, :now)"),
            {"now": NOW},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO watch_revision (id, watch_id, revision, name, concern, created_at) "
                "VALUES (2, 2, 1, 'Other watch', 'coffee', :now)"
            ),
            {"now": NOW},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO subscription (id, watch_id, source_id, next_scan_at, created_at) "
                "SELECT 2, 2, id, :now, :now FROM source WHERE slug = 'shop-a'"
            ),
            {"now": NOW},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO scan (id, subscription_id, started_at, status, hit_count) VALUES (2, 2, :at, 'SUCCESS', 0)"
            ),
            {"at": AT},
        )
    await _insert_observation(container, 300, 1, 2, "300.00")

    evaluation = await _service(container).execute(1)

    assert [hit.entity_id for hit in evaluation.hits] == [1]
    assert evaluation.hits[0].drop_amount == decimal.Decimal("20.00")
    assert evaluation.suspects == ()


async def test_a_declared_list_price_gap_counts_as_a_drop_and_folds_into_the_new_hit(
    container: Container,
    watch_database: object,
) -> None:
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO attribute (code, label, value_type, unit) "
                "VALUES ('list_price', 'List price', 'money', 'BRL')"
            )
        )
    await _insert_watch(
        container,
        criteria=[("price", "lte", decimal.Decimal("500"))],
        triggers=[("new",), ("drop", "15")],
        coverage=["price", "list_price"],
    )
    await _insert_entity(container, 1)
    await _insert_observation(container, 201, 1, 1, "155.72", list_price="189.90")

    evaluation = await _service(container).execute(1)

    assert len(evaluation.hits) == 1
    hit = evaluation.hits[0]
    assert [trigger.type for trigger in hit.triggers] == ["new", "drop"]
    assert hit.drop_amount == decimal.Decimal("34.18")
    assert hit.drop_percent == decimal.Decimal("18.00")
    assert hit.standing_discount_percent == decimal.Decimal("18.00")


async def test_the_health_remainder_counts_unmatched_criteria_for_the_source(
    container: Container,
    watch_database: object,
) -> None:
    await _insert_watch(
        container,
        criteria=[("rooms", "gte", 2)],
        triggers=[("new",)],
        coverage=["price"],
    )
    await _insert_entity(container, 1)
    await _insert_entity(container, 2)
    await _insert_observation(container, 201, 1, 1, "70.00")
    await _insert_observation(container, 202, 2, 1, "60.00")

    evaluation = await _service(container).execute(1)

    assert evaluation.hits == ()
    assert evaluation.remainder == (hits_model.RemainderEntry(attribute="rooms", unmatched_entities=2),)
    assert evaluation.unmatched_criteria == 1
