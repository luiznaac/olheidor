"""Chameidor task registration: the pinned wire contract and the shared sweep task."""

from __future__ import annotations

import json
import pathlib

import httpx
import pytest
import werkzeug
from pytest_httpserver import HTTPServer

from olheidor.gateway.chameidor import tasks as chameidor_tasks
from olheidor.usecase.sweep import gateway, model, registration

_CONTRACT = pathlib.Path(__file__).resolve().parents[3] / "contracts" / "chameidor" / "tasks-periodic-request.json"


class FakeScheduler:
    def __init__(self, tasks: list[model.RegisteredTask] | None = None) -> None:
        self.tasks = list(tasks or [])
        self.registrations: list[model.TaskRegistration] = []

    async def registered_tasks(self) -> list[model.RegisteredTask]:
        return list(self.tasks)

    async def register_periodic(self, registration: model.TaskRegistration) -> None:
        self.registrations.append(registration)


async def test_register_periodic_sends_exactly_the_pinned_request(httpserver: HTTPServer) -> None:
    fixture = json.loads(_CONTRACT.read_text(encoding="utf-8"))
    captured: dict[str, object] = {}

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        captured["authorization"] = request.headers.get("Authorization")
        captured["external_system"] = request.headers.get("X-External-System")
        captured["json"] = request.get_json(force=True)
        return werkzeug.Response(
            json.dumps({"id": 7, "host": fixture["host"], "endpoint": fixture["endpoint"], "cron": fixture["cron"]}),
            status=201,
            content_type="application/json",
        )

    httpserver.expect_request("/tasks/periodic", method="POST").respond_with_handler(handler)
    async with httpx.AsyncClient() as client:
        gateway_client = chameidor_tasks.ChameidorTaskGateway(
            client,
            base_url=httpserver.url_for("/"),
            token="dev-olheidor-fixture-token",
        )
        await gateway_client.register_periodic(
            model.TaskRegistration(
                host=fixture["host"],
                endpoint=fixture["endpoint"],
                cron=fixture["cron"],
            )
        )

    assert captured["json"] == fixture
    assert captured["authorization"] == "Bearer dev-olheidor-fixture-token"
    assert captured["external_system"] is None


async def test_register_periodic_rejects_a_non_2xx_answer(httpserver: HTTPServer) -> None:
    httpserver.expect_request("/tasks/periodic", method="POST").respond_with_response(
        werkzeug.Response("{}", status=502, content_type="application/json")
    )
    async with httpx.AsyncClient() as client:
        gateway_client = chameidor_tasks.ChameidorTaskGateway(client, base_url=httpserver.url_for("/"), token="token")

        with pytest.raises(gateway.TaskRegistrationError):
            await gateway_client.register_periodic(
                model.TaskRegistration(host="localhost:8160", endpoint="/sweep", cron=model.SWEEP_CRON)
            )


async def test_registered_tasks_reads_this_systems_tasks_with_the_bearer_token(httpserver: HTTPServer) -> None:
    captured: dict[str, object] = {}

    def handler(request: werkzeug.Request) -> werkzeug.Response:
        captured["authorization"] = request.headers.get("Authorization")
        captured["created_by"] = request.args.get("created_by")
        captured["limit"] = request.args.get("limit")
        payload = [
            {
                "id": 5,
                "type": "periodic",
                "host": "olheidor:8080",
                "endpoint": "/sweep",
                "cron": "0 6 * * *",
                "status": "WAITING",
                "created_by": "olheidor",
                "created_at": "2026-12-27T10:00:00",
                "executed_at": None,
                "next_execution_at": "2026-12-28T06:00:00",
            }
        ]
        return werkzeug.Response(json.dumps(payload), status=200, content_type="application/json")

    httpserver.expect_request("/tasks", method="GET").respond_with_handler(handler)
    async with httpx.AsyncClient() as client:
        gateway_client = chameidor_tasks.ChameidorTaskGateway(client, base_url=httpserver.url_for("/"), token="token")

        tasks = await gateway_client.registered_tasks()

    assert captured == {"authorization": "Bearer token", "created_by": "olheidor", "limit": "100"}
    assert tasks == [model.RegisteredTask(type="periodic", host="olheidor:8080", endpoint="/sweep", cron="0 6 * * *")]


async def test_ensure_registers_the_one_shared_0600_sweep_task_when_absent() -> None:
    scheduler = FakeScheduler()

    created = await registration.EnsureSweepTask(scheduler, host="olheidor:8080").ensure()

    assert created is True
    assert scheduler.registrations == [
        model.TaskRegistration(host="olheidor:8080", endpoint="/sweep", cron="0 6 * * *")
    ]


async def test_ensure_skips_registration_when_the_periodic_sweep_task_already_exists() -> None:
    scheduler = FakeScheduler(
        [model.RegisteredTask(type="periodic", host="olheidor:8080", endpoint="/sweep", cron="0 6 * * *")]
    )

    created = await registration.EnsureSweepTask(scheduler, host="olheidor:8080").ensure()

    assert created is False
    assert scheduler.registrations == []


async def test_ensure_registers_when_an_existing_periodic_task_has_a_different_cron() -> None:
    scheduler = FakeScheduler(
        [model.RegisteredTask(type="periodic", host="olheidor:8080", endpoint="/sweep", cron="*/5 * * * *")]
    )

    created = await registration.EnsureSweepTask(scheduler, host="olheidor:8080").ensure()

    assert created is True
    assert scheduler.registrations == [
        model.TaskRegistration(host="olheidor:8080", endpoint="/sweep", cron="0 6 * * *")
    ]


async def test_ensure_registers_when_only_a_one_time_task_matches_the_endpoint() -> None:
    scheduler = FakeScheduler(
        [model.RegisteredTask(type="one_time", host="olheidor:8080", endpoint="/sweep", cron=None)]
    )

    created = await registration.EnsureSweepTask(scheduler, host="olheidor:8080").ensure()

    assert created is True
    assert len(scheduler.registrations) == 1
