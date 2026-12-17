"""Transactional store interface shared by SQLite and Postgres."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def now():
    return datetime.now(timezone.utc).isoformat()


class Conflict(Exception):
    pass


class Store:
    """SQLite locally; Postgres when a connection URL is configured.

    Workspaces use fixed separate schemas on Postgres and separate files locally.
    No user-controlled identifiers are interpolated into SQL.
    """

    def __init__(self, path, database_url="", demo=False, schema=None):
        self.path = str(path) + (".demo" if demo else "")
        self.url = database_url
        self.schema = schema or ("recallops_demo" if demo else "public")
        if not self.url:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connection(migrate=True) as db:
            if self.url:
                db.execute("SELECT pg_advisory_xact_lock(8120842)")
            db.execute("""CREATE TABLE IF NOT EXISTS incidents (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open', version INTEGER NOT NULL DEFAULT 1,
                analysis TEXT, feedback TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS investigations (
                id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL)""")
            if not self.url:
                columns = db.execute("PRAGMA table_info(memories)").fetchall()
                if columns and "attempt" not in {r["name"] for r in columns}:
                    db.execute("ALTER TABLE memories RENAME TO memories_legacy")
                    self._create_memories(db)
                    db.execute("""INSERT INTO memories(id,incident_id,attempt,content,payload,created_at,sync_state,sync_error)
                        SELECT id,incident_id,1,content,payload,created_at,'pending',NULL FROM memories_legacy""")
                    db.execute("DROP TABLE memories_legacy")
            self._create_memories(db)
            db.execute("CREATE INDEX IF NOT EXISTS memories_sync_idx ON memories(sync_state,created_at)")
            db.execute(
                "CREATE INDEX IF NOT EXISTS investigations_incident_idx ON investigations(incident_id,created_at)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS incidents_created_idx ON incidents(created_at)")

    @staticmethod
    def _create_memories(db):
        db.execute("""CREATE TABLE IF NOT EXISTS memories (
            id TEXT PRIMARY KEY, incident_id TEXT NOT NULL, attempt INTEGER NOT NULL,
            content TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL,
            sync_state TEXT NOT NULL DEFAULT 'pending', sync_error TEXT,
            UNIQUE(incident_id,attempt))""")

    @contextmanager
    def connection(self, migrate=False):
        if self.url:
            import psycopg
            from psycopg import sql
            from psycopg.rows import dict_row

            with psycopg.connect(self.url, row_factory=dict_row, connect_timeout=10) as conn:
                if migrate:
                    conn.execute("SELECT pg_advisory_xact_lock(8120841)")
                    conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(self.schema)))
                conn.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(self.schema)))
                yield _PostgresConnection(conn)
        else:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                if migrate:
                    db.execute("PRAGMA journal_mode=WAL")
                    db.execute("BEGIN IMMEDIATE")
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
        identifier = identifier or "INC-" + uuid4().hex[:12].upper()
        with self.connection() as db:
            db.execute(
                "INSERT INTO incidents(id,payload,created_at) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",
                (identifier, json.dumps(payload), now()),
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
                    "SELECT * FROM incidents ORDER BY created_at DESC,id LIMIT ? OFFSET ?", (limit, offset)
                )
            ]

    def history(self, identifier, limit=100, offset=0):
        self.get(identifier)
        with self.connection() as db:
            return [
                {**dict(r), "payload": json.loads(r["payload"])}
                for r in db.execute(
                    "SELECT * FROM investigations WHERE incident_id=? ORDER BY created_at DESC,id LIMIT ? OFFSET ?",
                    (identifier, limit, offset),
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
        memory = {
            **feedback,
            **{k: incident[k] for k in ("title", "service", "environment", "severity")},
            "source_id": identifier,
        }
        memory_id = uuid4().hex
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
            attempt = db.execute(
                "SELECT COALESCE(MAX(attempt),0)+1 AS n FROM memories WHERE incident_id=?", (identifier,)
            ).fetchone()["n"]
            db.execute(
                """INSERT INTO memories(id,incident_id,attempt,content,payload,created_at,sync_state)
                          VALUES(?,?,?,?,?,?,'pending')""",
                (memory_id, identifier, attempt, content, json.dumps(memory), now()),
            )
        return memory_id

    @staticmethod
    def _memory(row):
        return {**dict(row), "payload": json.loads(row["payload"])}

    def import_reference(self, identifier, content, payload):
        if payload.get("outcome") != "reference":
            raise ValueError("Only external references may be imported")
        with self.connection() as db:
            cursor = db.execute(
                """INSERT INTO memories(id,incident_id,attempt,content,payload,created_at,sync_state)
                   VALUES(?,?,1,?,?,?,'pending') ON CONFLICT DO NOTHING""",
                (identifier, identifier, content, json.dumps(payload), now()),
            )
            return cursor.rowcount == 1

    def import_case(self, identifier, payload):
        with self.connection() as db:
            cursor = db.execute(
                "INSERT INTO incidents(id,payload,created_at) VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",
                (identifier, json.dumps(payload), now()),
            )
            return cursor.rowcount == 1

    def memory(self, memory_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            if row is None:
                raise KeyError("Memory not found")
            return self._memory(row)

    def memories(self, limit=100, offset=0, q="", pending_for=None):
        # Literal search; use SQL for filtering and pagination.
        where, params = [], []
        if q:
            where.append("LOWER(content) LIKE ? ESCAPE '!'")
            params.append("%" + q.lower().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%")
        if pending_for:
            where.append("sync_state<>?")
            params.append(pending_for)
        clause = " WHERE " + " AND ".join(where) if where else ""
        order = "ASC" if pending_for else "DESC"
        with self.connection() as db:
            return [
                self._memory(r)
                for r in db.execute(
                    f"SELECT * FROM memories{clause} ORDER BY created_at {order},id LIMIT ? OFFSET ?",
                    (*params, limit, offset),
                )
            ]

    def candidates(self, terms, limit=200):
        if not terms:
            return []
        terms = sorted(terms)[:40]
        # Tokens are matched in SQL; bounded candidates are then ranked in the simulator.
        clauses = " OR ".join("LOWER(content) LIKE ?" for _ in terms)
        with self.connection() as db:
            return [
                self._memory(r)
                for r in db.execute(
                    f"SELECT * FROM memories WHERE {clauses} ORDER BY created_at DESC LIMIT ?",
                    (*["%" + t + "%" for t in terms], limit),
                )
            ]

    def sync_result(self, identifier, state, error=None, content=None):
        with self.connection() as db:
            if content is not None:
                db.execute(
                    "UPDATE memories SET sync_state=?,sync_error=? WHERE (id=? OR incident_id=?) AND content=?",
                    (state, error, identifier, identifier, content),
                )
            else:
                db.execute("UPDATE memories SET sync_state=?,sync_error=? WHERE id=?", (state, error, identifier))

    def public_dataset_counts(self):
        """Aggregate only the known public-source records, never private incident data."""
        with self.connection() as db:
            outcome = "payload::jsonb->>'outcome'" if self.url else "json_extract(payload,'$.outcome')"
            dataset = "payload::jsonb->>'dataset'" if self.url else "json_extract(payload,'$.dataset')"
            refs = db.execute(
                f"""SELECT COUNT(*) AS total,
                COUNT(CASE WHEN sync_state='synced' THEN 1 END) AS synced
                FROM memories WHERE id LIKE ?
                AND {outcome}='reference' AND {dataset}='Postmortems.app'""",
                ("REF-PM-%",),
            ).fetchone()
            cases = db.execute("SELECT COUNT(*) AS total FROM incidents WHERE id LIKE ?", ("CASE-LOG-%",)).fetchone()
        return {
            "postmortems": {"references": refs["total"], "hindsight_synced": refs["synced"]},
            "loghub": {"cases": cases["total"]},
        }

    def stats(self):
        with self.connection() as db:
            counts = db.execute(
                "SELECT COUNT(*) AS total, COUNT(CASE WHEN status='resolved' THEN 1 END) AS resolved FROM incidents"
            ).fetchone()
            analyzed = db.execute("SELECT COUNT(*) AS n FROM investigations").fetchone()["n"]
            extract = "payload::jsonb->>'outcome'" if self.url else "json_extract(payload,'$.outcome')"
            duration = (
                "(payload::jsonb->>'duration_minutes')::numeric"
                if self.url
                else "json_extract(payload,'$.duration_minutes')"
            )
            mem = db.execute(f"""SELECT COUNT(*) AS total,
                COUNT(CASE WHEN sync_state='synced' THEN 1 END) AS synced,
                COUNT(CASE WHEN {extract}='reference' THEN 1 END) AS external_references,
                COUNT(CASE WHEN sync_state IN ('pending','failed') THEN 1 END) AS pending,
                AVG(CASE WHEN {extract}='resolved' THEN {duration} END) AS mean,
                COUNT(CASE WHEN {extract}='resolved' THEN {duration} END) AS sample
                FROM memories""").fetchone()
        return {
            "incidents": counts["total"],
            "open": counts["total"] - counts["resolved"],
            "resolved": counts["resolved"],
            "investigations": analyzed,
            "memories": mem["total"],
            "synced": mem["synced"],
            "external_references": mem["external_references"],
            "pending": mem["pending"],
            "mean_resolution_minutes": round(float(mem["mean"]), 1) if mem["mean"] is not None else None,
            "duration_sample_size": mem["sample"],
        }

    def reset(self):
        with self.connection() as db:
            for table in ("investigations", "memories", "incidents"):
                db.execute(f"DELETE FROM {table}")


class _PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, parameters=()):
        return self.connection.execute(query.replace("?", "%s"), parameters)
