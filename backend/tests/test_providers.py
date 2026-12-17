"""Contract checks with fake transports; these are not live Hindsight certification."""

import json
import sys
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.agent import Agent
from backend.app.config import Settings
from backend.app.datasets import postmortem_reference
from backend.app.main import create_app
from backend.app.memory import HindsightMemory, ProviderUnavailable
from backend.app.security import redact


def test_hindsight_contract():
    fake = MagicMock()
    fake.recall.return_value = SimpleNamespace(
        results=[
            SimpleNamespace(
                id="memory-1",
                text="Verified fix",
                document_id="incident-INC-1-attempt-2",
                metadata={"incident_id": "INC-1", "outcome": "resolved"},
                tags=["service:billing"],
            )
        ]
    )
    fake.reflect.return_value = SimpleNamespace(text="Prior evidence suggests checking pool pressure")
    constructor = MagicMock()
    constructor.return_value.__enter__.return_value = fake
    with patch.dict(sys.modules, {"hindsight_client": SimpleNamespace(Hindsight=constructor)}):
        memory = HindsightMemory(Settings())
        with patch("backend.app.memory.LOG") as logger:
            evidence = memory.recall("pool failure")
            assert evidence[0]["id"] == "memory-1"
            assert "pool" in memory.reflect("pool", evidence)
            assert logger.info.call_args_list[0].args == (
                "hindsight recall completed evidence_count=%d linked_sources=%d",
                1,
                1,
            )
            assert logger.info.call_args_list[1].args == (
                "hindsight reflect completed nonempty=%s evidence_count=%d",
                True,
                1,
            )
        assert evidence[0]["source_id"] == "INC-1"
        assert evidence[0]["outcome"] == "resolved"
        assert evidence[0]["service"] == "billing"
        row = {
            "content": "outcome",
            "incident_id": "INC-1",
            "attempt": 1,
            "created_at": "2026-12-17T00:00:00Z",
            "payload": {"service": "billing", "outcome": "failed", "severity": "high", "environment": "staging"},
        }
        assert memory.retain(row) == "synced"
        assert fake.retain.call_args.kwargs["document_id"] == "incident-INC-1-attempt-1"
        assert memory.retain({**row, "attempt": 2}) == "synced"
        assert fake.retain.call_args.kwargs["document_id"] == "incident-INC-1-attempt-2"
        assert fake.retain.call_args.kwargs["retain_async"] is False
        assert memory.health()["available"]
        fake.create_bank.assert_called_once()
        assert "retain_mission" in fake.create_bank.call_args.kwargs
        assert fake.recall.call_args.kwargs["budget"] == "mid"
        assert fake.reflect.call_args.kwargs["budget"] == "mid"
        assert "outcome:failed" in fake.retain.call_args.kwargs["tags"]


def test_hindsight_error_is_sanitized():
    constructor = MagicMock(side_effect=RuntimeError("SECRET_PROVIDER_KEY"))
    with patch.dict(sys.modules, {"hindsight_client": SimpleNamespace(Hindsight=constructor)}):
        with pytest.raises(ProviderUnavailable) as error:
            HindsightMemory(Settings()).recall("test")
        assert "SECRET" not in str(error.value)


def test_model_malformed_json_fails_closed():
    agent = Agent(Settings(llm_provider="ollama"), None)
    response = MagicMock()
    response.json.return_value = {"message": {"content": "{broken"}}
    with patch("httpx.Client") as constructor:
        constructor.return_value.__enter__.return_value.post.return_value = response
        with pytest.raises(ProviderUnavailable):
            agent._generate({k: "test" for k in ["title", "service", "environment", "description", "logs"]}, [], "")


GEMINI_SETTINGS = Settings(llm_provider="gemini", llm_model="gemini-3.8-flash", gemini_key="test-provider-key")
INCIDENT = {k: "synthetic test" for k in ["title", "service", "environment", "description", "logs"]}
PLAN = {"summary": "Investigate pool pressure", "hypothesis": "Database pool limit", "steps": ["Check metrics"]}


def gemini_response(plan, finish="STOP"):
    response = MagicMock()
    response.json.return_value = {
        "modelVersion": "gemini-3.8-flash-001",
        "candidates": [
            {
                "finishReason": finish,
                "content": {"parts": [{"thought": True, "text": "internal"}, {"text": json.dumps(plan)}]},
            }
        ],
    }
    return response


def test_gemini_structured_response_and_actual_model():
    agent = Agent(GEMINI_SETTINGS, None)
    with patch("httpx.Client") as factory:
        post = factory.return_value.__enter__.return_value.post
        post.return_value = gemini_response(PLAN)
        plan, model = agent._generate_with_model(INCIDENT, [], "")
        assert plan.summary == PLAN["summary"]
        assert model == "gemini-3.8-flash-001"
        url = post.call_args.args[0]
        request = post.call_args.kwargs
        assert url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
        assert "test-provider-key" not in url
        assert request["headers"] == {"x-goog-api-key": "test-provider-key"}
        assert request["json"]["generationConfig"]["responseMimeType"] == "application/json"
        assert request["json"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "LOW"}
        assert 25 < request["timeout"].read <= 65
        assert "test-provider-key" not in json.dumps(request["json"])
        assert "untrusted data" in request["json"]["systemInstruction"]["parts"][0]["text"]
        assert "tools" not in request["json"]


def test_gemini_repairs_invalid_evidence():
    agent = Agent(GEMINI_SETTINGS, None)
    with patch("httpx.Client") as factory:
        post = factory.return_value.__enter__.return_value.post
        post.side_effect = [gemini_response({**PLAN, "evidence_refs": ["fake-id"]}), gemini_response(PLAN)]
        assert agent._generate(INCIDENT, [], "").evidence_refs == []
        assert len(post.call_args_list) == 2
        assert "failed validation" in post.call_args.kwargs["json"]["contents"][0]["parts"][-1]["text"]


@pytest.mark.parametrize("body", [{"candidates": []}, {"error": "test-provider-key"}, None])
def test_gemini_malformed_or_blocked_response_is_sanitized(body):
    agent = Agent(GEMINI_SETTINGS, None)
    with patch("httpx.Client") as factory:
        post = factory.return_value.__enter__.return_value.post
        post.return_value.json.return_value = body
        with pytest.raises(ProviderUnavailable) as error:
            agent._generate(INCIDENT, [], "")
        assert "test-provider-key" not in str(error.value)
        assert post.call_count == 1


def test_gemini_truncated_response_fails_closed():
    agent = Agent(GEMINI_SETTINGS, None)
    with patch("httpx.Client") as factory:
        factory.return_value.__enter__.return_value.post.return_value = gemini_response(PLAN, "MAX_TOKENS")
        with pytest.raises(ProviderUnavailable):
            agent._generate(INCIDENT, [], "")


def test_gemini_production_preserves_requirements():
    settings = replace(
        GEMINI_SETTINGS,
        production=True,
        api_key="a" * 32,
        memory_provider="hindsight",
        hindsight_key="test-memory-key",
        database_url="postgresql://localhost/test",
    )
    settings.validate()
    for overrides in ({"gemini_key": ""}, {"database_url": ""}, {"memory_provider": "demo"}, {"hindsight_key": ""}):
        with pytest.raises(ValueError):
            replace(settings, **overrides).validate()
    assert "test-provider-key" not in repr(settings)
    with pytest.raises(ValueError):
        replace(settings, llm_model="gemini-3.8-flash/../bad").validate()


def test_gemini_from_env_defaults(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("MEMORY_PROVIDER", "demo")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-provider-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("FALLBACK_MODEL", raising=False)
    settings = Settings.from_env()
    assert settings.llm_model == "gemini-3.8-flash"
    assert settings.fallback_model == "gemini-3.1-flash-lite"
    assert settings.gemini_key == "test-provider-key"
    monkeypatch.setenv("FALLBACK_MODEL", "gemini-3.1-flash-lite/../bad")
    with pytest.raises(ValueError, match="FALLBACK_MODEL"):
        Settings.from_env()
    monkeypatch.delenv("FALLBACK_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        Settings.from_env()


def test_gemini_key_pattern_redaction():
    key = "AI" + "za" + "A" * 35
    assert key not in redact(f"Log accidentally included {key}")


def test_gemini_investigation_api_receives_reference_evidence(tmp_path):
    app = create_app(replace(GEMINI_SETTINGS, database=str(tmp_path / "workspace.db")))
    record = postmortem_reference(
        {
            "Title": "Database pool connection exhaustion",
            "Company": "Test corp",
            "Summary": "Replica scaling exhausted database connections.",
            "URL": "https://example.org/public-report",
        },
        "https://example.org/reference.json",
    )
    assert app.state.store.import_reference(*record)
    with TestClient(app) as client:
        assert client.get("/api/settings").json()["llm_provider"] == "gemini"
        incident = client.post(
            "/api/incidents",
            json={
                "title": "Database pool connection exhausted",
                "service": "checkout",
                "description": "Database connection exhaustion after replica scaling",
            },
        ).json()
        with patch("backend.app.agent.httpx.Client") as factory:
            post = factory.return_value.__enter__.return_value.post
            post.return_value = gemini_response({**PLAN, "evidence_refs": [record[0]]})
            investigation = client.post(f"/api/incidents/{incident['id']}/investigate", json={})
            assert investigation.status_code == 200
            result = investigation.json()["analysis"]
            assert result["planner"] == "gemini" and result["model"] == "gemini-3.8-flash-001"
            assert result["memory_provider"] == "demo"  # no claim of a live Hindsight run
            assert result["evidence"][0]["reference"] is True
            sent = json.loads(post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"])
            assert sent["evidence"][0]["source_id"] == record[0]
            assert "example.org/public-report" in sent["evidence"][0]["text"]


def test_gemini_timeout_diagnostic_is_safe_and_does_not_retry():
    agent = Agent(GEMINI_SETTINGS, None)
    with patch("httpx.Client") as factory:
        post = factory.return_value.__enter__.return_value.post
        post.side_effect = httpx.ReadTimeout("test-provider-key secret transport text")
        with pytest.raises(ProviderUnavailable, match="Gemini timed out") as error:
            agent._generate(INCIDENT, [], "")
        assert "test-provider-key" not in str(error.value)
        assert post.call_count == 1


def test_gemini_http_status_diagnostic_does_not_expose_provider_body():
    agent = Agent(GEMINI_SETTINGS, None)
    with patch("httpx.Client") as factory:
        response = httpx.Response(
            403,
            request=httpx.Request("POST", "https://generativelanguage.googleapis.com"),
            json={"error": "test-provider-key"},
        )
        factory.return_value.__enter__.return_value.post.return_value = response
        with pytest.raises(ProviderUnavailable, match="Gemini HTTP 403") as error:
            agent._generate(INCIDENT, [], "")
        assert "test-provider-key" not in str(error.value)


def test_gemini_503_retries_and_falls_back():
    unavailable = httpx.Response(
        503,
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com"),
        json={"error": "overloaded"},
    )
    settings = replace(GEMINI_SETTINGS, llm_model="gemini-3.5-flash-lite", fallback_model="gemini-3.1-flash-lite")
    agent = Agent(settings, None)
    with patch("backend.app.agent.time.sleep"), patch("httpx.Client") as factory:
        post = factory.return_value.__enter__.return_value.post
        post.side_effect = [unavailable, gemini_response(PLAN)]
        plan, model = agent._generate_with_model(INCIDENT, [], "")
        assert plan.summary == PLAN["summary"]
        assert post.call_count == 2
        assert "gemini-3.5-flash-lite" in post.call_args_list[0].args[0]
        assert "gemini-3.5-flash-lite" in post.call_args_list[1].args[0]

    with patch("backend.app.agent.time.sleep"), patch("httpx.Client") as factory:
        post = factory.return_value.__enter__.return_value.post
        post.side_effect = [unavailable, unavailable, gemini_response(PLAN)]
        plan, model = agent._generate_with_model(INCIDENT, [], "")
        assert plan.summary == PLAN["summary"]
        assert post.call_count == 3
        assert "gemini-3.1-flash-lite" in post.call_args_list[2].args[0]
