import pytest
from backend.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "challenge_test.db")
    })
    with app.test_client() as client:
        yield client


def create_case(client):
    response = client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund for my order."}
    )
    return response.json["case_id"], response.json["required_evidence"]


def submit_and_accept_all(client, case_id, required):
    for index, evidence_type in enumerate(required):
        response = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            json={
                "evidence_type": evidence_type,
                "reference": f"proof-{index}",
                "source": "customer",
                "notes": "Evidence supplied"
            }
        )
        assert response.status_code == 201

        evidence_id = response.json["evidence_id"]

        review = client.post(
            f"/api/v1/cases/{case_id}/evidence/{evidence_id}/review",
            json={
                "status": "accepted",
                "reviewer": "reviewer-1",
                "reason": "Checked"
            }
        )
        assert review.status_code == 200


def test_challenge_blocks_missing_evidence(client):
    case_id, _ = create_case(client)

    response = client.post(
        f"/api/v1/cases/{case_id}/challenge"
    )

    assert response.status_code == 200
    assert response.json["challenge_status"] == "blocked"
    assert "MISSING_EVIDENCE" in [
        item["code"] for item in response.json["findings"]
    ]


def test_challenge_passes_after_evidence_review(client):
    case_id, required = create_case(client)
    submit_and_accept_all(client, case_id, required)

    response = client.post(
        f"/api/v1/cases/{case_id}/challenge"
    )

    assert response.status_code == 200
    assert response.json["challenge_status"] == "passed"
    assert response.json["passed"] is True


def test_challenge_is_recorded_in_ledger(client):
    case_id, _ = create_case(client)

    client.post(f"/api/v1/cases/{case_id}/challenge")

    events = client.get(
        f"/api/v1/cases/{case_id}/events"
    ).json["events"]

    assert any(
        event["event_type"] == "challenge_completed"
        for event in events
    )


def test_unknown_case_challenge_returns_404(client):
    response = client.post(
        "/api/v1/cases/unknown/challenge"
    )
    assert response.status_code == 404


def test_decision_blocked_without_challenge(client):
    case_id, required = create_case(client)
    submit_and_accept_all(client, case_id, required)

    response = client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "approve",
            "actor": "reviewer",
            "reason": "Evidence complete"
        }
    )

    assert response.status_code == 409
    assert "Challenge Agent" in response.json["error"]


def test_decision_blocked_after_failed_challenge(client):
    case_id, _ = create_case(client)

    response = client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "approve",
            "actor": "reviewer",
            "reason": "Approve case"
        }
    )
    assert response.status_code == 409

    challenge = client.post(
        f"/api/v1/cases/{case_id}/challenge"
    )
    assert challenge.json["passed"] is False

    response = client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "approve",
            "actor": "reviewer",
            "reason": "Approve case"
        }
    )
    assert response.status_code == 409
