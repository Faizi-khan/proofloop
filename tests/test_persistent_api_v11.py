from backend.app import create_app


def make_client(tmp_path):
    app = create_app()
    app.config["TESTING"] = True
    app.config["INVESTIGATION_DATABASE"] = str(
        tmp_path / "api_test.sqlite3"
    )
    return app.test_client()


def test_persistent_api_creates_investigation(tmp_path):
    client = make_client(tmp_path)
    response = client.post(
        "/api/v1/persistent-investigations",
        json={
            "request": {"description": "Customer requests refund"}
        }
    )

    assert response.status_code == 201
    body = response.get_json()
    assert body["run"]["run_id"]
    assert body["integrity"]["valid"] is True


def test_persistent_api_lists_investigations(tmp_path):
    client = make_client(tmp_path)
    client.post(
        "/api/v1/persistent-investigations",
        json={"request": {"description": "Refund"}}
    )

    response = client.get("/api/v1/persistent-investigations")
    assert response.status_code == 200
    assert len(response.get_json()["investigations"]) == 1


def test_persistent_api_retrieves_investigation(tmp_path):
    client = make_client(tmp_path)
    created = client.post(
        "/api/v1/persistent-investigations",
        json={"request": {"description": "Refund"}}
    ).get_json()

    run_id = created["run"]["run_id"]
    response = client.get(
        f"/api/v1/persistent-investigations/{run_id}"
    )
    assert response.status_code == 200
    assert response.get_json()["run_id"] == run_id


def test_persistent_api_verifies_chain(tmp_path):
    client = make_client(tmp_path)
    created = client.post(
        "/api/v1/persistent-investigations",
        json={"request": {"description": "Refund"}}
    ).get_json()

    run_id = created["run"]["run_id"]
    response = client.get(
        f"/api/v1/persistent-investigations/{run_id}/verify"
    )
    assert response.get_json()["valid"] is True


def test_persistent_api_records_retry(tmp_path):
    client = make_client(tmp_path)
    created = client.post(
        "/api/v1/persistent-investigations",
        json={"request": {"description": "Refund"}}
    ).get_json()

    run_id = created["run"]["run_id"]
    response = client.post(
        f"/api/v1/persistent-investigations/{run_id}/retry",
        json={"reason": "Retry after review"}
    )

    assert response.status_code == 200
    assert response.get_json()["retry_count"] == 1
    assert response.get_json()["integrity"]["valid"] is True


def test_persistent_api_rejects_invalid_request(tmp_path):
    response = make_client(tmp_path).post(
        "/api/v1/persistent-investigations",
        json={"request": "not an object"}
    )
    assert response.status_code == 400


def test_persistent_api_unknown_run(tmp_path):
    client = make_client(tmp_path)
    response = client.get(
        "/api/v1/persistent-investigations/not-real"
    )
    assert response.status_code == 404
