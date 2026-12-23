import json
from flask import Flask

from backend.security_v14 import configure_security


def make_app(tmp_path, **config):
    app = Flask(__name__)
    settings = {
        "TESTING": False,
        "PROOFLOOP_API_KEYS": {"viewer-secret": "viewer"},
        "PROOFLOOP_AUTH_REQUIRED": True,
        "PROOFLOOP_SECURITY_AUDIT": str(tmp_path / "audit.jsonl")
    }
    settings.update(config)
    app.config.update(settings)

    manager = configure_security(app)

    @app.route("/test")
    def endpoint():
        return {"ok": True}

    return app, manager


def test_invalid_roles_are_rejected_from_configuration(tmp_path):
    app, _ = make_app(
        tmp_path,
        PROOFLOOP_API_KEYS={
            "bad-secret": "superuser",
            "viewer-secret": "viewer"
        }
    )

    assert "bad-secret" not in app.extensions[
        "proofloop_security"
    ].api_keys


def test_audit_log_detects_external_modification(tmp_path):
    app, manager = make_app(tmp_path)
    client = app.test_client()

    client.get(
        "/test",
        headers={"X-Proofloop-Key": "viewer-secret"}
    )

    with manager.audit_path.open("a") as handle:
        handle.write('{"external":"tampering"}\n')

    assert manager.verify_audit()["valid"] is False


def test_audit_log_continues_valid_chain(tmp_path):
    app, manager = make_app(tmp_path)
    client = app.test_client()
    headers = {"X-Proofloop-Key": "viewer-secret"}

    assert client.get("/test", headers=headers).status_code == 200
    assert client.get("/test", headers=headers).status_code == 200
    assert manager.verify_audit()["valid"] is True
    assert manager.verify_audit()["events"] == 2


def test_security_can_be_tested_without_testing_bypass(tmp_path):
    app, _ = make_app(
        tmp_path,
        TESTING=True,
        PROOFLOOP_SECURITY_TEST_BYPASS=False
    )

    assert app.test_client().get("/test").status_code == 401


def test_invalid_rate_limit_uses_safe_default(tmp_path):
    app, manager = make_app(
        tmp_path,
        PROOFLOOP_RATE_LIMIT="invalid"
    )

    assert manager.max_requests == 120


def test_nonpositive_rate_limit_uses_safe_default(tmp_path):
    app, manager = make_app(
        tmp_path,
        PROOFLOOP_RATE_LIMIT=0
    )

    assert manager.max_requests == 120


def test_request_id_is_unique(tmp_path):
    app, _ = make_app(tmp_path)
    client = app.test_client()
    headers = {"X-Proofloop-Key": "viewer-secret"}

    first = client.get("/test", headers=headers)
    second = client.get("/test", headers=headers)

    assert first.headers["X-Request-ID"]
    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
