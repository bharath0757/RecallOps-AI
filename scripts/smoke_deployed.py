"""Authenticated end-to-end smoke for an actual deployed Hindsight/Groq or Gemini service."""

import argparse
import os
from uuid import uuid4

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("key", nargs="?", default=os.getenv("SMOKE_API_KEY", ""))
    args = parser.parse_args()
    if not args.key:
        parser.error("Provide KEY or SMOKE_API_KEY")
    if not args.url.startswith("https://"):
        parser.error("Use an HTTPS deployment URL")
    with httpx.Client(
        base_url=args.url.rstrip("/"), timeout=300, follow_redirects=False, headers={"Connection": "close"}
    ) as client:

        def call(path, body=None):
            headers = {"X-API-Key": args.key, "X-Workspace": "demo"}
            response = (
                client.get(path, headers=headers) if body is None else client.post(path, json=body, headers=headers)
            )
            if not response.is_success:
                raise SystemExit(f"Failed {path.split('/')[1]}: HTTP {response.status_code}")
            return response.json()

        assert call("/healthz")["status"] == "ok"
        assert client.get("/api/settings").status_code == 401, "Authentication not enforced"
        config = call("/api/settings")
        assert config["workspace"] == "demo" and config["memory_provider"] == "hindsight"
        provider = config["llm_provider"]
        assert provider in {"groq", "gemini"}
        assert call("/api/readiness")["available"]
        marker = uuid4().hex[:8]
        payload = {
            "title": f"Synthetic smoke {marker}: database pool pressure",
            "service": "smoke-checkout",
            "environment": "staging",
            "severity": "high",
            "description": f"Synthetic smoke {marker}: replica scaling exhausted shared DB connection budget",
            "logs": f"PoolTimeout active=100 max_connections=100 marker={marker}",
        }
        first = call("/api/incidents", payload)
        plan = call(f"/api/incidents/{first['id']}/investigate", {})
        assert plan["analysis"]["planner"] == provider
        assert plan["analysis"]["model"] != "deterministic-demo"
        saved = call(
            f"/api/incidents/{first['id']}/feedback",
            {
                "outcome": "resolved",
                "root_cause": "Aggregate replica connection pool exceeded database limit",
                "resolution": "Reduced per-replica pool and verified in staging",
                "failed_attempts": "Restarted workers unsuccessfully",
                "version": plan["version"],
            },
        )
        assert saved["sync"] == "synced"
        related = call(
            "/api/incidents", {**payload, "title": f"Synthetic smoke {marker}: payment connection pool exhausted"}
        )
        result = call(f"/api/incidents/{related['id']}/investigate", {})["analysis"]
        assert result["planner"] == provider and result["model"] != "deterministic-demo"
        assert any(e["source_id"] == first["id"] for e in result["evidence"]), "Retained source was not recalled"
        assert call(f"/api/incidents/{first['id']}")["status"] == "resolved"
        print(f"Live Hindsight retain/recall and {provider} smoke passed; actual model: {result['model']}")


if __name__ == "__main__":
    main()
