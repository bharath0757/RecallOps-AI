"""Chronological synthetic evaluation. Run with live credentials or --smoke."""

import argparse
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.agent import Agent
from backend.app.config import Settings
from backend.app.memory import DemoMemory, HindsightMemory
from backend.app.store import Store, now

ROOT = Path(__file__).resolve().parents[1]


def score(plan, rubric):
    hypotheses = [plan["hypothesis"], *plan.get("alternative_hypotheses", [])][:3]
    hits = [
        all(any(term.lower() in hypothesis.lower() for term in group) for group in rubric) for hypothesis in hypotheses
    ]
    return {"hit_at_1": bool(hits and hits[0]), "hit_at_3": any(hits)}


def evaluate(settings, cases, store):
    memory = HindsightMemory(settings) if settings.memory_provider == "hindsight" else DemoMemory(store)
    agent = Agent(settings, memory)
    started = now()
    results = []
    memory.health()
    for index, case in enumerate(cases, 1):
        incident = store.create(case["incident"], case["id"])
        if case["split"] == "held-out":
            row = {"id": case["id"], "order": index, "started_at": now()}
            for label, enabled in (("baseline", False), ("enhanced", True)):
                result = agent.investigate(incident, use_memory=enabled)
                row[label] = {
                    **score(result["plan"], case["rubric"]),
                    "model": result["model"],
                    "evidence_count": len(result["evidence"]),
                    "failed_fix_warning": bool(result["warnings"]),
                    "hypotheses": [result["plan"]["hypothesis"], *result["plan"]["alternative_hypotheses"]],
                    "elapsed_ms": result["elapsed_ms"],
                    "completed_at": now(),
                }
            row["same_model"] = row["baseline"]["model"] == row["enhanced"]["model"]
            results.append(row)
        # Only expose answers after BOTH arms have completed; chronological replay.
        for outcome in case["outcomes"]:
            current = store.get(incident["id"])
            record_id = store.feedback(incident["id"], {**outcome, "version": current["version"]})
            record = store.memory(record_id)
            state = memory.retain(record)
            store.sync_result(record_id, state, content=record["content"])
    return {
        "synthetic": True,
        "started_at": started,
        "completed_at": now(),
        "memory_provider": settings.memory_provider,
        "llm_provider": settings.llm_provider,
        "model": settings.llm_model if settings.llm_provider != "none" else "deterministic-demo",
        "bank": settings.bank,
        "history_size": sum(c["split"] == "history" for c in cases),
        "sample_size": len(results),
        "cases": results,
        "qualification": "Deterministic keyword groups in ranked hypotheses, before revealing engineer outcome. Synthetic; mixed fallback model pairs are flagged.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--smoke", action="store_true", help="Run only simulator and deterministic planner; no provider calls"
    )
    parser.add_argument(
        "--output", type=Path, help="Override output path; default results/eval-<timestamp>.json for live only"
    )
    args = parser.parse_args()
    cases = json.loads((ROOT / "datasets/eval_incidents.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as temp:
        settings = Settings() if args.smoke else Settings.from_env()
        if not args.smoke and (settings.memory_provider != "hindsight" or settings.llm_provider == "none"):
            parser.error(
                "Live evaluation requires MEMORY_PROVIDER=hindsight and a model provider; use --smoke for offline"
            )
        # Never write evaluation records to a live or shared demo bank/database.
        settings = replace(
            settings,
            bank="recallops-eval-" + uuid4().hex,
            production=False,
            database_url="",
            database=str(Path(temp) / "eval.sqlite"),
        )
        result = evaluate(settings, cases, Store(settings.database))
    if args.smoke:
        assert result["sample_size"] == sum(c["split"] == "held-out" for c in cases)
        assert all(c["baseline"]["evidence_count"] == 0 for c in result["cases"])
    target = args.output
    if not target and not args.smoke:
        stamp = result["completed_at"].replace(":", "").replace("+", "_")
        target = ROOT / "results" / f"eval-{stamp}.json"
    if target:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"Recorded {result['sample_size']} paired synthetic cases: {target}")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
