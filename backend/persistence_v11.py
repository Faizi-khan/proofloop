import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


GENESIS_HASH = "0" * 64


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def canonical(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


class InvestigationStore:
    def __init__(self, database="data/proofloop_investigations.sqlite3"):
        self.database = str(database)
        Path(self.database).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self):
        connection = sqlite3.connect(self.database, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self):
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS investigation_runs (
                    run_id TEXT PRIMARY KEY,
                    request_json TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS proof_events (
                    event_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    event_json TEXT NOT NULL,
                    previous_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(run_id)
                        REFERENCES investigation_runs(run_id),
                    UNIQUE(run_id, sequence)
                );

                CREATE INDEX IF NOT EXISTS idx_proof_events_run
                ON proof_events(run_id, sequence);
            """)

    @staticmethod
    def event_hash(previous_hash, event_data):
        content = previous_hash + canonical(event_data)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def _append_event(self, db, run_id, event_type, details):
        previous = db.execute(
            """SELECT sequence, event_hash
               FROM proof_events
               WHERE run_id = ?
               ORDER BY sequence DESC LIMIT 1""",
            (run_id,)
        ).fetchone()

        sequence = previous["sequence"] + 1 if previous else 1
        previous_hash = previous["event_hash"] if previous else GENESIS_HASH

        event_data = {
            "run_id": run_id,
            "sequence": sequence,
            "event_type": event_type,
            "details": details,
            "created_at": timestamp()
        }

        digest = self.event_hash(previous_hash, event_data)

        db.execute(
            """INSERT INTO proof_events
               (event_id, run_id, sequence, event_type, event_json,
                previous_hash, event_hash, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()), run_id, sequence, event_type,
                canonical(event_data), previous_hash, digest,
                event_data["created_at"]
            )
        )

        return {
            **event_data,
            "previous_hash": previous_hash,
            "event_hash": digest
        }

    def start_run(self, request_data):
        """Create a running investigation before agent work begins."""
        run_id = str(uuid.uuid4())
        created = timestamp()
        initial_report = {"stages": []}

        with self.connect() as db:
            db.execute(
                """INSERT INTO investigation_runs
                   (run_id, request_json, report_json, status,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    run_id, canonical(request_data),
                    canonical(initial_report), "running",
                    created, created
                )
            )
            self._append_event(
                db, run_id, "investigation_created",
                {"status": "running"}
            )

        return self.get_run(run_id)

    def record_stage(self, run_id, stage):
        """Append a completed stage to the run and proof ledger."""
        if not isinstance(stage, dict):
            return None

        with self.connect() as db:
            row = db.execute(
                "SELECT report_json, status FROM investigation_runs "
                "WHERE run_id = ?",
                (run_id,)
            ).fetchone()

            if row is None or row["status"] != "running":
                return None

            report = json.loads(row["report_json"])
            stages = report.setdefault("stages", [])
            stages.append(stage)

            db.execute(
                """UPDATE investigation_runs
                   SET report_json = ?, updated_at = ?
                   WHERE run_id = ?""",
                (canonical(report), timestamp(), run_id)
            )
            self._append_event(
                db, run_id, "stage_recorded", stage
            )

        return self.get_run(run_id)

    def complete_run(self, run_id, report):
        """Store the final report and close the live run."""
        status = str(report.get("status", "unknown"))

        with self.connect() as db:
            row = db.execute(
                "SELECT run_id FROM investigation_runs WHERE run_id = ?",
                (run_id,)
            ).fetchone()

            if row is None:
                return None

            db.execute(
                """UPDATE investigation_runs
                   SET report_json = ?, status = ?, updated_at = ?
                   WHERE run_id = ?""",
                (canonical(report), status, timestamp(), run_id)
            )
            self._append_event(
                db, run_id, "investigation_completed",
                {"status": status}
            )

        return self.get_run(run_id)

    def fail_run(self, run_id, error):
        """Record an unexpected worker failure without hiding it."""
        report = {
            "status": "error",
            "summary": "The live investigation worker failed.",
            "error": str(error)[:1000],
            "stages": []
        }

        with self.connect() as db:
            row = db.execute(
                "SELECT run_id FROM investigation_runs WHERE run_id = ?",
                (run_id,)
            ).fetchone()

            if row is None:
                return None

            db.execute(
                """UPDATE investigation_runs
                   SET report_json = ?, status = 'error', updated_at = ?
                   WHERE run_id = ?""",
                (canonical(report), timestamp(), run_id)
            )
            self._append_event(
                db, run_id, "investigation_failed",
                {"error": str(error)[:1000]}
            )

        return self.get_run(run_id)

    def create_run(self, request_data, report):
        run_id = str(uuid.uuid4())
        created = timestamp()
        status = report.get("status", "unknown")

        with self.connect() as db:
            db.execute(
                """INSERT INTO investigation_runs
                   (run_id, request_json, report_json, status,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    run_id, canonical(request_data), canonical(report),
                    status, created, created
                )
            )

            self._append_event(
                db, run_id, "investigation_created",
                {"status": status}
            )

            for stage in report.get("stages", []):
                self._append_event(
                    db, run_id, "stage_recorded", stage
                )

            self._append_event(
                db, run_id, "investigation_completed",
                {"status": status}
            )

        return self.get_run(run_id)

    def get_run(self, run_id):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM investigation_runs WHERE run_id = ?",
                (run_id,)
            ).fetchone()

            if row is None:
                return None

            events = db.execute(
                """SELECT event_id, sequence, event_type, event_json,
                          previous_hash, event_hash, created_at
                   FROM proof_events
                   WHERE run_id = ? ORDER BY sequence""",
                (run_id,)
            ).fetchall()

        return {
            "run_id": row["run_id"],
            "request": json.loads(row["request_json"]),
            "report": json.loads(row["report_json"]),
            "status": row["status"],
            "retry_count": row["retry_count"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "events": [
                {
                    "event_id": event["event_id"],
                    "sequence": event["sequence"],
                    "event_type": event["event_type"],
                    "details": json.loads(event["event_json"]),
                    "previous_hash": event["previous_hash"],
                    "event_hash": event["event_hash"],
                    "created_at": event["created_at"]
                }
                for event in events
            ]
        }

    def list_runs(self, limit=50):
        limit = max(1, min(int(limit), 100))
        with self.connect() as db:
            rows = db.execute(
                """SELECT run_id, status, retry_count, created_at, updated_at
                   FROM investigation_runs
                   ORDER BY created_at DESC LIMIT ?""",
                (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def record_retry(self, run_id, reason):
        with self.connect() as db:
            row = db.execute(
                "SELECT retry_count FROM investigation_runs WHERE run_id = ?",
                (run_id,)
            ).fetchone()

            if row is None:
                return None

            count = row["retry_count"] + 1
            updated = timestamp()

            db.execute(
                """UPDATE investigation_runs
                   SET retry_count = ?, updated_at = ?
                   WHERE run_id = ?""",
                (count, updated, run_id)
            )

            self._append_event(
                db, run_id, "retry_recorded",
                {"retry_count": count, "reason": str(reason)[:1000]}
            )

        return self.get_run(run_id)

    def verify_chain(self, run_id):
        with self.connect() as db:
            rows = db.execute(
                """SELECT sequence, event_json, previous_hash, event_hash
                   FROM proof_events WHERE run_id = ?
                   ORDER BY sequence""",
                (run_id,)
            ).fetchall()

        if not rows:
            return {
                "valid": False,
                "checked_events": 0,
                "reason": "No proof events found"
            }

        previous_hash = GENESIS_HASH

        for expected_sequence, row in enumerate(rows, start=1):
            event_data = json.loads(row["event_json"])

            if row["sequence"] != expected_sequence:
                return {
                    "valid": False,
                    "checked_events": expected_sequence - 1,
                    "reason": "Event sequence mismatch"
                }

            if row["previous_hash"] != previous_hash:
                return {
                    "valid": False,
                    "checked_events": expected_sequence - 1,
                    "reason": "Previous hash mismatch"
                }

            expected_hash = self.event_hash(previous_hash, event_data)

            if row["event_hash"] != expected_hash:
                return {
                    "valid": False,
                    "checked_events": expected_sequence - 1,
                    "reason": "Event hash mismatch"
                }

            previous_hash = row["event_hash"]

        return {
            "valid": True,
            "checked_events": len(rows),
            "final_hash": previous_hash
        }
