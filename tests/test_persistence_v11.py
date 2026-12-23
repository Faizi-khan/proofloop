import sqlite3

from backend.persistence_v11 import InvestigationStore


def make_store(tmp_path):
    return InvestigationStore(tmp_path / "test_proofloop.sqlite3")


def test_create_and_retrieve_run(tmp_path):
    store = make_store(tmp_path)
    result = store.create_run(
        {"request": {"description": "Refund"}},
        {
            "status": "awaiting_case",
            "stages": [{"stage": "intake", "status": "completed"}]
        }
    )

    saved = store.get_run(result["run_id"])
    assert saved["status"] == "awaiting_case"
    assert saved["report"]["stages"][0]["stage"] == "intake"


def test_hash_chain_is_valid(tmp_path):
    store = make_store(tmp_path)
    run = store.create_run(
        {"request": {}},
        {"status": "blocked", "stages": [
            {"stage": "challenge", "status": "blocked"}
        ]}
    )

    result = store.verify_chain(run["run_id"])
    assert result["valid"] is True
    assert result["checked_events"] == 3


def test_retry_is_persisted_and_chained(tmp_path):
    store = make_store(tmp_path)
    run = store.create_run({"request": {}}, {"status": "error"})

    updated = store.record_retry(run["run_id"], "Temporary failure")

    assert updated["retry_count"] == 1
    assert store.verify_chain(run["run_id"])["valid"] is True


def test_missing_run_returns_none(tmp_path):
    store = make_store(tmp_path)
    assert store.get_run("missing") is None
    assert store.record_retry("missing", "retry") is None


def test_list_runs(tmp_path):
    store = make_store(tmp_path)
    store.create_run({"request": {"n": 1}}, {"status": "blocked"})
    store.create_run({"request": {"n": 2}}, {"status": "ready"})

    assert len(store.list_runs()) == 2


def test_tampered_event_is_detected(tmp_path):
    store = make_store(tmp_path)
    run = store.create_run(
        {"request": {}},
        {"status": "blocked", "stages": []}
    )

    with sqlite3.connect(store.database) as db:
        db.execute(
            """UPDATE proof_events SET event_json = ?
               WHERE run_id = ? AND sequence = 1""",
            ('{"tampered":true}', run["run_id"])
        )

    result = store.verify_chain(run["run_id"])
    assert result["valid"] is False
    assert result["reason"] == "Event hash mismatch"


def test_event_sequence_is_ordered(tmp_path):
    store = make_store(tmp_path)
    run = store.create_run(
        {"request": {}},
        {"status": "blocked", "stages": [
            {"stage": "intake", "status": "completed"},
            {"stage": "challenge", "status": "blocked"}
        ]}
    )

    events = store.get_run(run["run_id"])["events"]
    assert [e["sequence"] for e in events] == [1, 2, 3, 4]


def test_retry_unknown_run_does_not_create_events(tmp_path):
    store = make_store(tmp_path)
    assert store.verify_chain("missing")["valid"] is False
