"""Workflow, isolation, concurrency, security and provider failure contracts."""

import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.datasets import import_loghub, postmortem_reference
from backend.app.main import create_app
from backend.app.memory import ProviderUnavailable
from backend.app.security import redact

INPUT = {
    "title": "Database connection failure",
    "service": "checkout-api",
    "description": "Database pool exhausted after replica scaling",
    "logs": "PoolTimeout active=100",
    "severity": "critical",
    "environment": "production",
}
FEEDBACK = {
    "outcome": "resolved",
    "root_cause": "Aggregate connection pool too large",
    "resolution": "Reduced connection pool after engineer review",
    "failed_attempts": "Restarting workers did not help",
    "duration_minutes": 12,
}


@pytest.fixture
def client(tmp_path):
    url = os.getenv("TEST_DATABASE_URL", "")
    schema = "test_" + uuid4().hex
    app = create_app(Settings(database=str(tmp_path / "db.sqlite"), database_url=url), schema=schema)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        if url:
            import psycopg
            from psycopg import sql

            with psycopg.connect(url) as connection:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_full_learning_loop_and_comparison(client):
    first = client.post("/api/incidents", json=INPUT).json()
    baseline = client.post(f"/api/incidents/{first['id']}/investigate").json()
    assert baseline["analysis"]["evidence"] == []
    saved = client.post(f"/api/incidents/{first['id']}/feedback", json={**FEEDBACK, "version": baseline["version"]})
    assert saved.status_code == 200
    assert saved.json()["sync"] == "local"
    second = client.post("/api/incidents", json={**INPUT, "title": "Pool failure in another service"}).json()
    comparison = client.post("/api/compare", json={"incident_id": second["id"]}).json()
    assert comparison["baseline"]["evidence"] == []
    assert comparison["enhanced"]["evidence"][0]["source_id"] == first["id"]
    assert comparison["baseline"]["model"] == comparison["enhanced"]["model"]
    assert "Restarting" in comparison["enhanced"]["evidence"][0]["text"]


def test_idempotent_seed_and_metrics(client):
    first = client.post("/api/demo/seed").json()
    second = client.post("/api/demo/seed").json()
    assert first == second
    assert first["incidents"] == 6
    assert first["memories"] == 4
    assert first["synced"] == 0
    assert first["duration_sample_size"] == 4


def test_stale_feedback_and_resolved_guard(client):
    i = client.post("/api/incidents", json=INPUT).json()
    client.post(f"/api/incidents/{i['id']}/investigate")
    assert client.post(f"/api/incidents/{i['id']}/feedback", json={**FEEDBACK, "version": 1}).status_code == 409
    version = client.get(f"/api/incidents/{i['id']}").json()["version"]
    assert client.post(f"/api/incidents/{i['id']}/feedback", json={**FEEDBACK, "version": version}).status_code == 200
    assert client.post(f"/api/incidents/{i['id']}/investigate").status_code == 409
    assert client.post(f"/api/incidents/{i['id']}/feedback", json={**FEEDBACK, "version": version}).status_code == 409


def test_failed_feedback_can_be_revised(client):
    i = client.post("/api/incidents", json=INPUT).json()
    failure = client.post(
        f"/api/incidents/{i['id']}/feedback", json={**FEEDBACK, "outcome": "failed", "version": 1}
    ).json()
    assert failure["incident"]["status"] == "open"
    result = client.post(
        f"/api/incidents/{i['id']}/feedback", json={**FEEDBACK, "version": failure["incident"]["version"]}
    ).json()
    assert result["incident"]["status"] == "resolved"
    memories = client.get("/api/memories").json()
    assert len(memories) == 2
    assert [(m["attempt"], m["payload"]["outcome"]) for m in memories] == [(2, "resolved"), (1, "failed")]
    assert len({m["id"] for m in memories}) == 2


def test_failed_retention_persists_and_retries(client, monkeypatch):
    i = client.post("/api/incidents", json=INPUT).json()

    def fail(item):
        raise ProviderUnavailable("offline")

    monkeypatch.setattr(client.app.state.memory, "retain", fail)
    result = client.post(f"/api/incidents/{i['id']}/feedback", json={**FEEDBACK, "version": 1}).json()
    assert result["sync"] == "failed"
    assert result["incident"]["status"] == "resolved"
    monkeypatch.setattr(client.app.state.memory, "retain", lambda item: "local")
    assert client.post("/api/memories/sync").json()["pending"] == 0


def test_provider_failure_does_not_save_investigation(client, monkeypatch):
    i = client.post("/api/incidents", json=INPUT).json()

    def fail(query):
        raise ProviderUnavailable("Memory unavailable")

    monkeypatch.setattr(client.app.state.memory, "recall", fail)
    assert client.post(f"/api/incidents/{i['id']}/investigate").status_code == 503
    assert client.get(f"/api/incidents/{i['id']}").json()["version"] == 1
    assert client.get("/api/stats").json()["investigations"] == 0


@pytest.mark.parametrize("change", [{"title": "x"}, {"severity": "disaster"}, {"logs": "x" * 20001}, {"unknown": True}])
def test_validation(client, change):
    response = client.post("/api/incidents", json={**INPUT, **change})
    assert response.status_code == 422
    assert "input" not in response.text


def test_redaction_before_storage(client):
    response = client.post(
        "/api/incidents", json={**INPUT, "logs": "password=hunter2 token=abcdefg contact: test@example.com"}
    )
    text = response.text
    assert "hunter2" not in text and "abcdefg" not in text and "test@example.com" not in text
    assert "REDACTED" in text


def test_secret_patterns():
    assert "secretpassword" not in redact("postgres://user:secretpassword@db/x")
    assert "abc123" not in redact("Authorization: Bearer abc123")


def test_auth_and_origin(tmp_path):
    app = create_app(Settings(database=str(tmp_path / "auth.db"), api_key="a" * 32))
    client = TestClient(app)
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/incidents").status_code == 401
    assert client.get("/api/incidents", headers={"X-API-Key": "a" * 32}).status_code == 200
    assert (
        client.post(
            "/api/incidents", json=INPUT, headers={"X-API-Key": "a" * 32, "Origin": "https://evil.example"}
        ).status_code
        == 403
    )


def test_size_limits(client):
    assert client.post("/api/incidents", content="x" * 66000).status_code == 413


def test_not_found_and_pagination(client):
    assert client.get("/api/incidents/missing").status_code == 404
    assert client.get("/api/incidents?limit=999").status_code == 422
    client.post("/api/demo/seed")
    assert len(client.get("/api/incidents?limit=2&offset=2").json()) == 2


def test_security_headers_and_static(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "script-src 'self'" in response.headers["content-security-policy"]
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/assets/../.env").status_code == 404


def test_write_rate_limit(client):
    for _ in range(30):
        assert client.post("/api/incidents", json=INPUT).status_code == 201
    assert client.post("/api/incidents", json=INPUT).status_code == 429


def test_store_persistence(tmp_path):
    path = str(tmp_path / "persist.db")
    a = TestClient(create_app(Settings(database=path)))
    identifier = a.post("/api/incidents", json=INPUT).json()["id"]
    b = TestClient(create_app(Settings(database=path)))
    assert b.get("/api/incidents/" + identifier).status_code == 200


def test_sync_race_keeps_new_content_pending(client):
    i = client.post("/api/incidents", json=INPUT).json()
    store = client.app.state.store
    store.feedback(i["id"], {**FEEDBACK, "version": 1, "outcome": "failed"})
    old = store.memories()[0]
    store.feedback(i["id"], {**FEEDBACK, "version": 2})
    store.sync_result(i["id"], "synced", content=old["content"])
    assert store.memories()[0]["sync_state"] == "pending"


def test_dataset_inventory_on_configured_database(client, tmp_path):
    store = client.app.state.store
    report = postmortem_reference(
        {"Title": "Database outage", "Company": "Example", "Summary": "Connection pool exhausted"},
        "https://www.postmortems.app/output/demo.json",
    )
    assert store.import_reference(*report)
    (tmp_path / "HDFS_2k.log").write_text("WARN HDFS", encoding="utf-8")
    assert import_loghub(store, tmp_path)
    assert client.post("/api/incidents", json=INPUT).status_code == 201
    result = client.get("/api/datasets/status")
    assert result.status_code == 200
    assert result.json()["postmortems"] == {"references": 1, "hindsight_synced": 0}
    assert result.json()["loghub"] == {"cases": 1}
