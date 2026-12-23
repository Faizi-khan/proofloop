import pytest
from backend.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.db")
    })
    with app.test_client() as client:
        yield client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["version"] == "0.7.0"


def test_create_case(client):
    response = client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund."}
    )
    assert response.status_code == 201
    assert response.json["case_id"]
    assert response.json["incident_type"] == "refund"


def test_case_saved_and_retrieved(client):
    created = client.post(
        "/api/v1/investigate",
        json={"description": "My package is missing."}
    )
    case_id = created.json["case_id"]

    response = client.get(f"/api/v1/cases/{case_id}")
    assert response.status_code == 200
    assert response.json["case_id"] == case_id


def test_case_listing(client):
    client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund."}
    )
    response = client.get("/api/v1/cases")
    assert response.status_code == 200
    assert len(response.json["cases"]) == 1


def test_statistics(client):
    client.post(
        "/api/v1/investigate",
        json={"description": "I want a refund."}
    )
    response = client.get("/api/v1/stats")
    assert response.json["total_cases"] == 1


def test_invalid_json(client):
    response = client.post(
        "/api/v1/investigate",
        data="invalid",
        content_type="application/json"
    )
    assert response.status_code == 400


def test_missing_description(client):
    response = client.post(
        "/api/v1/investigate",
        json={}
    )
    assert response.status_code == 400


def test_unknown_case(client):
    response = client.get(
        "/api/v1/cases/does-not-exist"
    )
    assert response.status_code == 404


def test_invalid_limit(client):
    response = client.get("/api/v1/cases?limit=500")
    assert response.status_code == 400
