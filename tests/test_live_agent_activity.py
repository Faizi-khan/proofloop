import time

from backend.app import create_app
import backend.app as app_module
from backend.persistence_v11 import InvestigationStore


def test_store_records_stages_before_completion(tmp_path):
    store = InvestigationStore(tmp_path / "live.sqlite3")
    run = store.start_run({"request": {"description": "Refund"}})
    run_id = run["run_id"]

    store.record_stage(run_id, {
        "stage": "intake",
        "status": "completed",
        "details": {"confidence": 0.8}
    })

    current = store.get_run(run_id)
    assert current["status"] == "running"
    assert current["report"]["stages"][0]["stage"] == "intake"
    assert current["events"][-1]["event_type"] == "stage_recorded"
    assert store.verify_chain(run_id)["valid"] is True

    store.complete_run(run_id, {
        "status": "escalated",
        "stages": current["report"]["stages"],
        "summary": "Human review required."
    })
    assert store.get_run(run_id)["status"] == "escalated"
    assert store.verify_chain(run_id)["valid"] is True


def test_live_activity_page_is_read_only(tmp_path):
    app = create_app({
        "TESTING": True,
        "INVESTIGATION_DATABASE": str(tmp_path / "page.sqlite3")
    })
    response = app.test_client().get("/live-agent-activity")
    assert response.status_code == 200
    assert b"Live Agent Activity" in response.data
    assert b"cannot approve cases" in response.data


def test_live_investigation_api_records_real_stage_callback(
    tmp_path, monkeypatch
):
    app = create_app({
        "TESTING": True,
        "INVESTIGATION_DATABASE": str(tmp_path / "api.sqlite3")
    })

    class FakeOrchestrator:
        def investigate(self, request, case=None, evidence=None, facts=None,
                        on_stage=None):
            stage = {
                "stage": "intake",
                "status": "completed",
                "details": {"agent": "test"}
            }
            if on_stage:
                on_stage(stage)
            return {
                "status": "ready_for_human_decision",
                "summary": "Test run complete.",
                "stages": [stage],
                "intelligence": {},
                "escalation_required": False,
                "approval_blocked": False,
                "human_approval_required": True
            }

    monkeypatch.setattr(app_module, "OrchestratorAgent", FakeOrchestrator)
    client = app.test_client()
    response = client.post(
        "/api/v1/live-investigations",
        json={"request": {"description": "Test investigation"}}
    )
    assert response.status_code == 202
    run_id = response.get_json()["run_id"]

    result = None
    for _ in range(50):
        result = client.get(
            f"/api/v1/live-investigations/{run_id}"
        ).get_json()
        if result["status"] != "running":
            break
        time.sleep(0.02)

    assert result["status"] == "ready_for_human_decision"
    assert result["report"]["stages"][0]["stage"] == "intake"
    assert any(
        event["event_type"] == "stage_recorded"
        for event in result["events"]
    )
    integrity = client.get(
        f"/api/v1/persistent-investigations/{run_id}/verify"
    ).get_json()
    assert integrity["valid"] is True



def test_fixed_demo_endpoint_starts_simulated_run(tmp_path, monkeypatch):
    app = create_app({
        "TESTING": True,
        "INVESTIGATION_DATABASE": str(tmp_path / "demo.sqlite3")
    })

    captured = {}

    class FakeOrchestrator:
        def investigate(self, request, case=None, evidence=None, facts=None,
                        on_stage=None):
            captured["request"] = request
            captured["case"] = case
            captured["evidence"] = evidence
            captured["facts"] = facts

            stage = {
                "stage": "intake",
                "status": "completed",
                "details": {"agent": "IntakeAgent"}
            }
            if on_stage:
                on_stage(stage)

            return {
                "status": "escalated",
                "summary": "Demo completed; human review required.",
                "stages": [stage],
                "intelligence": {"mode": "fallback"},
                "escalation_required": True,
                "approval_blocked": True,
                "human_approval_required": True
            }

    monkeypatch.setattr(
        app_module, "OrchestratorAgent", FakeOrchestrator
    )
    client = app.test_client()
    response = client.post("/api/v1/live-investigations/demo")
    assert response.status_code == 202
    payload = response.get_json()
    assert payload["demo"] is True

    run_id = payload["run_id"]
    result = None
    for _ in range(50):
        result = client.get(
            f"/api/v1/live-investigations/{run_id}"
        ).get_json()
        if result["status"] != "running":
            break
        time.sleep(0.02)

    assert result["status"] == "escalated"
    assert len(captured["evidence"]) == 4
    assert all(
        item["source"] == "SIMULATED DEMO DATA"
        for item in captured["evidence"]
    )
    assert captured["facts"]["purchase_age_days"] == 7
    assert result["report"]["approval_blocked"] is True
