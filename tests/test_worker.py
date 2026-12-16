from threading import Event

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import create_application, validate_production
from app.worker import Worker


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.delenv("ROUNDS_ENV", raising=False)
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


def test_production_requires_private_services_and_real_configuration(monkeypatch):
    monkeypatch.setenv("ROUNDS_ENV", "production")
    monkeypatch.setenv("ROUNDS_EMBEDDED_WORKER", "1")
    monkeypatch.setenv("ROUNDS_LEGACY_ANALYZE", "0")
    monkeypatch.setenv("ROUNDS_SERVICE_TOKEN", "a" * 48)
    monkeypatch.setattr("app.main.get_api_keys", lambda: ["test-only"])
    validate_production()
    for key, value in [("ROUNDS_WEB_ORIGIN", "https://old.example.invalid"),
                       ("ROUNDS_EMBEDDED_WORKER", "0"), ("ROUNDS_LEGACY_ANALYZE", "1"),
                       ("ROUNDS_SERVICE_TOKEN", "short")]:
        with monkeypatch.context() as scope:
            scope.setenv(key, value)
            with pytest.raises(ValueError):
                validate_production()
    monkeypatch.setattr("app.main.get_api_keys", lambda: [])
    with pytest.raises(ValueError):
        validate_production()


@pytest.mark.parametrize("origin", ["http://dashboard:3434", "http://rounds.internal:8080/",
                                    "https://dashboard.svc.cluster.local"])
def test_worker_resolves_private_origin(monkeypatch, origin):
    monkeypatch.setenv("ROUNDS_ENV", "production")
    monkeypatch.setenv("ROUNDS_WEB_ORIGIN", origin)
    assert Worker().api == origin.rstrip("/") + "/api/v2/jobs"


@pytest.mark.parametrize("origin", ["", "http://localhost:8080", "http://user:pass@private:8080",
                                    "http://api:70000", "https://api.bad.org", "http://api/path",
                                    "http://api?secret=1", "http://old.onrender.com"])
def test_worker_rejects_untrusted_origin(monkeypatch, origin):
    monkeypatch.setenv("ROUNDS_ENV", "production")
    monkeypatch.setenv("ROUNDS_WEB_ORIGIN", origin)
    with pytest.raises(ValueError, match="ROUNDS_WEB_ORIGIN"):
        Worker()


def test_single_container_uses_only_loopback_and_one_panel(monkeypatch):
    monkeypatch.setenv("ROUNDS_ENV", "production")
    monkeypatch.setenv("ROUNDS_WEB_ORIGIN", "http://127.0.0.1:10000")
    with pytest.raises(ValueError):
        Worker()
    monkeypatch.setenv("ROUNDS_SINGLE_CONTAINER", "1")
    worker = Worker(embedded=True)
    assert worker.api == "http://127.0.0.1:10000/api/v2/jobs"
    assert worker.concurrency == 1
    for origin in ("http://web:3000", "http://127.0.0.1", "https://test.onrender.com",
                   "http://localhost:7860", "http://127.0.0.1:3000/path"):
        monkeypatch.setenv("ROUNDS_WEB_ORIGIN", origin)
        with pytest.raises(ValueError):
            Worker()
