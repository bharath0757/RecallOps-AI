"""Provision live bank or optionally seed the dedicated synthetic demo bank."""

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.config import Settings
from backend.app.memory import HindsightMemory
from backend.app.store import Conflict, Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--import-demo", action="store_true")
    args = parser.parse_args()
    settings = Settings.from_env()
    if settings.memory_provider != "hindsight":
        parser.error("Set MEMORY_PROVIDER=hindsight first")
    if args.import_demo:
        settings = replace(settings, bank=settings.demo_bank)
    memory = HindsightMemory(settings)
    print(json.dumps(memory.health()))
    if args.import_demo:
        store = Store(settings.database, settings.database_url, demo=True)
        data = json.loads(Path("datasets/historical_incidents.json").read_text(encoding="utf-8"))
        for row in data:
            incident = store.create(row["incident"], row["id"])
            if row["feedback"] and not incident["feedback"]:
                try:
                    store.feedback(row["id"], {**row["feedback"], "version": incident["version"]})
                except Conflict:
                    pass
        while True:
            pending = store.memories(limit=5, pending_for="synced")
            if not pending:
                break
            for item in pending:
                store.sync_result(item["id"], memory.retain(item), content=item["content"])
        evidence = memory.recall("Database connection pool exhausted after scaling replicas")
        if not evidence:
            raise SystemExit("Retained outcomes, but no matching evidence was recalled")
        memory.reflect("What should we check for connection pool pressure?", evidence)
        print("Demo bank retention, recall and reflection completed")


if __name__ == "__main__":
    main()
