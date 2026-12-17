"""Regression tests for production boundary, memory events and robust planners."""

import inspect
import json
import os
import sqlite3
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.agent import Agent, failed_fix_warnings, parse_plan
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.models import Plan
from backend.app.store import Store
from backend.tests.test_workflow import FEEDBACK, INPUT
from scripts.evaluate_live import score


def test_plan_parses_before_redaction_and_citations():
    raw = (
        "<think>hidden</think>\n"
        + chr(96) * 3
        + "json\n"
        + json.dumps(
            {
                "summary": "Avoid password:hunter2",
                "hypothesis": "Database pool pressure",
                "steps": ["Check token=abc123"],
                "evidence_refs": ["doc-1"],
            }
        )
        + "\n"
        + chr(96) * 3
    )
    plan = parse_plan(raw, [{"id": "doc-1"}])
    assert "hunter2" not in plan.summary and "REDACTED" in plan.summary
    assert "abc123" not in plan.steps[0]
    assert plan.evidence_refs == ["doc-1"]
    with pytest.raises(ValueError):
        parse_plan(raw, [])


def test_repair_and_fallback():
    agent = Agent(Settings(llm_provider="groq"), None)
    incident = INPUT
    invalid = MagicMock()
    invalid.json.return_value = {"choices": [{"message": {"content": '{"summary":"bad"}'}}]}
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    unavailable = httpx.Response(503, request=request)
    valid = MagicMock()
    valid.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "summary": "Inspect database",
                            "hypothesis": "Pool pressure",
                            "steps": ["Check connection pool"],
                        }
                    )
                }
            }
        ]
    }
    with patch("httpx.Client") as factory:
        post = factory.return_value.__enter__.return_value.post
        post.side_effect = [invalid, unavailable, valid]
        plan, model = agent._generate_with_model(incident, [], "")
        assert model == agent.settings.fallback_model
        assert "pool" in plan.steps[0]
        assert "failed validation" in post.call_args_list[1].kwargs["json"]["messages"][-1]["content"]


def test_failed_fix_warning():
    plan = Plan(summary="Check operations", hypothesis="Pool pressure", steps=["Restart database workers"])
    evidence = [{"id": "1", "source_id": "INC-1", "outcome": "failed", "attempted_fix": "Restarted database workers"}]
    assert failed_fix_warnings(plan, evidence)[0]["source_id"] == "INC-1"
    assert not failed_fix_warnings(plan, [{"id": "2", "source_id": "INC-2", "outcome": "resolved"}])


def test_sqlite_legacy_migration(tmp_path):
    path = str(tmp_path / "legacy.db")
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE memories(id TEXT PRIMARY KEY,incident_id TEXT UNIQUE NOT NULL,content TEXT,payload TEXT,created_at TEXT,sync_state TEXT,sync_error TEXT)"
    )
    conn.execute(
        "INSERT INTO memories VALUES(?,?,?,?,?,?,?)",
        ("m", "INC-old", "older event", json.dumps({"outcome": "failed"}), "2026-12-16", "synced", None),
    )
    conn.commit()
    conn.close()
    store = Store(path)
    assert store.memories()[0]["attempt"] == 1
    assert store.memories()[0]["sync_state"] == "pending"
    assert Store(path).memories()[0]["id"] == "m"


def test_judge_scope_and_reset(tmp_path):
    app = create_app(Settings(database=str(tmp_path / "roles.db"), api_key="a" * 32, judge_key="j" * 32))
    with TestClient(app) as client:
        admin = {"X-API-Key": "a" * 32}
        judge = {"X-API-Key": "j" * 32, "X-Workspace": "live"}
        private = client.post("/api/incidents", json=INPUT, headers=admin).json()
        assert client.get("/api/incidents/" + private["id"], headers=judge).status_code == 404
        assert client.get("/api/settings", headers=judge).json()["workspace"] == "demo"
        demo = client.post("/api/incidents", json=INPUT, headers=judge).json()
        assert client.post("/api/demo/reset", headers=judge).status_code == 403
        assert client.post("/api/demo/reset", headers=admin).status_code == 200
        assert client.get("/api/incidents/" + demo["id"], headers=judge).status_code == 404
        assert client.get("/api/incidents/" + private["id"], headers=admin).status_code == 200


def test_proxy_and_request_ids(tmp_path):
    with TestClient(create_app(Settings(database=str(tmp_path / "proxy.db")))) as client:
        for i in range(30):
            response = client.post("/api/incidents", json=INPUT, headers={"X-Forwarded-For": str(i)})
            assert response.status_code == 201
            assert response.headers["x-request-id"]
        assert client.post("/api/incidents", json=INPUT, headers={"X-Forwarded-For": "new"}).status_code == 429
    with TestClient(create_app(Settings(database=str(tmp_path / "trusted.db"), trust_proxy=True))) as client:
        for i in range(31):
            assert client.post("/api/incidents", json=INPUT, headers={"X-Forwarded-For": str(i)}).status_code == 201


def test_history_and_sql_search(tmp_path):
    with TestClient(create_app(Settings(database=str(tmp_path / "timeline.db")))) as client:
        incident = client.post("/api/incidents", json=INPUT).json()
        for _ in range(2):
            analyzed = client.post(f"/api/incidents/{incident['id']}/investigate").json()
        assert len(client.get(f"/api/incidents/{incident['id']}/history").json()) == 2
        client.post(f"/api/incidents/{incident['id']}/feedback", json={**FEEDBACK, "version": analyzed["version"]})
        assert len(client.get("/api/memories?q=connection%20pool").json()) == 1
        assert client.get("/api/memories?q=%25").json() == []
        assert client.get("/api/memories?offset=1").json() == []
        assert client.get("/api/evaluation").status_code == 200


def test_production_fails_closed():
    with pytest.raises(ValueError):
        Settings(production=True, api_key="a" * 32).validate()


def test_evaluation_rubric():
    plan = {"hypothesis": "Unrelated timeout", "alternative_hypotheses": ["Shared pool exceeded connection limit"]}
    assert score(plan, [["pool"], ["limit"]]) == {"hit_at_1": False, "hit_at_3": True}


def test_pinned_sdk_signature():
    if not os.getenv("VERIFY_HINDSIGHT_SDK"):
        pytest.skip("SDK signature check runs in pinned CI environment")
    from importlib.metadata import version

    from hindsight_client import Hindsight

    assert version("hindsight-client") == "1.2.2"
    for method, params in {
        "create_bank": {"bank_id", "mission", "retain_mission"},
        "retain": {"document_id", "metadata", "tags", "context", "retain_async", "timestamp"},
        "recall": {"tags", "tags_match", "budget", "types"},
        "reflect": {"tags", "tags_match", "context", "budget"},
        "delete_bank": {"bank_id"},
        "list_memories": {"bank_id", "limit"},
    }.items():
        assert params <= set(inspect.signature(getattr(Hindsight, method)).parameters)
