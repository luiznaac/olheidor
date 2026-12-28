"""Briefing delivery over real MySQL and a signed Hermes stub: one POST per watch scan."""

from __future__ import annotations

import base64
import datetime
import decimal
import hashlib
import hmac
import json
from collections.abc import Sequence

import pytest_httpserver
import werkzeug

from olheidor.application import container as application_container
from olheidor.application import settings as application_settings
from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.observation import adapter as source_adapter
from olheidor.usecase.observation import model as observation_model
from olheidor.usecase.sweep import model as sweep_model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures

SECRET = "watcher-webhook-integration-secret"
AT = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)
NEXT_DAY = datetime.datetime(2026, 12, 29, 6, 0, 5, tzinfo=datetime.UTC)
SHOP_A = observation_model.SourceDescriptor(slug="shop-a", name="Shop A", platform="nuvemshop")
SHOP_B = observation_model.SourceDescriptor(slug="shop-b", name="Shop B", platform="vtex")
SHOP_C = observation_model.SourceDescriptor(slug="shop-c", name="Shop C", platform="custom")


class HermesStub:
    def __init__(self, *, fail_status: int | None = None) -> None:
        self.fail_status = fail_status
        self.requests: list[dict[str, object]] = []
        self.posted: list[dict[str, object]] = []
        self.duplicates = 0
        self._seen_request_ids: set[str] = set()

    def handler(self, request: werkzeug.Request) -> werkzeug.Response:
        body = request.data
        request_id = request.headers.get("X-Request-ID", "")
        webhook_id = request.headers.get("webhook-id", "")
        timestamp = request.headers.get("webhook-timestamp", "")
        signature = request.headers.get("webhook-signature", "")
        expected = "v1," + base64.b64encode(
            hmac.new(
                SECRET.encode("utf-8"),
                f"{webhook_id}.{timestamp}.".encode() + body,
                hashlib.sha256,
            ).digest()
        ).decode("ascii")
        valid_signature = hmac.compare_digest(signature, expected) and request_id == webhook_id
        self.requests.append(
            {
                "request_id": request_id,
                "webhook_id": webhook_id,
                "timestamp": timestamp,
                "valid_signature": valid_signature,
                "body": body,
            }
        )
        if not valid_signature:
            return werkzeug.Response("{}", status=404, content_type="application/json")
        if self.fail_status is not None:
            return werkzeug.Response("{}", status=self.fail_status, content_type="application/json")
        if webhook_id in self._seen_request_ids:
            self.duplicates += 1
            return werkzeug.Response(
                json.dumps({"status": "duplicate"}),
                status=200,
                content_type="application/json",
            )
        self._seen_request_ids.add(webhook_id)
        self.posted.append({"request_id": request_id, "payload": request.get_json(force=True)})
        return werkzeug.Response(
            json.dumps({"status": "delivered"}),
            status=200,
            content_type="application/json",
        )


def _settings(
    settings: application_settings.Settings, httpserver: pytest_httpserver.HTTPServer
) -> application_settings.Settings:
    return application_settings.Settings(
        _env_file=None,
        app_env="test",
        mysql=settings.mysql.model_dump(),
        gateways=application_settings.GatewaysConfig(
            hermes=application_settings.HermesGatewayConfig(
                url=httpserver.url_for("/webhooks/watcher-brief"),
            )
        ),
        watcher_webhook_secret=SECRET,
    )


class ScriptedPriceAdapter:
    def __init__(
        self,
        descriptor: observation_model.SourceDescriptor,
        readings: Sequence[dict[str, tuple[str, str]]],
    ) -> None:
        self._descriptor = descriptor
        self._readings = list(readings)
        self.read_calls = 0

    @property
    def descriptor(self) -> observation_model.SourceDescriptor:
        return self._descriptor

    @property
    def attributes(self) -> tuple[observation_model.AttributeDefinition, ...]:
        return (observation_model.AttributeDefinition("price", "Price", observation_model.ValueType.MONEY, "BRL"),)

    @property
    def read_path(self) -> str:
        return "/stub"

    async def read(self, criteria: object = ()) -> observation_model.SourceSnapshot:
        del criteria
        reading = self._readings[self.read_calls]
        self.read_calls += 1
        entities = tuple(
            observation_model.EntityObservation(
                source_entity_id=entity_id,
                url=f"https://{self._descriptor.slug}.example/{entity_id}",
                title=title,
                values=(
                    observation_model.AttributeValue(
                        "price",
                        observation_model.TypedValue(money=decimal.Decimal(price)),
                    ),
                ),
            )
            for entity_id, (title, price) in reading.items()
        )
        return observation_model.SourceSnapshot(entities=entities, declared_total=len(entities))


class NeighbourhoodOnlyAdapter:
    def __init__(self, descriptor: observation_model.SourceDescriptor, entities: int) -> None:
        self._descriptor = descriptor
        self._entities = entities

    @property
    def descriptor(self) -> observation_model.SourceDescriptor:
        return self._descriptor

    @property
    def attributes(self) -> tuple[observation_model.AttributeDefinition, ...]:
        return (
            observation_model.AttributeDefinition(
                "neighbourhood",
                "Neighbourhood",
                observation_model.ValueType.ENUM,
            ),
        )

    @property
    def read_path(self) -> str:
        return "/stub"

    async def read(self, criteria: object = ()) -> observation_model.SourceSnapshot:
        del criteria
        return observation_model.SourceSnapshot(
            entities=tuple(
                observation_model.EntityObservation(
                    source_entity_id=f"listing-{index}",
                    url=f"https://shop-b.example/listing-{index}",
                    title=f"Listing {index}",
                    values=(
                        observation_model.AttributeValue(
                            "neighbourhood",
                            observation_model.TypedValue(enum="Batel"),
                        ),
                    ),
                )
                for index in range(1, self._entities + 1)
            ),
            declared_total=self._entities,
        )


class Resolver:
    def __init__(self, adapters: dict[str, object]) -> None:
        self._adapters = adapters

    def resolve(self, source: observation_model.SourceDescriptor) -> object:
        return self._adapters[source.slug]


def _watch_definition(
    *,
    name: str,
    sources: tuple[str, ...],
    triggers: tuple[watch_model.Trigger, ...],
) -> watch_model.WatchDefinition:
    return watch_model.WatchDefinition(
        name=name,
        concern="coffee",
        criteria=(
            watch_model.Criterion(
                attribute="price",
                operator="lte",
                value=decimal.Decimal("500"),
            ),
        ),
        triggers=triggers,
        sources=sources,
    )


async def test_a_watch_with_hits_posts_one_signed_briefing_with_ordered_hits_and_a_zero_header(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    stub = HermesStub()
    httpserver.expect_request("/webhooks/watcher-brief", method="POST").respond_with_handler(stub.handler)
    shop_a = ScriptedPriceAdapter(
        SHOP_A,
        [
            {"entity-1": ("Zeta drop", "100.00"), "entity-2": ("Steady", "100.00")},
            {
                "entity-1": ("Zeta drop", "70.00"),
                "entity-2": ("Steady", "100.00"),
                "entity-3": ("Alpha new", "50.00"),
            },
        ],
    )
    shop_b = ScriptedPriceAdapter(SHOP_B, [{}, {}])
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    container = application_container.Container(
        _settings(settings, httpserver),
        clock=clock,
        source_adapters=Resolver({"shop-a": shop_a, "shop-b": shop_b}),
    )
    try:
        watch = await container.watch_service.create_watch(
            _watch_definition(
                name="Coffee",
                sources=("shop-a", "shop-b"),
                triggers=(
                    watch_model.Trigger(type="new"),
                    watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("10")),
                ),
            )
        )
        clock.instant = AT
        await container.sweep_service.run()

        assert len(stub.posted) == 1
        first = stub.posted[0]
        first_payload = first["payload"]
        assert isinstance(first_payload, dict)
        assert first["request_id"] == briefing_model.briefing_request_id(watch.id, AT)
        assert first_payload["watch"] == "Coffee"
        assert first_payload["scan_time"] == "2026-12-28T06:00:05Z"
        assert first_payload["sentence"] == "2 hits across 1 source: 2 new listings."
        first_groups = first_payload["groups"]
        assert isinstance(first_groups, list)
        assert [group["source"] for group in first_groups] == ["Shop A", "Shop B"]
        assert first_groups[1]["count"] == 0
        assert "Shop B · 0" in first_payload["text"]
        assert all(request["valid_signature"] is True for request in stub.requests)

        stub.posted.clear()
        stub.requests.clear()
        clock.instant = NEXT_DAY
        await container.sweep_service.run()

        assert len(stub.posted) == 1
        second = stub.posted[0]
        second_payload = second["payload"]
        assert isinstance(second_payload, dict)
        assert second_payload["sentence"] == "2 hits across 1 source: 1 drop, 1 new listing."
        groups = second_payload["groups"]
        assert isinstance(groups, list)
        hits = groups[0]["hits"]
        assert [hit["title"] for hit in hits] == ["Zeta drop", "Alpha new"]
        assert hits[0]["triggers"] == ["drop"]
        assert hits[1]["triggers"] == ["new"]
        assert stub.duplicates == 0
        errors = await fixtures.query_rows(container, "SELECT id FROM briefing_error")
        assert errors == []
    finally:
        await container.aclose()


async def test_zero_hits_posts_nothing(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    stub = HermesStub()
    httpserver.expect_request("/webhooks/watcher-brief", method="POST").respond_with_handler(stub.handler)
    shop_a = ScriptedPriceAdapter(SHOP_A, [{"entity-1": ("Steady", "100.00")}])
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    container = application_container.Container(
        _settings(settings, httpserver),
        clock=clock,
        source_adapters=Resolver({"shop-a": shop_a}),
    )
    try:
        await container.watch_service.create_watch(
            _watch_definition(
                name="Drops only",
                sources=("shop-a",),
                triggers=(watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("10")),),
            )
        )
        clock.instant = AT
        summary = await container.sweep_service.run()

        assert summary == sweep_model.SweepSummary(scanned=1, succeeded=1, failed=0)
        assert stub.requests == []
        assert stub.posted == []
        assert await fixtures.query_rows(container, "SELECT id FROM briefing_error") == []
    finally:
        await container.aclose()


async def test_a_failed_post_records_exactly_one_error_row_and_does_not_retry(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    stub = HermesStub(fail_status=502)
    httpserver.expect_request("/webhooks/watcher-brief", method="POST").respond_with_handler(stub.handler)
    shop_a = ScriptedPriceAdapter(SHOP_A, [{"entity-1": ("Bixo 1 kg", "155.72")}])
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    container = application_container.Container(
        _settings(settings, httpserver),
        clock=clock,
        source_adapters=Resolver({"shop-a": shop_a}),
    )
    try:
        watch = await container.watch_service.create_watch(
            _watch_definition(
                name="Coffee",
                sources=("shop-a",),
                triggers=(watch_model.Trigger(type="new"),),
            )
        )
        clock.instant = AT
        summary = await container.sweep_service.run()

        assert summary == sweep_model.SweepSummary(scanned=1, succeeded=1, failed=0)
        assert len(stub.requests) == 1
        rows = await fixtures.query_rows(
            container,
            "SELECT watch_id, request_id, error_message, created_at FROM briefing_error",
        )
        assert len(rows) == 1
        row = rows[0]
        assert row["watch_id"] == watch.id
        assert row["request_id"] == briefing_model.briefing_request_id(watch.id, AT)
        assert "502" in str(row["error_message"])
        assert row["created_at"] == datetime.datetime(2026, 12, 28, 6, 0, 5)
        scans = await fixtures.query_rows(container, "SELECT status, hit_count FROM scan")
        assert [(scan["status"], scan["hit_count"]) for scan in scans] == [("SUCCESS", 1)]
    finally:
        await container.aclose()


async def test_a_repeated_request_id_returns_200_and_posts_nothing(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    stub = HermesStub()
    httpserver.expect_request("/webhooks/watcher-brief", method="POST").respond_with_handler(stub.handler)
    clock = fixtures.MutableClock(AT)
    container = application_container.Container(_settings(settings, httpserver), clock=clock)
    try:
        hit = hits_model.Hit(
            entity_id=1,
            source_entity_id="entity-1",
            url="https://shop-a.example/entity-1",
            title="Bixo 1 kg",
            observation_id=1,
            triggers=(watch_model.Trigger(type="new"),),
            values={"price": fixtures.money_value("155.72")},
        )
        report = briefing_model.WatchScanReport(
            watch_id=7,
            watch_name="Coffee",
            scan_time=AT,
            sources=(
                briefing_model.SourceScanReport(
                    source_slug="shop-a",
                    source_name="Shop A",
                    status=sweep_model.ScanStatus.SUCCESS,
                    error_message=None,
                    evaluation=hits_model.ScanEvaluation(
                        scan_id=1,
                        subscription_id=1,
                        source_slug="shop-a",
                        hits=(hit,),
                        suspects=(),
                        remainder=(),
                        unmatched_criteria=0,
                    ),
                ),
            ),
        )

        await container.briefing_delivery.deliver(report)
        clock.instant = AT + datetime.timedelta(seconds=120)
        await container.briefing_delivery.deliver(report)

        assert len(stub.requests) == 2
        assert stub.requests[0]["request_id"] == stub.requests[1]["request_id"]
        assert stub.requests[0]["webhook_id"] == stub.requests[1]["webhook_id"]
        assert stub.requests[0]["request_id"] == briefing_model.briefing_request_id(7, AT)
        assert stub.requests[0]["timestamp"] != stub.requests[1]["timestamp"]
        assert all(request["valid_signature"] is True for request in stub.requests)
        assert len(stub.posted) == 1
        assert stub.duplicates == 1
        assert await fixtures.query_rows(container, "SELECT id FROM briefing_error") == []
    finally:
        await container.aclose()


async def test_health_footer_names_a_failed_source_and_the_unmatched_criterion_remainder(
    settings: application_settings.Settings,
    watch_database: object,
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    stub = HermesStub()
    httpserver.expect_request("/webhooks/watcher-brief", method="POST").respond_with_handler(stub.handler)
    clock = fixtures.MutableClock(datetime.datetime(2026, 12, 28, 5, 0, tzinfo=datetime.UTC))
    container = application_container.Container(
        _settings(settings, httpserver),
        clock=clock,
        source_adapters=Resolver(
            {
                "shop-a": fixtures.StubSourceAdapter(SHOP_A, entities=1, declared_total=1),
                "shop-b": NeighbourhoodOnlyAdapter(SHOP_B, entities=2),
                "shop-c": fixtures.StubSourceAdapter(
                    SHOP_C,
                    error=source_adapter.SourceReadError("store unreachable"),
                ),
            }
        ),
    )
    try:
        await container.watch_service.create_watch(
            _watch_definition(
                name="Coffee",
                sources=("shop-a", "shop-b", "shop-c"),
                triggers=(watch_model.Trigger(type="new"),),
            )
        )
        clock.instant = AT
        await container.sweep_service.run()

        assert len(stub.posted) == 1
        payload = stub.posted[0]["payload"]
        assert isinstance(payload, dict)
        assert [group["source"] for group in payload["groups"]] == ["Shop A", "Shop B"]
        assert payload["health"] == [
            "Shop B could not match price for 2 entities",
            "Shop C failed: store unreachable",
        ]
        assert "Shop B · 0" in payload["text"]
        assert "Health" in payload["text"]
        assert "Shop B could not match price for 2 entities" in payload["text"]
        assert "Shop C failed: store unreachable" in payload["text"]
    finally:
        await container.aclose()
