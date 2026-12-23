from backend.app import app


def test_orchestration_api_requires_json_object():
    response = app.test_client().post(
        "/api/v1/investigations/run",
        json=[]
    )
    assert response.status_code == 400


def test_orchestration_api_requires_request():
    response = app.test_client().post(
        "/api/v1/investigations/run",
        json={"case": {"case_id": "C1"}}
    )
    assert response.status_code == 400


def test_orchestration_api_returns_intake_report():
    response = app.test_client().post(
        "/api/v1/investigations/run",
        json={
            "request": {
                "description": "Customer requests a refund"
            }
        }
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["api_version"] == "1.0.0"
    assert body["report_type"] == "orchestrated_investigation"
    assert body["report"]["status"] == "awaiting_case"


def test_orchestration_api_rejects_invalid_evidence_type():
    response = app.test_client().post(
        "/api/v1/investigations/run",
        json={
            "request": {"description": "Refund"},
            "evidence": "not-a-list"
        }
    )
    assert response.status_code == 400
