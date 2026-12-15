from threading import Event
from unittest.mock import Mock

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import create_application
from app.worker import Worker


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setenv("ROUNDS_WEB_ORIGIN", "http://web:3000")
    monkeypatch.setenv("ROUNDS_SERVICE_TOKEN", "test-token")
    monkeypatch.delenv("ROUNDS_EMBEDDED_WORKER", raising=False)
    monkeypatch.delenv("ROUNDS_WORKER_SWEEP_SECONDS", raising=False)


def run_steps(monkeypatch, steps, embedded=True):
    worker = Worker(embedded=embedded)
    waits = []
    actions = iter(steps)

    def tick(client, pool):
        action = next(actions)
        if isinstance(action, Exception):
            raise action
        if action == "stop":
            worker.stop()
            return 0
        return action

    monkeypatch.setattr(worker, "claim_and_process", tick)
    monkeypatch.setattr(worker.wake, "wait", waits.append)
    worker.drain(None, None)
    assert list(actions) == []
    return waits


def test_empty_queue_checks_once_per_hour_and_drains_immediately(monkeypatch):
    assert run_steps(monkeypatch, [None] * 24 + [0, 0, 10, 0, None, "stop"]) == [3600] * 24 + [10, 3600]


def test_standalone_backs_off_and_resets_after_job(monkeypatch):
    assert run_steps(monkeypatch, [None] * 4 + [0, None, "stop"], False) == [2, 4, 8, 16, 2]


def test_transport_errors_back_off_and_recover(monkeypatch):
    error = httpx.ConnectError("offline")
    assert run_steps(monkeypatch, [error] * 12 + [0, error, "stop"]) == [
        5, 10, 20, 40, 80, 160, 320, 640, 1280, 2560, 3600, 3600, 5]


def test_schedule_and_authentication():
    worker = Worker(embedded=True)
    responses = iter([10, 0, 99999, None])

    def respond(request):
        assert request.url.path == "/api/v2/jobs/claim"
        assert request.headers["x-rounds-service"] == "test-token"
        return httpx.Response(200, json={"job": None, "nextCheckSeconds": next(responses)})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert [worker.claim_and_process(client, None) for _ in range(4)] == [10, 1, 3600, None]


def test_disabled_worker_rejects_wake():
    with TestClient(create_application()) as client:
        assert client.post("/api/v1/jobs/wake", headers={"X-Rounds-Service": "test-token"}).status_code == 503


def test_wake_during_claim_survives_empty_response(monkeypatch):
    started, release, reclaimed = Event(), Event(), Event()
    monkeypatch.setenv("ROUNDS_EMBEDDED_WORKER", "1")

    def claim(self, client, pool):
        if started.is_set():
            reclaimed.set()
        else:
            started.set()
            release.wait(3)
        return None

    monkeypatch.setattr(Worker, "claim_and_process", claim)
    app = create_application()
    with TestClient(app) as client:
        worker = app.state.worker
        assert started.wait(3)
        for headers in ({}, {"X-Rounds-Service": "wrong"}):
            assert client.post("/api/v1/jobs/wake", headers=headers).status_code == 401
        assert not worker.wake.is_set()
        assert client.post("/api/v1/jobs/wake", headers={"X-Rounds-Service": "test-token"}).status_code == 204
        release.set()
        assert reclaimed.wait(3)
    assert not worker.thread.is_alive()


def test_invalid_interval_rejected(monkeypatch):
    monkeypatch.setenv("ROUNDS_WORKER_SWEEP_SECONDS", "0")
    with pytest.raises(ValueError):
        Worker(embedded=True)
