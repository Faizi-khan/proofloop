import json
import sqlite3
from pathlib import Path
from uuid import uuid4


def connect(database):
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database):
    Path(database).parent.mkdir(parents=True, exist_ok=True)

    with connect(database) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                case_id TEXT PRIMARY KEY,
                incident_type TEXT NOT NULL,
                description TEXT NOT NULL,
                confidence REAL NOT NULL,
                priority TEXT NOT NULL,
                needs_human_review INTEGER NOT NULL,
                required_evidence TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS case_evidence (
                evidence_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                evidence_type TEXT NOT NULL,
                reference TEXT NOT NULL,
                source TEXT NOT NULL,
                notes TEXT NOT NULL,
                review_status TEXT NOT NULL,
                reviewer TEXT,
                review_reason TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(case_id) REFERENCES cases(case_id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS case_events (
                event_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(case_id) REFERENCES cases(case_id)
            )
        """)


def record_event(db, case_id, event_type, actor, details, created_at):
    db.execute("""
        INSERT INTO case_events
        (event_id, case_id, event_type, actor, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        str(uuid4()), case_id, event_type, actor,
        json.dumps(details), created_at
    ))


def insert_case(database, case):
    with connect(database) as db:
        db.execute("""
            INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            case["case_id"], case["incident_type"],
            case["description"], case["confidence"],
            case["priority"], int(case["needs_human_review"]),
            json.dumps(case["required_evidence"]),
            case["status"], case["created_at"]
        ))
        record_event(
            db, case["case_id"], "case_created",
            "system",
            {"incident_type": case["incident_type"]},
            case["created_at"]
        )


def _case(row):
    if row is None:
        return None
    result = dict(row)
    result["required_evidence"] = json.loads(result["required_evidence"])
    result["needs_human_review"] = bool(result["needs_human_review"])
    return result


def get_case(database, case_id):
    with connect(database) as db:
        row = db.execute(
            "SELECT * FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()
    return _case(row)


def list_cases(database, limit=50):
    with connect(database) as db:
        rows = db.execute("""
            SELECT * FROM cases ORDER BY created_at DESC LIMIT ?
        """, (limit,)).fetchall()
    return [_case(row) for row in rows]


def get_statistics(database):
    with connect(database) as db:
        total = db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        categories = db.execute("""
            SELECT incident_type, COUNT(*) FROM cases GROUP BY incident_type
        """).fetchall()
        statuses = db.execute("""
            SELECT status, COUNT(*) FROM cases GROUP BY status
        """).fetchall()
        evidence_total = db.execute(
            "SELECT COUNT(*) FROM case_evidence"
        ).fetchone()[0]

    return {
        "total_cases": total,
        "by_category": dict(categories),
        "by_status": dict(statuses),
        "evidence_items": evidence_total
    }


def add_evidence(database, case_id, evidence, timestamp):
    evidence_id = str(uuid4())
    with connect(database) as db:
        db.execute("""
            INSERT INTO case_evidence
            (evidence_id, case_id, evidence_type, reference, source,
             notes, review_status, reviewer, review_reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'submitted', NULL, NULL, ?)
        """, (
            evidence_id, case_id, evidence["evidence_type"],
            evidence["reference"], evidence["source"],
            evidence["notes"], timestamp
        ))

        db.execute("""
            UPDATE cases SET status = 'evidence_review'
            WHERE case_id = ? AND status = 'awaiting_evidence'
        """, (case_id,))

        record_event(
            db, case_id, "evidence_submitted", evidence["source"],
            {"evidence_id": evidence_id,
             "evidence_type": evidence["evidence_type"]},
            timestamp
        )

    return evidence_id


def list_evidence(database, case_id):
    with connect(database) as db:
        rows = db.execute("""
            SELECT * FROM case_evidence
            WHERE case_id = ? ORDER BY created_at
        """, (case_id,)).fetchall()
    return [dict(row) for row in rows]


def review_evidence(database, case_id, evidence_id,
                    status, reviewer, reason, timestamp):
    with connect(database) as db:
        row = db.execute("""
            SELECT * FROM case_evidence
            WHERE evidence_id = ? AND case_id = ?
        """, (evidence_id, case_id)).fetchone()

        if row is None:
            return None

        if row["review_status"] != "submitted":
            raise ValueError("Evidence has already been reviewed")

        db.execute("""
            UPDATE case_evidence
            SET review_status = ?, reviewer = ?, review_reason = ?
            WHERE evidence_id = ?
        """, (status, reviewer, reason, evidence_id))

        record_event(
            db, case_id, "evidence_reviewed", reviewer,
            {"evidence_id": evidence_id,
             "review_status": status, "reason": reason},
            timestamp
        )

        required_row = db.execute("""
            SELECT required_evidence FROM cases WHERE case_id = ?
        """, (case_id,)).fetchone()

        required = json.loads(required_row["required_evidence"])
        accepted_rows = db.execute("""
            SELECT evidence_type FROM case_evidence
            WHERE case_id = ? AND review_status = 'accepted'
        """, (case_id,)).fetchall()

        accepted = {r["evidence_type"] for r in accepted_rows}
        complete = all(item in accepted for item in required)

        if complete:
            db.execute("""
                UPDATE cases SET status = 'ready_for_review'
                WHERE case_id = ?
            """, (case_id,))
            record_event(
                db, case_id, "evidence_complete", "system",
                {"required_evidence": required}, timestamp
            )
        else:
            db.execute("""
                UPDATE cases SET status = 'evidence_review'
                WHERE case_id = ?
            """, (case_id,))

        return dict(db.execute("""
            SELECT * FROM case_evidence WHERE evidence_id = ?
        """, (evidence_id,)).fetchone())


def make_decision(database, case_id, decision, actor, reason, timestamp):
    with connect(database) as db:
        case = db.execute(
            "SELECT * FROM cases WHERE case_id = ?", (case_id,)
        ).fetchone()

        if case is None:
            return None

        if case["status"] != "ready_for_review":
            raise ValueError(
                "Decision blocked: all required evidence must be accepted"
            )

        latest_challenge = db.execute("""
            SELECT details FROM case_events
            WHERE case_id = ? AND event_type = 'challenge_completed'
            ORDER BY rowid DESC LIMIT 1
        """, (case_id,)).fetchone()

        if latest_challenge is None:
            raise ValueError(
                "Decision blocked: Challenge Agent has not reviewed this case"
            )

        challenge_result = json.loads(latest_challenge["details"])

        if challenge_result.get("challenge_status") != "passed":
            raise ValueError(
                "Decision blocked: Challenge Agent has blocking findings"
            )

        latest_policy = db.execute("""
            SELECT details FROM case_events
            WHERE case_id = ? AND event_type = 'policy_evaluated'
            ORDER BY rowid DESC LIMIT 1
        """, (case_id,)).fetchone()

        if latest_policy is None:
            raise ValueError(
                "Decision blocked: Policy Agent has not evaluated this case"
            )

        policy_result = json.loads(latest_policy["details"])

        if policy_result.get("policy_status") != "passed":
            raise ValueError(
                "Decision blocked: Policy Agent has blocking findings"
            )

        new_status = "approved" if decision == "approve" else "rejected"

        db.execute("""
            UPDATE cases SET status = ? WHERE case_id = ?
        """, (new_status, case_id))

        record_event(
            db, case_id, "decision_recorded", actor,
            {"decision": decision, "reason": reason},
            timestamp
        )

        return new_status


def get_events(database, case_id):
    with connect(database) as db:
        rows = db.execute("""
            SELECT * FROM case_events
            WHERE case_id = ? ORDER BY created_at, rowid
        """, (case_id,)).fetchall()

    result = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item["details"])
        result.append(item)
    return result


def record_challenge(database, case_id, result, timestamp):
    with connect(database) as db:
        record_event(
            db,
            case_id,
            "challenge_completed",
            "ChallengeAgent",
            result,
            timestamp
        )


def record_policy_result(database, case_id, result, timestamp):
    with connect(database) as db:
        record_event(
            db,
            case_id,
            "policy_evaluated",
            "PolicyAgent",
            result,
            timestamp
        )


def initialize_action_table(database):
    with connect(database) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS actions (
                action_id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL UNIQUE,
                action_type TEXT NOT NULL,
                amount_minor INTEGER NOT NULL,
                currency TEXT NOT NULL,
                idempotency_key TEXT NOT NULL UNIQUE,
                execution_status TEXT NOT NULL,
                receipt TEXT NOT NULL,
                verification_status TEXT NOT NULL DEFAULT 'pending',
                verification_details TEXT,
                created_at TEXT NOT NULL,
                verified_at TEXT,
                FOREIGN KEY(case_id) REFERENCES cases(case_id)
            )
        """)


def get_action(database, action_id):
    import json

    with connect(database) as db:
        row = db.execute(
            "SELECT * FROM actions WHERE action_id = ?",
            (action_id,)
        ).fetchone()

    if row is None:
        return None

    result = dict(row)
    result["receipt"] = json.loads(result["receipt"])

    if result["verification_details"]:
        result["verification_details"] = json.loads(
            result["verification_details"]
        )

    return result


def get_action_by_key(database, idempotency_key):
    import json

    with connect(database) as db:
        row = db.execute(
            "SELECT * FROM actions WHERE idempotency_key = ?",
            (idempotency_key,)
        ).fetchone()

    if row is None:
        return None

    result = dict(row)
    result["receipt"] = json.loads(result["receipt"])

    if result["verification_details"]:
        result["verification_details"] = json.loads(
            result["verification_details"]
        )

    return result


def create_action(database, action):
    import json

    with connect(database) as db:
        db.execute("""
            INSERT INTO actions (
                action_id, case_id, action_type, amount_minor,
                currency, idempotency_key, execution_status,
                receipt, verification_status, verification_details,
                created_at, verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, NULL)
        """, (
            action["action_id"],
            action["case_id"],
            action["action_type"],
            action["amount_minor"],
            action["currency"],
            action["idempotency_key"],
            action["execution_status"],
            json.dumps(action["receipt"]),
            action["created_at"]
        ))

        record_event(
            db, action["case_id"], "action_executed",
            "ExecutionAgent",
            {
                "action_id": action["action_id"],
                "action_type": action["action_type"],
                "amount_minor": action["amount_minor"],
                "currency": action["currency"],
                "execution_status": action["execution_status"]
            },
            action["created_at"]
        )


def save_verification(database, action_id, result, timestamp):
    import json

    with connect(database) as db:
        row = db.execute(
            "SELECT case_id FROM actions WHERE action_id = ?",
            (action_id,)
        ).fetchone()

        if row is None:
            return False

        db.execute("""
            UPDATE actions
            SET verification_status = ?,
                verification_details = ?,
                verified_at = ?
            WHERE action_id = ?
        """, (
            result["verification_status"],
            json.dumps(result),
            timestamp,
            action_id
        ))

        record_event(
            db, row["case_id"], "action_verified",
            "VerificationAgent",
            {
                "action_id": action_id,
                "verification_status": result["verification_status"],
                "findings": result["findings"]
            },
            timestamp
        )

    return True
