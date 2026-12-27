"""The watch edit surface end to end: revisions, subscriptions, scans and reads."""

from __future__ import annotations

import datetime
import decimal

import httpx
import sqlalchemy as sa

from olheidor.application.container import Container


def _payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "Coffee beans",
        "concern": "coffee",
        "criteria": [
            {"attribute": "price", "operator": "lte", "value": 80},
            {"attribute": "rooms", "operator": "gte", "value": 2},
        ],
        "triggers": [
            {"type": "new"},
            {"type": "drop", "attribute": "price", "percent": 10},
            {"type": "below", "attribute": "price", "value": 50},
        ],
        "sources": ["shop-a", "shop-b"],
    }
    payload.update(overrides)
    return payload


def _parse(instant: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(instant)


async def test_watch_create_and_edit_leave_revision_rows_that_read_back(
    client: httpx.AsyncClient,
    container: Container,
    watch_database: object,
) -> None:
    created_response = await client.post("/watches", json=_payload())
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    watch_id = created["id"]

    assert created["paused"] is False
    revision = created["revision"]
    assert revision["revision"] == 1
    assert revision["name"] == "Coffee beans"
    assert revision["concern"] == "coffee"
    assert revision["criteria"] == [
        {"attribute": "price", "operator": "lte", "value": 80.0},
        {"attribute": "rooms", "operator": "gte", "value": 2},
    ]
    assert revision["triggers"] == [
        {"type": "new", "attribute": None, "percent": None, "value": None},
        {"type": "drop", "attribute": "price", "percent": 10.0, "value": None},
        {"type": "below", "attribute": "price", "percent": None, "value": 50.0},
    ]
    by_slug = {sub["source_slug"]: sub for sub in created["subscriptions"]}
    assert set(by_slug) == {"shop-a", "shop-b"}
    assert all(sub["state"] == "active" for sub in by_slug.values())
    first_scan_at = _parse(by_slug["shop-a"]["next_scan_at"])
    assert (first_scan_at.hour, first_scan_at.minute) == (6, 0)

    detail = (await client.get(f"/watches/{watch_id}")).json()
    assert detail == created
    listed_watches = (await client.get("/watches")).json()
    assert [row["id"] for row in listed_watches] == [watch_id]

    edited_response = await client.put(
        f"/watches/{watch_id}",
        json=_payload(
            name="Single origin",
            criteria=[{"attribute": "price", "operator": "lte", "value": 70}],
            triggers=[{"type": "drop", "attribute": "price", "percent": 15}],
            sources=["shop-b", "shop-c"],
        ),
    )
    assert edited_response.status_code == 200, edited_response.text
    edited = edited_response.json()
    assert edited["revision"]["revision"] == 2
    assert edited["revision"]["name"] == "Single origin"
    assert edited["revision"]["criteria"] == [{"attribute": "price", "operator": "lte", "value": 70.0}]
    assert edited["revision"]["triggers"] == [
        {"type": "drop", "attribute": "price", "percent": 15.0, "value": None},
    ]
    edited_by_slug = {sub["source_slug"]: sub for sub in edited["subscriptions"]}
    assert edited_by_slug["shop-a"]["state"] == "retired"
    assert edited_by_slug["shop-b"]["state"] == "active"
    assert edited_by_slug["shop-b"]["next_scan_at"] == by_slug["shop-b"]["next_scan_at"]
    assert edited_by_slug["shop-c"]["state"] == "active"
    new_scan_at = _parse(edited_by_slug["shop-c"]["next_scan_at"])
    assert (new_scan_at.hour, new_scan_at.minute) == (6, 0)

    revisions_response = await client.get(f"/watches/{watch_id}/revisions")
    assert revisions_response.status_code == 200
    revisions = revisions_response.json()
    assert [row["revision"] for row in revisions] == [1, 2]
    assert revisions[0]["name"] == "Coffee beans"
    assert revisions[0]["criteria"] == [
        {"attribute": "price", "operator": "lte", "value": 80.0},
        {"attribute": "rooms", "operator": "gte", "value": 2},
    ]
    reread = (await client.get(f"/watch-revisions/{revisions[0]['id']}")).json()
    assert reread == revisions[0]
    assert _parse(revisions[0]["created_at"]) <= _parse(revisions[1]["created_at"])

    before_readd = datetime.datetime.now(datetime.UTC)
    readded_response = await client.put(
        f"/watches/{watch_id}",
        json=_payload(
            name="Single origin",
            criteria=[{"attribute": "price", "operator": "lte", "value": 70}],
            triggers=[{"type": "new"}],
            sources=["shop-a", "shop-b", "shop-c"],
        ),
    )
    after_readd = datetime.datetime.now(datetime.UTC)
    assert readded_response.status_code == 200
    readded_by_slug = {sub["source_slug"]: sub for sub in readded_response.json()["subscriptions"]}
    assert readded_by_slug["shop-a"]["state"] == "active"
    readded_scan_at = _parse(readded_by_slug["shop-a"]["next_scan_at"])
    assert before_readd <= readded_scan_at <= after_readd

    async with container.engine.connect() as conn:
        revision_rows = (
            await conn.execute(
                sa.text("SELECT revision, name FROM watch_revision WHERE watch_id = :watch_id ORDER BY revision"),
                {"watch_id": watch_id},
            )
        ).all()
        criterion_rows = (
            await conn.execute(
                sa.text(
                    "SELECT wr.revision, a.code, c.operator, c.money_value "
                    "FROM criterion c "
                    "JOIN watch_revision wr ON wr.id = c.watch_revision_id "
                    "JOIN attribute a ON a.id = c.attribute_id "
                    "WHERE wr.watch_id = :watch_id AND wr.revision = 2"
                ),
                {"watch_id": watch_id},
            )
        ).all()

    assert [(row.revision, row.name) for row in revision_rows] == [
        (1, "Coffee beans"),
        (2, "Single origin"),
        (3, "Single origin"),
    ]
    assert [(row.code, row.operator, row.money_value) for row in criterion_rows] == [
        ("price", "lte", decimal.Decimal("70.00")),
    ]


async def test_pause_resume_retire_resume_and_subscription_scan_reads(
    client: httpx.AsyncClient,
    container: Container,
    watch_database: object,
) -> None:
    created = (await client.post("/watches", json=_payload(triggers=[{"type": "new"}]))).json()
    watch_id = created["id"]
    subscriptions = created["subscriptions"]
    by_slug = {sub["source_slug"]: sub for sub in subscriptions}
    original_next_scan = by_slug["shop-a"]["next_scan_at"]
    await client.post(f"/subscriptions/{by_slug['shop-b']['id']}/retire")

    paused = (await client.post(f"/watches/{watch_id}/pause")).json()
    assert paused["paused"] is True
    paused_by_slug = {sub["source_slug"]: sub for sub in paused["subscriptions"]}
    assert paused_by_slug["shop-a"]["state"] == "paused"
    assert paused_by_slug["shop-a"]["next_scan_at"] == original_next_scan
    assert paused_by_slug["shop-b"]["state"] == "retired"
    assert paused_by_slug["shop-b"]["next_scan_at"] == original_next_scan

    listed = (await client.get("/subscriptions")).json()
    assert {sub["state"] for sub in listed} == {"paused", "retired"}
    assert all(sub["next_scan_at"] == original_next_scan for sub in listed)

    before_resume = datetime.datetime.now(datetime.UTC)
    resumed = (await client.post(f"/watches/{watch_id}/resume")).json()
    after_resume = datetime.datetime.now(datetime.UTC)
    assert resumed["paused"] is False
    resumed_by_slug = {sub["source_slug"]: sub for sub in resumed["subscriptions"]}
    active = resumed_by_slug["shop-a"]
    assert active["state"] == "active"
    assert before_resume <= _parse(active["next_scan_at"]) <= after_resume
    assert resumed_by_slug["shop-b"]["state"] == "retired"
    assert resumed_by_slug["shop-b"]["next_scan_at"] == original_next_scan

    subscription_id = by_slug["shop-a"]["id"]
    before_retire = datetime.datetime.now(datetime.UTC)
    retired = (await client.post(f"/subscriptions/{subscription_id}/retire")).json()
    after_retire = datetime.datetime.now(datetime.UTC)
    assert retired["state"] == "retired"
    assert before_retire <= _parse(retired["retired_at"]) <= after_retire
    assert retired["next_scan_at"] == active["next_scan_at"]

    single = (await client.get(f"/subscriptions/{subscription_id}")).json()
    assert single == retired

    before_resubscribe = datetime.datetime.now(datetime.UTC)
    resubscribed = (await client.post(f"/subscriptions/{subscription_id}/resume")).json()
    after_resubscribe = datetime.datetime.now(datetime.UTC)
    assert resubscribed["state"] == "active"
    assert resubscribed["retired_at"] is None
    assert before_resubscribe <= _parse(resubscribed["next_scan_at"]) <= after_resubscribe

    async with container.engine.begin() as conn:
        await conn.execute(
            sa.text(
                "INSERT INTO scan (subscription_id, started_at, finished_at, duration_ms, status, "
                "coverage, hit_count, error_message) VALUES "
                "(:subscription_id, NOW(6), NOW(6), 1500, 'SUCCESS', 'COMPLETE', 3, NULL)"
            ),
            {"subscription_id": subscription_id},
        )

    scans_response = await client.get("/scans")
    assert scans_response.status_code == 200
    scans = scans_response.json()
    assert len(scans) == 1
    assert scans[0]["subscription_id"] == subscription_id
    assert scans[0]["watch_id"] == watch_id
    assert scans[0]["watch_name"] == "Coffee beans"
    assert scans[0]["source_slug"] == "shop-a"
    assert scans[0]["status"] == "SUCCESS"
    assert scans[0]["coverage"] == "COMPLETE"
    assert scans[0]["hit_count"] == 3
    assert scans[0]["duration_ms"] == 1500

    filtered = (await client.get("/scans", params={"subscription_id": subscription_id})).json()
    assert [row["id"] for row in filtered] == [scans[0]["id"]]
    assert (await client.get("/scans", params={"subscription_id": 999})).json() == []


async def test_catalog_reads_and_invalid_or_missing_requests(
    client: httpx.AsyncClient,
    watch_database: object,
) -> None:
    sources = (await client.get("/sources")).json()
    assert [source["slug"] for source in sources] == ["shop-a", "shop-b", "shop-c"]
    attributes = (await client.get("/attributes")).json()
    assert [(attribute["code"], attribute["value_type"]) for attribute in attributes] == [
        ("price", "money"),
        ("rooms", "integer"),
        ("neighbourhood", "enum"),
        ("area", "area"),
    ]

    invalid = await client.post(
        "/watches",
        json=_payload(triggers=[{"type": "below", "attribute": "price"}]),
    )
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "invalid_argument"

    unknown_source = await client.post("/watches", json=_payload(sources=["missing"]))
    assert unknown_source.status_code == 400

    assert (await client.get("/watches/999")).status_code == 404
    assert (await client.get("/subscriptions/999")).status_code == 404
    assert (await client.get("/watch-revisions/999")).status_code == 404
    assert (await client.post("/watches/999/pause")).status_code == 404
    assert (await client.post("/watches/999/resume")).status_code == 404
    assert (await client.post("/subscriptions/999/retire")).status_code == 404
    assert (await client.post("/subscriptions/999/resume")).status_code == 404
