"""Contract checks with fake transports; these are not live Hindsight certification."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from backend.app.agent import Agent
from backend.app.config import Settings
from backend.app.memory import HindsightMemory, ProviderUnavailable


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
        evidence = memory.recall("pool failure")
        assert evidence[0]["id"] == "memory-1"
        assert "pool" in memory.reflect("pool", evidence)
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
