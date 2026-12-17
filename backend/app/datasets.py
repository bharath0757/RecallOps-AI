"""Explicit dataset ingestion. Run with python -m backend.app.datasets.

Downloads remain in the ignored data/ directory; never bundle external corpora.
Reference material is separate from outcomes. Benchmark labels stay offline.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import statistics
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

from .config import Settings
from .memory import DemoMemory, HindsightMemory, ProviderUnavailable
from .models import IncidentInput
from .security import redact
from .store import Store

POSTMORTEMS = "https://www.postmortems.app/output/"
LOGHUB = "https://raw.githubusercontent.com/logpai/loghub/master/HDFS/HDFS_2k.log"
RCAEVAL = "https://zenodo.org/records/14590730"
RCA_ZIP = "https://zenodo.org/api/records/14590730/files/RE1-OB.zip/content"


def fetch(url, limit):
    with urlopen(url, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Dataset download exceeds size limit")
    return data


def cached(path, url, limit):
    if not path.exists():
        raw = fetch(url, limit)
        path.write_bytes(raw)
    if path.stat().st_size > limit:
        raise ValueError("Dataset file exceeds size limit")
    return path.read_bytes()


def text(value, cap):
    return redact(value.strip())[:cap] if isinstance(value, str) else ""


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def postmortem_reference(record, source_url):
    title = text(record.get("Title"), 160)
    summary = text(record.get("Summary"), 4000)
    if not title or not summary:
        return None
    origin = text(record.get("URL"), 1000)
    company = text(record.get("Company"), 80) or "Unknown organization"
    artifact = text(record.get("Product"), 80)
    identifier = "REF-PM-" + fingerprint(origin or source_url)
    payload = {
        "title": title,
        "service": " / ".join(filter(None, [company, artifact])),
        "outcome": "reference",
        "root_cause": summary,
        "resolution": "See the cited report; no workspace-verified resolution recorded.",
        "failed_attempts": "",
        "duration_minutes": None,
        "dataset": "Postmortems.app",
        "source_url": source_url,
        "original_url": origin,
        "license": "GPL-3 corpus; original reports retain their own terms",
    }
    content = (
        f"External reference (not a workspace-verified outcome): {title}\n"
        f"Organization/product: {payload['service']}\n"
        f"Public corpus summary: {summary}\nCorpus entry: {source_url}\nOriginal report: {origin}"
    )
    return identifier, content, payload


def import_postmortems(store, cache, limit):
    directory = cache / "postmortems"
    directory.mkdir(exist_ok=True)
    index = cached(directory / "index.html", POSTMORTEMS, 1_000_000).decode()
    names = list(dict.fromkeys(re.findall(r'href="([a-f0-9-]{36}\.json)"', index)))
    if not names:
        raise ValueError("Postmortems index contains no JSON records")

    def load(name):
        url = POSTMORTEMS + name
        return postmortem_reference(json.loads(cached(directory / name, url, 250_000)), url)

    with ThreadPoolExecutor(max_workers=6) as pool:
        records = list(pool.map(load, names[:limit]))
    return sum(store.import_reference(*record) for record in records if record)


def create_case(store, identifier, data):
    validated = IncidentInput.model_validate(data).model_dump()
    return store.import_case(identifier, {k: redact(v) for k, v in validated.items()})


def import_loghub(store, cache):
    raw = cached(cache / "HDFS_2k.log", LOGHUB, 2_000_000)
    lines = raw.decode("utf-8", errors="replace").splitlines()
    # Raw logs alone have no verified root cause or resolution. Keep them open.
    selected = [line for line in lines if re.search(r"\b(?:WARN|ERROR|FATAL)\b", line)][:30]
    selected = selected or lines[:30]
    return create_case(
        store,
        "CASE-LOG-" + hashlib.sha256(raw).hexdigest()[:20],
        {
            "title": "HDFS log sample investigation",
            "service": "HDFS",
            "severity": "medium",
            "environment": "development",
            "description": "Research log excerpt from LogHub; not a verified outage. Investigate the observed messages. Source: "
            + LOGHUB,
            "logs": text("\n".join(selected), 20000),
        },
    )


def metric_summary(raw):
    """Summarize observed numeric ranges; never include directory names or answer files."""
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if not reader.fieldnames:
        raise ValueError("Benchmark CSV has no header")
    columns = {
        name: []
        for name in reader.fieldnames
        if name.lower() not in {"time", "timestamp", "index", "label", "root_cause"}
    }
    for row in reader:
        for name, values in columns.items():
            try:
                value = float(row[name])
            except (ValueError, TypeError):
                continue
            if math.isfinite(value):
                values.append(value)
    changes = []
    for name, values in columns.items():
        if len(values) < 4:
            continue
        half = len(values) // 2
        before, after = statistics.mean(values[:half]), statistics.mean(values[half:])
        score = abs(after - before) / max(abs(before), abs(after), 1e-9)
        changes.append((score, name, before, after))
    if not changes:
        raise ValueError("No numeric benchmark telemetry found")
    return "\n".join(
        f"{name}: first-half mean={before:.6g}; second-half mean={after:.6g}"
        for _, name, before, after in sorted(changes, reverse=True)[:35]
    )


def import_rcaeval(store, cache, limit):
    archive = cache / "RE1-OB.zip"
    if not archive.exists():
        archive.write_bytes(fetch(RCA_ZIP, 40_000_000))
    if archive.stat().st_size > 40_000_000:
        raise ValueError("Benchmark archive exceeds size limit")
    answer_key = cache / "rcaeval-answer-key.json"
    labels = json.loads(answer_key.read_text(encoding="utf-8")) if answer_key.exists() else {}
    with zipfile.ZipFile(archive) as z:
        entries = sorted(n for n in z.namelist() if n.endswith("/data.csv") and "__MACOSX" not in n)
        if not entries:
            raise ValueError("Expected RE1-OB data.csv members not found")
        # Select different fault/service groups before taking repeated instances.
        groups = {}
        for entry in entries:
            parts = entry.split("/")
            if len(parts) >= 3:
                groups.setdefault(parts[-3], entry)
        created = 0
        for index, entry in enumerate(groups.values()):
            if index >= limit:
                break
            if z.getinfo(entry).file_size > 10_000_000:
                raise ValueError("Benchmark CSV exceeds size limit")
            identifier = "CASE-RCA-" + fingerprint(entry)
            labels[identifier] = {"source": RCAEVAL, "archive_member": entry, "fault_group": entry.split("/")[-3]}
            created += create_case(
                store,
                identifier,
                {
                    "title": "Online Boutique telemetry investigation",
                    "service": "Online Boutique",
                    "severity": "high",
                    "environment": "development",
                    "description": "Held-out RCAEval injected-fault benchmark. Numeric telemetry is summarized by halves; the fault label is withheld. Source: "
                    + RCAEVAL,
                    "logs": text(metric_summary(z.read(entry)), 20000),
                },
            )
    answer_key.write_text(json.dumps(labels, indent=2), encoding="utf-8")
    return created


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postmortems", type=int, default=0, metavar="COUNT")
    parser.add_argument("--loghub", action="store_true")
    parser.add_argument("--rcaeval", type=int, default=0, metavar="COUNT")
    parser.add_argument("--cache", type=Path, default=Path("data/datasets"))
    parser.add_argument("--database", help="Override configured database (e.g. a separate evaluation workspace)")
    parser.add_argument(
        "--sync", action="store_true", help="Explicitly retain imported postmortems to configured Hindsight bank"
    )
    args = parser.parse_args()
    if not 0 <= args.postmortems <= 242 or not 0 <= args.rcaeval <= 100:
        parser.error("Select 0–242 postmortems and 0–100 RCAEval cases")
    settings = Settings.from_env()
    if args.sync and settings.memory_provider != "hindsight":
        parser.error("--sync requires MEMORY_PROVIDER=hindsight")
    args.cache.mkdir(parents=True, exist_ok=True)
    database = args.database or settings.database
    if args.rcaeval and not args.database:
        parser.error("--rcaeval requires a separate --database evaluation database")
    if args.rcaeval and args.sync:
        parser.error("Benchmark cases must remain offline; do not combine --rcaeval and --sync")
    if args.database and args.sync:
        parser.error("Local database override cannot sync to the configured live bank")
    store = Store(database, "" if args.database else settings.database_url)
    counts = {}
    if args.postmortems:
        counts["new_postmortems"] = import_postmortems(store, args.cache, args.postmortems)
    if args.loghub:
        counts["new_loghub_cases"] = int(import_loghub(store, args.cache))
    if args.rcaeval:
        counts["new_rcaeval_cases"] = import_rcaeval(store, args.cache, args.rcaeval)
    memory = HindsightMemory(settings) if args.sync else DemoMemory(store)
    for item in store.memories(limit=10000):
        if item["payload"].get("outcome") != "reference" or item["sync_state"] == "synced":
            continue
        if not args.sync and settings.memory_provider == "hindsight":
            continue
        try:
            state = memory.retain(item)
            store.sync_result(item["id"], state, content=item["content"])
        except ProviderUnavailable:
            store.sync_result(item["id"], "failed", "Hindsight retention failed; retry sync")
            raise SystemExit("Hindsight sync failed; remaining references are preserved locally.")
    print(json.dumps({**counts, "workspace": store.stats()}, indent=2))


if __name__ == "__main__":
    main()
