from backend.app import create_app


def test_dashboard_loads(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "dashboard.db"),
        "INVESTIGATION_DATABASE": str(tmp_path / "investigations.db"),
        "PROOFLOOP_SECURITY_AUDIT": str(tmp_path / "audit.jsonl"),
    })

    response = app.test_client().get("/dashboard")

    assert response.status_code == 200
    assert b"PROOFLOOP" in response.data
    assert b"Case investigations" in response.data


def test_dashboard_contains_investigation_controls(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "dashboard.db"),
        "INVESTIGATION_DATABASE": str(tmp_path / "investigations.db"),
        "PROOFLOOP_SECURITY_AUDIT": str(tmp_path / "audit.jsonl"),
    })

    response = app.test_client().get("/dashboard")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Approve case" in html
    assert "Run simulated refund" in html
    assert "Verify proof ledger" in html


def test_dashboard_does_not_replace_health_endpoint(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "dashboard.db"),
        "INVESTIGATION_DATABASE": str(tmp_path / "investigations.db"),
        "PROOFLOOP_SECURITY_AUDIT": str(tmp_path / "audit.jsonl"),
    })

    response = app.test_client().get("/health")
    assert response.status_code == 200
    assert response.is_json
