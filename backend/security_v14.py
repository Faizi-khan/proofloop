import os
import json
import time
import hashlib
import hmac
import threading
from collections import defaultdict, deque
from pathlib import Path

from flask import request, jsonify, g


VALID_ROLES = {
    "viewer", "investigator", "operator", "approver", "admin"
}


class SecurityManager:
    def __init__(self, app):
        self.app = app
        self.lock = threading.RLock()
        self.requests = defaultdict(deque)

        configured = app.config.get("PROOFLOOP_API_KEYS")
        if configured is None:
            configured = os.getenv("PROOFLOOP_API_KEYS", "{}")

        if isinstance(configured, str):
            try:
                configured = json.loads(configured)
            except json.JSONDecodeError:
                configured = {}

        self.api_keys = {}
        if isinstance(configured, dict):
            for secret, role in configured.items():
                if (
                    isinstance(secret, str)
                    and secret
                    and isinstance(role, str)
                    and role in VALID_ROLES
                ):
                    self.api_keys[secret] = role

        required = app.config.get("PROOFLOOP_AUTH_REQUIRED")
        if required is None:
            required = os.getenv(
                "PROOFLOOP_AUTH_REQUIRED", "false"
            ).lower() in {"1", "true", "yes"}

        self.auth_required = bool(required) or bool(self.api_keys)

        try:
            self.max_requests = int(
                app.config.get("PROOFLOOP_RATE_LIMIT", 120)
            )
        except (TypeError, ValueError):
            self.max_requests = 120

        if self.max_requests < 1:
            self.max_requests = 120

        self.window = 60

        self.audit_path = Path(
            app.config.get(
                "PROOFLOOP_SECURITY_AUDIT",
                "data/security_audit.jsonl"
            )
        )
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)

        self._last_hash = "0" * 64
        self._audit_stat = None
        self._audit_valid = True
        self._reload_audit_state()

    def _file_stat(self):
        try:
            stat = self.audit_path.stat()
            return stat.st_size, stat.st_mtime_ns
        except FileNotFoundError:
            return None
        except OSError:
            return False

    def _scan_audit(self):
        previous = "0" * 64
        count = 0

        if not self.audit_path.exists():
            return True, previous, count

        try:
            with self.audit_path.open(encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue

                    record = json.loads(line)
                    if not isinstance(record, dict):
                        return False, previous, count

                    supplied_hash = record.pop("hash", None)

                    if not isinstance(supplied_hash, str):
                        return False, previous, count

                    if record.get("previous_hash") != previous:
                        return False, previous, count

                    canonical = json.dumps(
                        record,
                        sort_keys=True,
                        separators=(",", ":")
                    )

                    expected = hashlib.sha256(
                        (previous + canonical).encode()
                    ).hexdigest()

                    if not hmac.compare_digest(
                        supplied_hash, expected
                    ):
                        return False, previous, count

                    previous = supplied_hash
                    count += 1

        except (ValueError, KeyError, OSError, TypeError):
            return False, previous, count

        return True, previous, count

    def _reload_audit_state(self):
        valid, last_hash, _ = self._scan_audit()
        self._audit_valid = valid
        if valid:
            self._last_hash = last_hash
        self._audit_stat = self._file_stat()
        return valid

    def _audit(self, event):
        with self.lock:
            current_stat = self._file_stat()

            if current_stat is False:
                self._audit_valid = False
                return False

            if current_stat != self._audit_stat:
                if not self._reload_audit_state():
                    return False

            if not self._audit_valid:
                return False

            record = {
                "timestamp": time.time(),
                "event": event,
                "previous_hash": self._last_hash
            }

            canonical = json.dumps(
                record,
                sort_keys=True,
                separators=(",", ":")
            )

            record["hash"] = hashlib.sha256(
                (self._last_hash + canonical).encode()
            ).hexdigest()

            try:
                with self.audit_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record) + "\n")
                    handle.flush()

                self._last_hash = record["hash"]
                self._audit_stat = self._file_stat()
                return True

            except OSError:
                self._audit_valid = False
                return False

    def verify_audit(self):
        with self.lock:
            valid, last_hash, count = self._scan_audit()
            self._audit_valid = valid

            if valid:
                self._last_hash = last_hash
                self._audit_stat = self._file_stat()

            return {"valid": valid, "events": count}

    def _role_for_request(self):
        path = request.path.lower()
        method = request.method.upper()

        if method == "GET":
            return VALID_ROLES

        if method in {"PUT", "PATCH", "DELETE"}:
            return {"admin"}

        if any(word in path for word in (
            "/execute", "/decision", "/retry"
        )):
            return {"approver", "admin"}

        if "/ai-reasoning" in path:
            return {"investigator", "operator", "admin"}

        return {"operator", "admin"}

    def _authenticate(self):
        if not self.auth_required:
            return "development"

        if not self.api_keys:
            return None

        supplied = request.headers.get("X-Proofloop-Key", "")
        if not supplied:
            return None

        matched_role = None

        for secret, role in self.api_keys.items():
            if hmac.compare_digest(supplied, secret):
                matched_role = role

        return matched_role

    def _rate_limited(self):
        now = time.monotonic()
        identity = request.remote_addr or "unknown"

        with self.lock:
            timestamps = self.requests[identity]

            while timestamps and now - timestamps[0] >= self.window:
                timestamps.popleft()

            if len(timestamps) >= self.max_requests:
                return True

            timestamps.append(now)
            return False

    def before_request(self):
        bypass = self.app.config.get(
            "PROOFLOOP_SECURITY_TEST_BYPASS", True
        )

        if self.app.testing and bypass:
            return None

        if request.content_length is not None:
            if request.content_length > 1024 * 1024:
                self._audit({
                    "type": "request_rejected",
                    "reason": "body_too_large",
                    "path": request.path
                })
                return jsonify({"error": "Request body too large"}), 413

        if self.auth_required and not self.api_keys:
            self._audit({
                "type": "security_configuration_error",
                "path": request.path
            })
            return jsonify({
                "error": (
                    "Authentication is required but no API keys "
                    "are configured"
                )
            }), 503

        if self._rate_limited():
            self._audit({
                "type": "rate_limit",
                "path": request.path
            })
            return jsonify({"error": "Rate limit exceeded"}), 429

        role = self._authenticate()

        if self.auth_required and role is None:
            self._audit({
                "type": "authentication_failed",
                "path": request.path
            })
            return jsonify({"error": "Authentication required"}), 401

        if self.auth_required:
            allowed = self._role_for_request()
            if role not in allowed:
                self._audit({
                    "type": "authorization_denied",
                    "role": role,
                    "path": request.path
                })
                return jsonify({"error": "Insufficient permissions"}), 403

        g.proofloop_role = role

        self._audit({
            "type": "request_authorized",
            "role": role,
            "path": request.path,
            "method": request.method
        })

        return None

    def after_request(self, response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Request-ID"] = os.urandom(12).hex()
        return response


def configure_security(app):
    manager = SecurityManager(app)
    app.config.setdefault("MAX_CONTENT_LENGTH", 1024 * 1024)
    app.before_request(manager.before_request)
    app.after_request(manager.after_request)
    app.extensions["proofloop_security"] = manager
    return manager
