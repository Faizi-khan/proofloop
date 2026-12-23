import pytest
from flask import Flask

from backend.security_v14 import configure_security


@pytest.fixture
def secure_app(tmp_path):
    app = Flask(__name__)
    app.config.update(
        TESTING=False,
        PROOFLOOP_API_KEYS={
            "viewer-secret": "viewer",
            "operator-secret": "operator",
            "approver-secret": "approver",
            "admin-secret": "admin",
            "investigator-secret": "investigator"
        },
        PROOFLOOP_AUTH_REQUIRED=True,
        PROOFLOOP_SECURITY_AUDIT=str(tmp_path / "security.jsonl"),
        PROOFLOOP_RATE_LIMIT=100
    )

    manager = configure_security(app)

    @app.route("/api/v1/cases")
    def cases():
        return {"ok": True}

    @app.route("/api/v1/cases/123/execute", methods=["POST"])
    def execute():
        return {"executed": True}

    @app.route("/api/v1/ai-reasoning", methods=["POST"])
    def reasoning():
        return {"reasoned": True}

    return app, manager


def test_missing_key_rejected(secure_app):
    app, _ = secure_app
    assert app.test_client().get("/api/v1/cases").status_code == 401


def test_viewer_can_read(secure_app):
    app, _ = secure_app
    r = app.test_client().get(
        "/api/v1/cases",
        headers={"X-Proofloop-Key": "viewer-secret"}
    )
    assert r.status_code == 200


def test_viewer_cannot_execute(secure_app):
    app, _ = secure_app
    r = app.test_client().post(
        "/api/v1/cases/123/execute",
        headers={"X-Proofloop-Key": "viewer-secret"}
    )
    assert r.status_code == 403


def test_approver_can_execute(secure_app):
    app, _ = secure_app
    r = app.test_client().post(
        "/api/v1/cases/123/execute",
        headers={"X-Proofloop-Key": "approver-secret"}
    )
    assert r.status_code == 200


def test_operator_cannot_execute(secure_app):
    app, _ = secure_app
    r = app.test_client().post(
        "/api/v1/cases/123/execute",
        headers={"X-Proofloop-Key": "operator-secret"}
    )
    assert r.status_code == 403


def test_investigator_can_use_ai_reasoning(secure_app):
    app, _ = secure_app
    r = app.test_client().post(
        "/api/v1/ai-reasoning",
        headers={"X-Proofloop-Key": "investigator-secret"},
        json={}
    )
    assert r.status_code == 200


def test_viewer_cannot_use_ai_reasoning(secure_app):
    app, _ = secure_app
    r = app.test_client().post(
        "/api/v1/ai-reasoning",
        headers={"X-Proofloop-Key": "viewer-secret"},
        json={}
    )
    assert r.status_code == 403


def test_admin_can_execute(secure_app):
    app, _ = secure_app
    r = app.test_client().post(
        "/api/v1/cases/123/execute",
        headers={"X-Proofloop-Key": "admin-secret"}
    )
    assert r.status_code == 200


def test_security_headers_added(secure_app):
    app, _ = secure_app
    r = app.test_client().get(
        "/api/v1/cases",
        headers={"X-Proofloop-Key": "viewer-secret"}
    )
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_audit_chain_valid(secure_app):
    app, manager = secure_app
    app.test_client().get(
        "/api/v1/cases",
        headers={"X-Proofloop-Key": "viewer-secret"}
    )
    assert manager.verify_audit()["valid"] is True


def test_audit_tampering_detected(secure_app):
    app, manager = secure_app
    app.test_client().get(
        "/api/v1/cases",
        headers={"X-Proofloop-Key": "viewer-secret"}
    )
    manager.audit_path.write_text('{"tampered":true}\n')
    assert manager.verify_audit()["valid"] is False


def test_rate_limit(secure_app):
    app, manager = secure_app
    manager.max_requests = 1
    client = app.test_client()
    headers = {"X-Proofloop-Key": "viewer-secret"}

    assert client.get("/api/v1/cases", headers=headers).status_code == 200
    assert client.get("/api/v1/cases", headers=headers).status_code == 429


def test_missing_server_keys_fails_closed(tmp_path):
    app = Flask(__name__)
    app.config.update(
        TESTING=False,
        PROOFLOOP_API_KEYS={},
        PROOFLOOP_AUTH_REQUIRED=True,
        PROOFLOOP_SECURITY_AUDIT=str(tmp_path / "audit.jsonl")
    )
    configure_security(app)

    @app.route("/api/v1/test")
    def test_route():
        return {"ok": True}

    assert app.test_client().get("/api/v1/test").status_code == 503


def test_request_body_limit(secure_app):
    app, _ = secure_app

    @app.route("/api/v1/upload", methods=["POST"])
    def upload():
        return {"ok": True}

    r = app.test_client().post(
        "/api/v1/upload",
        headers={"X-Proofloop-Key": "operator-secret"},
        data="x" * (1024 * 1024 + 100),
        content_type="text/plain"
    )
    assert r.status_code == 413
