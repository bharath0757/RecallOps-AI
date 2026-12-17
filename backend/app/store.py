"""SQLite transaction boundary; external calls never run inside transactions."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat()


class Conflict(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = path
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS incidents (
                  id TEXT PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT NOT NULL,
                  status TEXT NOT NULL DEFAULT 'open', version INTEGER NOT NULL DEFAULT 1,
                  analysis TEXT, feedback TEXT);
                CREATE TABLE IF NOT EXISTS memories (
                  id TEXT PRIMARY KEY, incident_id TEXT UNIQUE NOT NULL,
                  content TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL,
                  sync_state TEXT NOT NULL DEFAULT 'pending', sync_error TEXT);
                CREATE TABLE IF NOT EXISTS investigations (
                  id TEXT PRIMARY KEY, incident_id TEXT NOT NULL,
                  payload TEXT NOT NULL, created_at TEXT NOT NULL);
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _incident(self, row):
        if row is None:
            raise KeyError("Incident not found")
        result = dict(row)
        result.update(json.loads(result.pop("payload")))
        for key in ("analysis", "feedback"):
            result[key] = json.loads(result[key]) if result[key] else None
        return result

    def create(self, payload, identifier=None):
        identifier = identifier or "INC-" + uuid4().hex[:8].upper()
        with self.connection() as db:
            db.execute(
                "INSERT INTO incidents(id,payload,created_at) VALUES(?,?,?)", (identifier, json.dumps(payload), now())
            )
        return self.get(identifier)

    def get(self, identifier):
        with self.connection() as db:
            return self._incident(db.execute("SELECT * FROM incidents WHERE id=?", (identifier,)).fetchone())

    def list_incidents(self, limit=100, offset=0):
        with self.connection() as db:
            return [
                self._incident(r)
                for r in db.execute(
                    "SELECT * FROM incidents ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
                )
            ]

    def analysis(self, identifier, result, version):
        with self.connection() as db:
            cursor = db.execute(
                "UPDATE incidents SET analysis=?,version=version+1 WHERE id=? AND version=? AND status='open'",
                (json.dumps(result), identifier, version),
            )
            if cursor.rowcount != 1:
                raise Conflict("Incident changed or is already resolved; reload before investigating")
            db.execute(
                "INSERT INTO investigations VALUES(?,?,?,?)", (uuid4().hex, identifier, json.dumps(result), now())
            )

    def feedback(self, identifier, feedback):
        incident = self.get(identifier)
        content = "\n".join(
            [
                f"Incident: {incident['title']} ({identifier})",
                f"Service: {incident['service']}; environment: {incident['environment']}",
                f"Symptoms: {incident['description']}",
                f"Logs: {incident['logs']}",
                f"Engineer-reported outcome: {feedback['outcome']}",
                f"Root cause: {feedback['root_cause']}",
                f"Resolution or attempted fix: {feedback['resolution']}",
                f"Failed attempts: {feedback['failed_attempts']}",
            ]
        )
        memory = {**feedback, "title": incident["title"], "service": incident["service"], "source_id": identifier}
        with self.connection() as db:
            cursor = db.execute(
                "UPDATE incidents SET feedback=?,status=?,version=version+1 WHERE id=? AND version=? AND status='open'",
                (
                    json.dumps(feedback),
                    "resolved" if feedback["outcome"] == "resolved" else "open",
                    identifier,
                    feedback["version"],
                ),
            )
            if cursor.rowcount != 1:
                raise Conflict("Incident changed or is already resolved; reload before saving")
            db.execute(
                "INSERT INTO memories VALUES(?,?,?,?,?,?,NULL) ON CONFLICT(incident_id) DO UPDATE SET content=excluded.content,payload=excluded.payload,sync_state='pending',sync_error=NULL",
                (uuid4().hex, identifier, content, json.dumps(memory), now(), "pending"),
            )

    def memories(self):
        with self.connection() as db:
            return [
                {**dict(r), "payload": json.loads(r["payload"])}
                for r in db.execute("SELECT * FROM memories ORDER BY created_at DESC")
            ]

    def sync_result(self, identifier, state, error=None, content=None):
        with self.connection() as db:
            if content is None:
                db.execute(
                    "UPDATE memories SET sync_state=?,sync_error=? WHERE incident_id=?", (state, error, identifier)
                )
            else:
                db.execute(
                    "UPDATE memories SET sync_state=?,sync_error=? WHERE incident_id=? AND content=?",
                    (state, error, identifier, content),
                )

    def stats(self):
        with self.connection() as db:
            total = db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0]
            resolved = db.execute("SELECT COUNT(*) FROM incidents WHERE status='resolved'").fetchone()[0]
            analyzed = db.execute("SELECT COUNT(*) FROM investigations").fetchone()[0]
        memories = self.memories()
        durations = [
            m["payload"]["duration_minutes"]
            for m in memories
            if m["payload"].get("duration_minutes") and m["payload"]["outcome"] == "resolved"
        ]
        return {
            "incidents": total,
            "open": total - resolved,
            "resolved": resolved,
            "investigations": analyzed,
            "memories": len(memories),
            "synced": sum(m["sync_state"] == "synced" for m in memories),
            "mean_resolution_minutes": round(sum(durations) / len(durations), 1) if durations else None,
            "duration_sample_size": len(durations),
        }
