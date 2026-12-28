"""Hermes watcher-brief webhook gateway: JSON body, Standard Webhooks HMAC signature."""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json

import httpx

from olheidor.usecase.briefing import gateway as briefing_port
from olheidor.usecase.briefing import model as briefing_model

MAX_BODY_BYTES = 1_048_576


class HermesBriefingGateway:
    def __init__(self, client: httpx.AsyncClient, *, url: str, secret: str) -> None:
        self._client = client
        self._url = url
        self._secret = secret

    async def send(self, briefing: briefing_model.Briefing, *, sent_at: datetime.datetime) -> None:
        """POST the composed briefing signed with Standard Webhooks HMAC headers.

        The Hermes route is pinned to `generic`, which accepts Standard Webhooks; the
        `webhook-id` carries the derived X-Request-ID so Hermes dedupes a repeated replay
        on the signed delivery identity.

        Args:
            briefing: The composed briefing to deliver.
            sent_at: The send time whose Unix seconds sign the body and bound replay.

        Raises:
            BriefingDeliveryError: If the body exceeds 1 MB, the route answers non-2xx or the request fails.
        """
        body = _body(briefing)
        if len(body) > MAX_BODY_BYTES:
            msg = "hermes briefing body exceeds 1 MB"
            raise briefing_port.BriefingDeliveryError(msg)
        request_id = briefing.request_id
        timestamp = str(_unix_seconds(sent_at))
        signature = base64.b64encode(
            hmac.new(
                self._secret.encode("utf-8"),
                f"{request_id}.{timestamp}.".encode() + body,
                hashlib.sha256,
            ).digest()
        ).decode("ascii")
        headers = {
            "Content-Type": "application/json",
            "X-Request-ID": request_id,
            "webhook-id": request_id,
            "webhook-timestamp": timestamp,
            "webhook-signature": f"v1,{signature}",
        }
        try:
            response = await self._client.post(self._url, content=body, headers=headers)
        except httpx.HTTPError as error:
            msg = f"hermes briefing request failed: {error}"
            raise briefing_port.BriefingDeliveryError(msg) from error
        if not response.is_success:
            msg = f"hermes briefing rejected with status {response.status_code}"
            raise briefing_port.BriefingDeliveryError(msg)


def _body(briefing: briefing_model.Briefing) -> bytes:
    payload = briefing_model.briefing_payload(briefing)
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def _unix_seconds(instant: datetime.datetime) -> int:
    return int(briefing_model.as_utc(instant).timestamp())
