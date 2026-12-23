import pytest
from backend.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "execution_test.db")
    })
    with app.test_client() as client:
        yield client


def approved_case(client):
    created = client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund for my order."}
    )
    case_id = created.json["case_id"]
    required = created.json["required_evidence"]

    for index, evidence_type in enumerate(required):
        submitted = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            json={
                "evidence_type": evidence_type,
                "reference": f"proof-{index}",
                "source": "customer"
            }
        )
        evidence_id = submitted.json["evidence_id"]

        client.post(
            f"/api/v1/cases/{case_id}/evidence/{evidence_id}/review",
            json={
                "status": "accepted",
                "reviewer": "reviewer",
                "reason": "Checked"
            }
        )

    challenge = client.post(
        f"/api/v1/cases/{case_id}/challenge"
    )
    assert challenge.json["passed"] is True

    policy = client.post(
        f"/api/v1/cases/{case_id}/policy-check",
        json={"facts": {
            "purchase_age_days": 10,
            "proof_of_purchase": True,
            "item_condition": "unused"
        }}
    )
    assert policy.json["passed"] is True

    decision = client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "approve",
            "actor": "reviewer",
            "reason": "Policy and evidence checks passed"
        }
    )
    assert decision.status_code == 200
    return case_id


def execute(client, case_id, key="test-key-001"):
    return client.post(
        f"/api/v1/cases/{case_id}/execute",
        json={
            "amount_minor": 1250,
            "currency": "INR",
            "idempotency_key": key
        }
    )


def test_execution_requires_approved_case(client):
    created = client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund."}
    )
    response = execute(client, created.json["case_id"])
    assert response.status_code == 409


def test_simulated_execution_succeeds(client):
    case_id = approved_case(client)
    response = execute(client, case_id)

    assert response.status_code == 201
    assert response.json["action"]["execution_status"] == "simulated_success"
    assert response.json["action"]["receipt"]["provider"] == "PROOFLOOP_SIMULATOR"


def test_idempotent_replay_does_not_create_duplicate(client):
    case_id = approved_case(client)

    first = execute(client, case_id)
    second = execute(client, case_id)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json["idempotent_replay"] is True
    assert (
        first.json["action"]["action_id"]
        == second.json["action"]["action_id"]
    )


def test_duplicate_action_with_new_key_is_blocked(client):
    case_id = approved_case(client)

    first = execute(client, case_id, "first-key")
    second = execute(client, case_id, "second-key")

    assert first.status_code == 201
    assert second.status_code == 409


def test_execution_input_validation(client):
    case_id = approved_case(client)

    response = client.post(
        f"/api/v1/cases/{case_id}/execute",
        json={
            "amount_minor": -10,
            "currency": "INR",
            "idempotency_key": "bad-key"
        }
    )
    assert response.status_code == 400


def test_independent_verification_succeeds(client):
    case_id = approved_case(client)
    created = execute(client, case_id)
    action_id = created.json["action"]["action_id"]

    response = client.post(
        f"/api/v1/actions/{action_id}/verify"
    )

    assert response.status_code == 200
    assert response.json["verification"]["passed"] is True
    assert response.json["action"]["verification_status"] == "verified"


def test_verification_is_idempotent(client):
    case_id = approved_case(client)
    created = execute(client, case_id)
    action_id = created.json["action"]["action_id"]

    first = client.post(f"/api/v1/actions/{action_id}/verify")
    second = client.post(f"/api/v1/actions/{action_id}/verify")

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json["action"]["verification_status"] == "verified"


def test_unknown_action_verification_returns_404(client):
    response = client.post(
        "/api/v1/actions/unknown/verify"
    )
    assert response.status_code == 404


def test_execution_requires_recorded_approval_event(client):
    import sqlite3

    case_id = approved_case(client)
    database = client.application.config["DATABASE"]

    # Keep the approved status but remove its decision record.
    with sqlite3.connect(database) as db:
        db.execute(
            "DELETE FROM case_events "
            "WHERE case_id = ? AND event_type = ?",
            (case_id, "decision_recorded")
        )

    response = execute(client, case_id)
    assert response.status_code == 409
    assert "recorded approval" in response.json["error"].lower()


def test_execution_rejects_invalid_latest_approval(client):
    import sqlite3

    case_id = approved_case(client)
    database = client.application.config["DATABASE"]

    # Simulate a corrupted or invalid latest approval record.
    with sqlite3.connect(database) as db:
        db.execute(
            """
            UPDATE case_events
            SET details = ?
            WHERE case_id = ? AND event_type = ?
            """,
            ('{"decision":"reject","reason":"Not approved"}',
             case_id, "decision_recorded")
        )

    response = execute(client, case_id)
    assert response.status_code == 409
    assert "valid human approval" in response.json["error"].lower()
