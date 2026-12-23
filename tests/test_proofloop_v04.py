import pytest
from backend.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "proofloop_test.db")
    })
    with app.test_client() as client:
        yield client


def create_refund_case(client):
    response = client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund for my order."}
    )
    assert response.status_code == 201
    return response.json["case_id"], response.json["required_evidence"]


def test_version_is_070(client):
    assert client.get("/health").json["version"] == "0.7.0"


def test_case_creation_records_ledger_event(client):
    case_id, _ = create_refund_case(client)
    events = client.get(
        f"/api/v1/cases/{case_id}/events"
    ).json["events"]
    assert events[0]["event_type"] == "case_created"


def test_evidence_submission(client):
    case_id, required = create_refund_case(client)
    response = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        json={
            "evidence_type": required[0],
            "reference": "document-001",
            "source": "customer",
            "notes": "Payment receipt supplied"
        }
    )
    assert response.status_code == 201
    assert response.json["review_status"] == "submitted"


def test_unrequired_evidence_rejected(client):
    case_id, _ = create_refund_case(client)
    response = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        json={
            "evidence_type": "random_document",
            "reference": "doc-1",
            "source": "customer"
        }
    )
    assert response.status_code == 400


def test_decision_blocked_before_evidence(client):
    case_id, _ = create_refund_case(client)
    response = client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "approve",
            "actor": "reviewer-1",
            "reason": "Looks valid"
        }
    )
    assert response.status_code == 409


def test_complete_evidence_allows_decision(client):
    case_id, required = create_refund_case(client)

    for index, evidence_type in enumerate(required):
        submitted = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            json={
                "evidence_type": evidence_type,
                "reference": f"document-{index}",
                "source": "customer",
                "notes": "Supplied for review"
            }
        )
        assert submitted.status_code == 201
        evidence_id = submitted.json["evidence_id"]

        reviewed = client.post(
            f"/api/v1/cases/{case_id}/evidence/{evidence_id}/review",
            json={
                "status": "accepted",
                "reviewer": "human-reviewer",
                "reason": "Checked and accepted"
            }
        )
        assert reviewed.status_code == 200

    case = client.get(f"/api/v1/cases/{case_id}").json
    assert case["status"] == "ready_for_review"

    challenge = client.post(
        f"/api/v1/cases/{case_id}/challenge"
    )
    assert challenge.status_code == 200
    assert challenge.json["passed"] is True

    policy = client.post(
        f"/api/v1/cases/{case_id}/policy-check",
        json={"facts": {
            "purchase_age_days": 10,
            "proof_of_purchase": True,
            "item_condition": "unused"
        }}
    )
    assert policy.status_code == 200
    assert policy.json["passed"] is True

    decision = client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "approve",
            "actor": "human-reviewer",
            "reason": "All required evidence accepted"
        }
    )
    assert decision.status_code == 200
    assert decision.json["status"] == "approved"


def test_evidence_cannot_be_reviewed_twice(client):
    case_id, required = create_refund_case(client)
    submitted = client.post(
        f"/api/v1/cases/{case_id}/evidence",
        json={
            "evidence_type": required[0],
            "reference": "doc-1",
            "source": "customer"
        }
    )
    evidence_id = submitted.json["evidence_id"]

    payload = {
        "status": "accepted",
        "reviewer": "reviewer",
        "reason": "Checked"
    }

    first = client.post(
        f"/api/v1/cases/{case_id}/evidence/{evidence_id}/review",
        json=payload
    )
    second = client.post(
        f"/api/v1/cases/{case_id}/evidence/{evidence_id}/review",
        json=payload
    )

    assert first.status_code == 200
    assert second.status_code == 409


def test_evidence_and_decision_are_in_ledger(client):
    case_id, required = create_refund_case(client)

    for index, evidence_type in enumerate(required):
        submitted = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            json={
                "evidence_type": evidence_type,
                "reference": f"doc-{index}",
                "source": "customer"
            }
        )
        evidence_id = submitted.json["evidence_id"]

        client.post(
            f"/api/v1/cases/{case_id}/evidence/{evidence_id}/review",
            json={
                "status": "accepted",
                "reviewer": "reviewer",
                "reason": "Evidence checked"
            }
        )

    challenge = client.post(
        f"/api/v1/cases/{case_id}/challenge"
    )
    assert challenge.status_code == 200
    assert challenge.json["passed"] is True

    policy = client.post(
        f"/api/v1/cases/{case_id}/policy-check",
        json={"facts": {
            "purchase_age_days": 10,
            "proof_of_purchase": True,
            "item_condition": "unused"
        }}
    )
    assert policy.status_code == 200
    assert policy.json["passed"] is True

    client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "reject",
            "actor": "reviewer",
            "reason": "Policy does not permit refund"
        }
    )

    events = client.get(
        f"/api/v1/cases/{case_id}/events"
    ).json["events"]

    event_types = [event["event_type"] for event in events]
    assert "case_created" in event_types
    assert "evidence_submitted" in event_types
    assert "evidence_reviewed" in event_types
    assert "evidence_complete" in event_types
    assert "decision_recorded" in event_types
