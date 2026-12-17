"""Provision the configured bank; optionally import explicitly synthetic demo data.

Usage: python scripts/setup_hindsight.py [--import-demo]
Requires requirements-hindsight.txt and MEMORY_PROVIDER=hindsight in environment/.env.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.config import Settings
from backend.app.memory import HindsightMemory
from backend.app.store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--import-demo",
        action="store_true",
        help="Write synthetic incidents to the app database and configured Hindsight bank",
    )
    args = parser.parse_args()
    settings = Settings.from_env()
    if settings.memory_provider != "hindsight":
        parser.error("Set MEMORY_PROVIDER=hindsight first")
    memory = HindsightMemory(settings)
    with memory.client() as client:
        client.create_bank(
            bank_id=settings.bank,
            name="RecallOps incident experience",
            mission="Remember engineer-reported incident causes, verified fixes and failed attempts. Preserve uncertainty and provenance.",
        )
    print(json.dumps(memory.health()))
    if args.import_demo:
        store = Store(settings.database)
        rows = json.loads(Path("datasets/historical_incidents.json").read_text())
        for row in rows:
            try:
                store.get(row["id"])
            except KeyError:
                store.create(row["incident"], row["id"])
                if row["feedback"]:
                    store.feedback(row["id"], {**row["feedback"], "version": 1})
        for item in store.memories():
            state = memory.retain(item)
            store.sync_result(item["incident_id"], state, content=item["content"])
        evidence = memory.recall("Database connection pool exhausted after scaling replicas")
        reflection = memory.reflect("What should we check for connection pool pressure?", evidence)
        print(
            json.dumps(
                {
                    "retained_records": len(store.memories()),
                    "recalled_items": len(evidence),
                    "reflection_received": bool(reflection),
                }
            )
        )
        if not evidence:
            raise SystemExit(
                "Retention completed but recall returned no evidence. Inspect the bank before the live demo."
            )


if __name__ == "__main__":
    main()
