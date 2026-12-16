from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_application, validate_production


@pytest.fixture
def cloud(monkeypatch):
    for name, value in {
        "ROUNDS_ENV": "production", "ROUNDS_WORKER_MODE": "vercel",
        "ROUNDS_LEGACY_ANALYZE": "0", "ROUNDS_EMBEDDED_WORKER": "0",
        "ROUNDS_SERVICE_TOKEN": "s" * 48, "SUPABASE_PROJECT_REF": "a" * 20,
        "S3_BUCKET": "rounds-evidence",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr("app.main.get_api_keys", lambda: ["fixture"])
    with TestClient(create_application()) as client:
        yield client


def test_queue_only(cloud, monkeypatch):
    assert cloud.app.state.worker is None
    monkeypatch.setenv("ROUNDS_EMBEDDED_WORKER", "1")
    with pytest.raises(ValueError):
        validate_production()


def test_queue_only_fetches_signed_panel_for_this_inspection(cloud, monkeypatch):
    auth = {"X-Rounds-Service": "s" * 48}
    base = "https://" + "a" * 20 + ".storage.supabase.co/storage/v1/s3/rounds-evidence/evidence/"
    panel, inspection = str(uuid4()), str(uuid4())
    uri = base + inspection + "/" + panel + "?X-Amz-Signature=fixture"
    data = {"id": panel, "inspectionId": inspection, "url": uri}
    endpoint = "/api/v1/jobs/panel"
    calls = []
    monkeypatch.setattr("app.api.v1.endpoints.jobs.process", lambda _, item: calls.append(item) or {"panelId": item["id"]})
    assert cloud.post(endpoint, json=data).status_code == 401
    for other in (uri.replace("https:", "http:"), uri.replace(inspection, str(uuid4())),
                  uri.replace("supabase.co", "supabase.co.example.com"), uri.split("?")[0],
                  uri.replace("rounds-evidence", "another-bucket")):
        assert cloud.post(endpoint, json={**data, "url": other}, headers=auth).status_code == 400
    assert not calls
    assert cloud.post(endpoint, json=data, headers=auth).json() == {"panelId": panel}
    assert calls == [{"id": panel, "url": uri}]
