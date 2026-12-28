"""The 06:00 sweep over real MySQL: due selection, stale closure, coverage, deadline and the tick."""

from __future__ import annotations

import datetime

import httpx
import pytest_httpserver
import sqlalchemy as sa

from olheidor.application import container as application_container
from olheidor.application import settings as application_settings
from olheidor.persistence.hits import repository as hits_repository
from olheidor.persistence.observation import repository as observation_repository
from olheidor.persistence.sweep import repository as sweep_repository
from olheidor.usecase.hits import service as hits_service
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.observation import recorder as observation_recorder
from olheidor.usecase.sweep import model as sweep_model
from olheidor.usecase.sweep import service as sweep_service
from tests import fixtures

NOW = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)
NEXT_DAY = datetime.datetime(2026, 12, 29, 6, 0, tzinfo=datetime.UTC)
SHOP_A = observation_model.SourceDescriptor(slug="shop-a", name="Shop A", platform="nuvemshop")


async def _source_ids(container: application_container.Container) -> dict[str, int]:
    rows = await fixtures.query_rows(container, "SELECT id, slug FROM source")
    return {str(row["slug"]): int(row["id"]) for row in rows}


async def _seed_subscriptions(container: application_container.Container, *, now: datetime.datetime) -> None:
    sources = await _source_ids(container)
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO watch (id, paused, created_at, updated_at) VALUES (1, 0, :now, :now), (2, 1, :now, :now)"
            ),
            {"now": fixtures.naive_time(now)},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO watch_revision (watch_id, revision, name, concern, created_at) VALUES "
                "(1, 1, 'Watch 1', 'coffee', :now), (2, 1, 'Watch 2', 'coffee', :now)"
            ),
            {"now": fixtures.naive_time(now)},
        )
        await conn.execute(
            sa.text(
                "INSERT INTO subscription (id, watch_id, source_id, next_scan_at, retired_at, created_at) VALUES "
                "(1, 1, :shop_a, :now, NULL, :now), "
                "(2, 2, :shop_a, :now, NULL, :now), "
                "(3, 1, :shop_b, :now, :now, :now), "
                "(4, 1, :shop_c, :future, NULL, :now)"
            ),
            {
                "shop_a": sources["shop-a"],
                "shop_b": sources["shop-b"],
                "shop_c": sources["shop-c"],
                "now": fixtures.naive_time(now),
                "future": fixtures.naive_time(NEXT_DAY),
            },
        )


async def test_due_query_skips_paused_retired_and_future_subscriptions(
    container: application_container.Container,
    watch_database: object,
) -> None:
    await _seed_subscriptions(container, now=NOW)
    repository = sweep_repository.SqlAlchemySweepRepository()

    due = await container.transaction_template.execute(lambda: repository.list_due_subscriptions(NOW))

    assert [subscription.id for subscription in due] == [1]
    assert due[0].source.slug == "shop-a"


async def test_begin_scan_closes_a_stale_running_scan_and_finish_sets_the_next_clock(
    container: application_container.Container,
    watch_database: object,
) -> None:
    await _seed_subscriptions(container, now=NOW)
    started = NOW - datetime.timedelta(seconds=30)
    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO scan (id, subscription_id, started_at, status, hit_count) "
                "VALUES (1, 1, :started, 'RUNNING', 0)"
            ),
            {"started": fixtures.naive_time(started)},
        )
    repository = sweep_repository.SqlAlchemySweepRepository()

    new_scan_id = await container.transaction_template.execute(lambda: repository.begin_scan(1, now=NOW))
    stale = (await fixtures.query_rows(container, "SELECT * FROM scan WHERE id = 1"))[0]
    spawned = (await fixtures.query_rows(container, "SELECT * FROM scan WHERE id = :id", {"id": new_scan_id}))[0]

    assert new_scan_id != 1
    assert stale["status"] == "FAILURE"
    assert stale["coverage"] == "PARTIAL"
    assert stale["finished_at"] == fixtures.naive_time(NOW)
    assert stale["duration_ms"] == 30000
    assert stale["error_message"] == sweep_model.STALE_SCAN_ERROR
    assert spawned["status"] == "RUNNING"
    assert spawned["started_at"] == fixtures.naive_time(NOW)
    assert spawned["finished_at"] is None

    await container.transaction_template.execute(
        lambda: repository.finish_scan(
            1,
            1,
            finished_at=NOW,
            next_scan_at=NEXT_DAY,
            status=sweep_model.ScanStatus.SUCCESS,
            coverage=sweep_model.Coverage.COMPLETE,
            hit_count=9,
            error_message=None,
        )
    )
    late_stale = (await fixtures.query_rows(container, "SELECT * FROM scan WHERE id = 1"))[0]
    still_due = (await fixtures.query_rows(container, "SELECT next_scan_at FROM subscription WHERE id = 1"))[0]
    assert late_stale["status"] == "FAILURE"
    assert late_stale["hit_count"] == 0
    assert still_due["next_scan_at"] == fixtures.naive_time(NOW)

    finished_at = NOW + datetime.timedelta(seconds=5)
    await container.transaction_template.execute(
        lambda: repository.finish_scan(
            new_scan_id,
            1,
            finished_at=finished_at,
            next_scan_at=NEXT_DAY,
            status=sweep_model.ScanStatus.SUCCESS,
            coverage=sweep_model.Coverage.COMPLETE,
            hit_count=3,
            error_message=None,
        )
    )
    finished = (await fixtures.query_rows(container, "SELECT * FROM scan WHERE id = :id", {"id": new_scan_id}))[0]
    subscription = (await fixtures.query_rows(container, "SELECT next_scan_at FROM subscription WHERE id = 1"))[0]
    assert finished["status"] == "SUCCESS"
    assert finished["coverage"] == "COMPLETE"
    assert finished["finished_at"] == fixtures.naive_time(finished_at)
    assert finished["duration_ms"] == 5000
    assert finished["hit_count"] == 3
    assert finished["error_message"] is None
    assert subscription["next_scan_at"] == fixtures.naive_time(NEXT_DAY)


async def test_a_sweep_scans_every_due_subscription_once_and_closes_a_stale_running_scan(
    settings: application_settings.Settings,
    watch_database: object,
) -> None:
    clock = fixtures.MutableClock(NOW)
    adapter = fixtures.StubSourceAdapter(SHOP_A, entities=2, declared_total=2)
    container = application_container.Container(
        settings, clock=clock, source_adapters=fixtures.StubSourceAdapterResolver({"shop-a": adapter})
    )
    try:
        await _seed_subscriptions(container, now=NOW)
        async with container.engine.begin() as conn:
            await conn.execute(
                sa.text(
                    "INSERT INTO scan (id, subscription_id, started_at, status, hit_count) "
                    "VALUES (1, 1, :started, 'RUNNING', 0), (2, 2, :started, 'RUNNING', 0)"
                ),
                {"started": fixtures.naive_time(NOW - datetime.timedelta(seconds=30))},
            )

        summary = await container.sweep_service.run()

        assert summary == sweep_model.SweepSummary(scanned=1, succeeded=1, failed=0)
        assert adapter.read_calls == 1
        scans = await fixtures.query_rows(container, "SELECT * FROM scan ORDER BY id")
        assert [row["status"] for row in scans] == ["FAILURE", "FAILURE", "SUCCESS"]
        assert scans[0]["coverage"] == "PARTIAL"
        assert scans[0]["error_message"] == sweep_model.STALE_SCAN_ERROR
        assert scans[1]["subscription_id"] == 2
        assert scans[1]["coverage"] == "PARTIAL"
        assert scans[1]["error_message"] == sweep_model.STALE_SCAN_ERROR
        assert scans[2]["coverage"] == "COMPLETE"
        assert scans[2]["subscription_id"] == 1
        observations = await fixtures.query_rows(container, "SELECT id, scan_id FROM observation")
        assert len(observations) == 2
        assert {row["scan_id"] for row in observations} == {scans[2]["id"]}
        subscription = (await fixtures.query_rows(container, "SELECT next_scan_at FROM subscription WHERE id = 1"))[0]
        assert subscription["next_scan_at"] == fixtures.naive_time(NEXT_DAY)

        again = await container.sweep_service.run()
        assert again == sweep_model.SweepSummary(scanned=0, succeeded=0, failed=0)
        assert len(await fixtures.query_rows(container, "SELECT id FROM scan")) == 3
    finally:
        await container.aclose()


async def test_a_scan_past_the_deadline_records_failure_and_partial_coverage(
    settings: application_settings.Settings,
    watch_database: object,
) -> None:
    clock = fixtures.MutableClock(NOW)
    adapter = fixtures.StubSourceAdapter(SHOP_A, delay=0.2)
    container = application_container.Container(
        settings, clock=clock, source_adapters=fixtures.StubSourceAdapterResolver({"shop-a": adapter})
    )
    try:
        await _seed_subscriptions(container, now=NOW)
        service = sweep_service.SweepService(
            repository=sweep_repository.SqlAlchemySweepRepository(),
            adapters=fixtures.StubSourceAdapterResolver({"shop-a": adapter}),
            recorder=observation_recorder.RecordSourceSnapshot(
                observation_repository.SqlAlchemyObservationStore(),
                container.transaction_template,
                clock,
            ),
            hit_evaluator=hits_service.EvaluateScanHits(
                repository=hits_repository.SqlAlchemyHitRepository(),
                transactions=container.transaction_template,
            ),
            briefing_delivery=container.briefing_delivery,
            transactions=container.transaction_template,
            clock=clock,
            deadline_seconds=0.01,
        )

        summary = await service.run()

        assert summary == sweep_model.SweepSummary(scanned=1, succeeded=0, failed=1)
        scan = (await fixtures.query_rows(container, "SELECT * FROM scan WHERE subscription_id = 1"))[0]
        assert scan["status"] == "FAILURE"
        assert scan["coverage"] == "PARTIAL"
        assert scan["error_message"] == sweep_model.SCAN_DEADLINE_ERROR
        assert scan["finished_at"] == fixtures.naive_time(NOW)
    finally:
        await container.aclose()


async def test_pause_retire_and_resume_need_no_scheduler_call(
    settings: application_settings.Settings,
    watch_database: object,
) -> None:
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    adapter = fixtures.StubSourceAdapter(SHOP_A, entities=1, declared_total=1)
    container = application_container.Container(
        settings,
        clock=clock,
        source_adapters=fixtures.StubSourceAdapterResolver({"shop-a": adapter}),
        briefing_gateway=fixtures.StubBriefingGateway(),
    )
    transport = httpx.ASGITransport(app=container.app)
    bearer = {"Authorization": "Bearer dev-chameidor-fixture-token"}
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            created = await client.post(
                "/watches",
                json={
                    "name": "Coffee",
                    "concern": "coffee",
                    "criteria": [{"attribute": "price", "operator": "lte", "value": 80}],
                    "triggers": [{"type": "new"}],
                    "sources": ["shop-a"],
                },
            )
            assert created.status_code == 201, created.text
            watch_id = created.json()["id"]
            subscription_id = created.json()["subscriptions"][0]["id"]

            clock.instant = NOW
            assert (await client.post("/sweep")).status_code == 401
            assert (await client.post("/sweep", headers={"Authorization": "Bearer wrong"})).status_code == 401
            response = await client.post("/sweep", headers=bearer)
            assert response.status_code == 200, response.text
            assert response.json() == {"scanned": 1, "succeeded": 1, "failed": 0}
            scans = (await client.get("/scans", params={"subscription_id": subscription_id})).json()
            assert len(scans) == 1

            assert (await client.post(f"/watches/{watch_id}/pause")).status_code == 200
            clock.instant = datetime.datetime(2026, 12, 29, 6, 0, 5, tzinfo=datetime.UTC)
            paused_tick = await client.post("/sweep", headers=bearer)
            assert paused_tick.json() == {"scanned": 0, "succeeded": 0, "failed": 0}

            assert (await client.post(f"/watches/{watch_id}/resume")).status_code == 200
            resumed_tick = await client.post("/sweep", headers=bearer)
            assert resumed_tick.json() == {"scanned": 1, "succeeded": 1, "failed": 0}

            assert (await client.post(f"/subscriptions/{subscription_id}/retire")).status_code == 200
            clock.instant = datetime.datetime(2026, 12, 30, 6, 0, 5, tzinfo=datetime.UTC)
            retired_tick = await client.post("/sweep", headers=bearer)
            assert retired_tick.json() == {"scanned": 0, "succeeded": 0, "failed": 0}

            assert (await client.post(f"/subscriptions/{subscription_id}/resume")).status_code == 200
            resumed_subscription_tick = await client.post("/sweep", headers=bearer)
            assert resumed_subscription_tick.json() == {"scanned": 1, "succeeded": 1, "failed": 0}
            scans = (await client.get("/scans", params={"subscription_id": subscription_id})).json()
            assert len(scans) == 3
    finally:
        await container.aclose()


async def test_the_container_wires_nuvemshop_from_the_configured_source_base_url(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    base_url = fixtures.register_nuvemshop_store(httpserver)
    settings.sources.base_urls["shop-a"] = base_url
    clock = fixtures.MutableClock(NOW)
    container = application_container.Container(settings, clock=clock)
    try:
        await _seed_subscriptions(container, now=NOW)

        summary = await container.sweep_service.run()

        assert summary == sweep_model.SweepSummary(scanned=1, succeeded=1, failed=0)
        scan = (await fixtures.query_rows(container, "SELECT * FROM scan WHERE subscription_id = 1"))[0]
        assert scan["status"] == "SUCCESS"
        assert scan["coverage"] == "PARTIAL"
        observations = await fixtures.query_rows(container, "SELECT id FROM observation")
        assert len(observations) == 3
    finally:
        await container.aclose()
