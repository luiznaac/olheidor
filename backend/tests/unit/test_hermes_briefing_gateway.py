"""Hermes briefing gateway: generic V2 signing, derived request id and failure mapping."""

from __future__ import annotations

import base64
import datetime
import decimal
import hashlib
import hmac
import json

import httpx
import pytest
import pytest_httpserver
import werkzeug

from olheidor.application import settings as application_settings
from olheidor.gateway.hermes import briefing_gateway
from olheidor.usecase.briefing import gateway as briefing_gateway_port
from olheidor.usecase.briefing import model as briefing_model
from olheidor.usecase.commons import exceptions
from olheidor.usecase.hits import model as hits_model
from olheidor.usecase.sweep import model as sweep_model
from olheidor.usecase.watch import model as watch_model
from tests import fixtures

AT = datetime.datetime(2026, 12, 28, 6, 0, 5, tzinfo=datetime.UTC)
SECRET = "watcher-webhook-test-secret"


def _briefing() -> briefing_model.Briefing:
    hit = hits_model.Hit(
        entity_id=1,
        source_entity_id="entity-1",
        url="https://shop.example/1",
        title="Bixo 1 kg",
        observation_id=1,
        triggers=(
            watch_model.Trigger(type="new"),
            watch_model.Trigger(type="drop", attribute="price", percent=decimal.Decimal("10")),
        ),
        values={"price": fixtures.money_value("155.72")},
        drop_amount=decimal.Decimal("34.18"),
        drop_percent=decimal.Decimal("18.00"),
        standing_discount_percent=decimal.Decimal("18.00"),
    )
    evaluation = hits_model.ScanEvaluation(
        scan_id=1,
        subscription_id=1,
        source_slug="shop-a",
        hits=(hit,),
        suspects=(),
        remainder=(),
        unmatched_criteria=0,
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
                evaluation=evaluation,
            ),
        ),
    )
    briefing = briefing_model.compose_briefing(report)
    assert briefing is not None
    return briefing


async def test_posts_a_standard_webhooks_signed_payload_with_the_derived_request_id(
    httpserver: pytest_httpserver.HTTPServer,
) -> None:
    briefing = _briefing()
    captured: dict[str, object] = {}

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        body = request.data
        webhook_id = request.headers["webhook-id"]
        timestamp = request.headers["webhook-timestamp"]
        expected_signature = "v1," + base64.b64encode(
            hmac.new(
                SECRET.encode("utf-8"),
                f"{webhook_id}.{timestamp}.".encode() + body,
                hashlib.sha256,
            ).digest()
        ).decode("ascii")
        captured["path"] = request.path
        captured["method"] = request.method
        captured["content_type"] = request.headers.get("Content-Type")
        captured["request_id"] = request.headers.get("X-Request-ID")
        captured["webhook_id"] = webhook_id
        captured["timestamp"] = timestamp
        captured["signature"] = request.headers.get("webhook-signature")
        captured["expected_signature"] = expected_signature
        captured["legacy_signature"] = request.headers.get("X-Webhook-Signature-V2")
        captured["body"] = body
        captured["json"] = request.get_json(force=True)
        return werkzeug.Response(
            json.dumps({"status": "delivered"}),
            status=200,
            content_type="application/json",
        )

    httpserver.expect_request("/webhooks/watcher-brief", method="POST").respond_with_handler(handler)
    async with httpx.AsyncClient() as client:
        gateway = briefing_gateway.HermesBriefingGateway(
            client,
            url=httpserver.url_for("/webhooks/watcher-brief"),
            secret=SECRET,
        )
        await gateway.send(briefing, sent_at=AT)

    assert captured["path"] == "/webhooks/watcher-brief"
    assert captured["method"] == "POST"
    assert str(captured["content_type"]).startswith("application/json")
    assert captured["request_id"] == briefing.request_id
    assert captured["webhook_id"] == briefing.request_id
    assert captured["timestamp"] == str(int(AT.timestamp()))
    assert captured["signature"] == captured["expected_signature"]
    assert captured["legacy_signature"] is None
    payload = captured["json"]
    assert isinstance(payload, dict)
    assert payload["watch"] == "Coffee"
    assert payload["scan_time"] == "2026-12-28T06:00:05Z"
    assert payload["sentence"] == briefing.sentence
    assert payload["groups"] == [
        {
            "source": "Shop A",
            "source_slug": "shop-a",
            "count": 1,
            "hits": [
                {
                    "title": "Bixo 1 kg",
                    "url": "https://shop.example/1",
                    "entity_id": 1,
                    "source_entity_id": "entity-1",
                    "price": "155.72",
                    "triggers": ["new", "drop"],
                    "drop_amount": "34.18",
                    "drop_percent": "18",
                    "standing_discount_percent": "18",
                    "line": "• [Bixo 1 kg](https://shop.example/1) · R$ 155,72 · new · 18% off list",
                }
            ],
        }
    ]
    assert payload["text"] == briefing.text
    assert payload["parts"] == list(briefing.parts)


async def test_a_non_2xx_answer_raises_the_delivery_error(httpserver: pytest_httpserver.HTTPServer) -> None:
    httpserver.expect_request("/webhooks/watcher-brief", method="POST").respond_with_response(
        werkzeug.Response("{}", status=502, content_type="application/json")
    )
    async with httpx.AsyncClient() as client:
        gateway = briefing_gateway.HermesBriefingGateway(
            client,
            url=httpserver.url_for("/webhooks/watcher-brief"),
            secret=SECRET,
        )

        with pytest.raises(briefing_gateway_port.BriefingDeliveryError, match="502"):
            await gateway.send(_briefing(), sent_at=AT)


async def test_a_transport_error_raises_the_delivery_error() -> None:
    def raiser(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(raiser)) as client:
        gateway = briefing_gateway.HermesBriefingGateway(
            client,
            url="http://hermes.invalid/webhooks/watcher-brief",
            secret=SECRET,
        )

        with pytest.raises(briefing_gateway_port.BriefingDeliveryError):
            await gateway.send(_briefing(), sent_at=AT)


async def test_a_body_over_one_megabyte_is_rejected_before_posting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(briefing_gateway, "MAX_BODY_BYTES", 10)

    def raiser(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the oversized briefing must not be posted")

    async with httpx.AsyncClient(transport=httpx.MockTransport(raiser)) as client:
        gateway = briefing_gateway.HermesBriefingGateway(
            client,
            url="http://hermes.invalid/webhooks/watcher-brief",
            secret=SECRET,
        )

        with pytest.raises(briefing_gateway_port.BriefingDeliveryError, match="1 MB"):
            await gateway.send(_briefing(), sent_at=AT)


def test_the_briefing_secret_is_a_dev_fixture_and_required_in_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WATCHER_WEBHOOK_SECRET", raising=False)

    dev = application_settings.Settings(_env_file=None, app_env="dev")
    prod = application_settings.Settings(_env_file=None, app_env="prod")

    assert dev.briefing_webhook_secret == "dev-watcher-webhook-fixture-secret"
    with pytest.raises(exceptions.ConfigurationError):
        _ = prod.briefing_webhook_secret
