import pytest
from backend.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "policy_test.db")
    })
    with app.test_client() as client:
        yield client


def create_refund_case(client):
    response = client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund for my order."}
    )
    return response.json["case_id"], response.json["required_evidence"]


def prepare_case(client):
    case_id, required = create_refund_case(client)

    for index, evidence_type in enumerate(required):
        response = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            json={
                "evidence_type": evidence_type,
                "reference": f"proof-{index}",
                "source": "customer"
            }
        )
        evidence_id = response.json["evidence_id"]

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

    return case_id


def check_policy(client, case_id, facts):
    return client.post(
        f"/api/v1/cases/{case_id}/policy-check",
        json={"facts": facts}
    )


def test_policy_passes_valid_refund(client):
    case_id = prepare_case(client)
    response = check_policy(client, case_id, {
        "purchase_age_days": 10,
        "proof_of_purchase": True,
        "item_condition": "unused"
    })
    assert response.status_code == 200
    assert response.json["passed"] is True


def test_policy_blocks_expired_refund(client):
    case_id = prepare_case(client)
    response = check_policy(client, case_id, {
        "purchase_age_days": 45,
        "proof_of_purchase": True,
        "item_condition": "unused"
    })
    assert response.json["passed"] is False
    assert response.json["findings"][0]["code"] == "REFUND_WINDOW_EXCEEDED"


def test_policy_blocks_missing_receipt(client):
    case_id = prepare_case(client)
    response = check_policy(client, case_id, {
        "purchase_age_days": 10,
        "proof_of_purchase": False,
        "item_condition": "unused"
    })
    assert response.json["passed"] is False


def test_policy_blocks_missing_facts(client):
    case_id = prepare_case(client)
    response = check_policy(client, case_id, {
        "purchase_age_days": 10
    })
    assert response.json["passed"] is False
    assert response.json["findings"][0]["code"] == "MISSING_POLICY_FACTS"


def test_policy_rejects_invalid_age(client):
    case_id = prepare_case(client)
    response = check_policy(client, case_id, {
        "purchase_age_days": -1,
        "proof_of_purchase": True,
        "item_condition": "unused"
    })
    assert response.status_code == 400


def test_decision_blocked_without_policy(client):
    case_id = prepare_case(client)

    response = client.post(
        f"/api/v1/cases/{case_id}/decision",
        json={
            "decision": "approve",
            "actor": "reviewer",
            "reason": "Evidence and challenge passed"
        }
    )
    assert response.status_code == 409
    assert "Policy Agent" in response.json["error"]


def test_policy_result_recorded_in_ledger(client):
    case_id = prepare_case(client)
    check_policy(client, case_id, {
        "purchase_age_days": 10,
        "proof_of_purchase": True,
        "item_condition": "unused"
    })

    events = client.get(
        f"/api/v1/cases/{case_id}/events"
    ).json["events"]

    assert any(
        event["event_type"] == "policy_evaluated"
        for event in events
    )


def test_policy_requires_successful_challenge(client):
    case_id, required = create_refund_case(client)

    for index, evidence_type in enumerate(required):
        response = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            json={
                "evidence_type": evidence_type,
                "reference": f"proof-{index}",
                "source": "customer"
            }
        )
        evidence_id = response.json["evidence_id"]

        client.post(
            f"/api/v1/cases/{case_id}/evidence/{evidence_id}/review",
            json={
                "status": "accepted",
                "reviewer": "reviewer",
                "reason": "Checked"
            }
        )

    response = check_policy(client, case_id, {
        "purchase_age_days": 10,
        "proof_of_purchase": True,
        "item_condition": "unused"
    })
    assert response.status_code == 409
