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
    fake.recall.return_value = SimpleNamespace(results=[SimpleNamespace(id="memory-1", text="Verified fix")])
    fake.reflect.return_value = SimpleNamespace(text="Prior evidence suggests checking pool pressure")
    constructor = MagicMock()
    constructor.return_value.__enter__.return_value = fake
    with patch.dict(sys.modules, {"hindsight_client": SimpleNamespace(Hindsight=constructor)}):
        memory = HindsightMemory(Settings())
        evidence = memory.recall("pool failure")
        assert evidence[0]["id"] == "memory-1"
        assert "pool" in memory.reflect("pool", evidence)
        assert memory.retain({"content": "outcome", "incident_id": "INC-1"}) == "synced"
        assert fake.retain.call_args.kwargs["document_id"] == "incident-INC-1"
        assert fake.retain.call_args.kwargs["retain_async"] is False
        assert memory.health()["available"]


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
