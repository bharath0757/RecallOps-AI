"""Held-out retrieval smoke evaluation; not a production accuracy benchmark."""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app


def main():
    with tempfile.TemporaryDirectory() as temp:
        client = TestClient(create_app(Settings(database=str(Path(temp) / "eval.db"))))
        client.post("/api/demo/seed")
        memory = client.app.state.memory
        cases = json.loads(Path("datasets/evaluation_cases.json").read_text())
        results = []
        for case in cases:
            matches = memory.recall(case["query"])
            passed = (
                matches[0]["source_id"] == case["expected_source"]
                if case["expected_source"] and matches
                else (not matches and not case["expected_source"])
            )
            results.append(
                {"case": case["name"], "passed": passed, "retrieved_sources": [m["source_id"] for m in matches]}
            )
        print(
            json.dumps(
                {
                    "mode": "demo-lexical",
                    "qualification": "Four synthetic retrieval smoke cases, not an AI quality or time-savings benchmark.",
                    "results": results,
                },
                indent=2,
            )
        )
        if not all(r["passed"] for r in results):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
