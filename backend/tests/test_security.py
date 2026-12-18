"""Health, logging, redaction, Host/Origin and non-disclosure tests."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.app.logging_config import SecretRedactor
from backend.app.main import create_app
from backend.tests.helpers import (
    DEFAULT_API_KEY,
    DEFAULT_PASSWORD,
    MockProvider,
    login,
    make_settings,
)


def test_health_and_readiness_public_and_safe(client, settings):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert "X-Request-ID" in health.headers

    ready = client.get("/ready")
    assert ready.status_code == 200
    body = ready.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["ok"] is True
    assert body["checks"]["auth"]["configured"] is True
    assert body["checks"]["llm_provider"]["configured"] is True
    serialized = json.dumps(body)
    assert DEFAULT_API_KEY not in serialized
    assert settings.auth_password_hash.get_secret_value() not in serialized
    assert str(settings.data_dir) not in serialized


def test_redactor_masks_configured_and_pattern_secrets():
    redactor = SecretRedactor(["plain-secret-value"])
    text = redactor.redact(
        "plain-secret-value Bearer tok_123456 gsk_abcdefgh12345678 "
        "sk-abcdefgh12345678 AIzaSynthetic1234567890abcdef "
        "scrypt$16384$8$1$c2FsdHNhbHQ=$aGFzaGhhc2g="
    )
    assert "plain-secret-value" not in text
    assert "tok_123456" not in text
    assert "gsk_abcdefgh12345678" not in text
    assert "sk-abcdefgh12345678" not in text
    assert "AIzaSynthetic1234567890abcdef" not in text
    assert "cGFs" not in text
    assert "[REDACTED]" in text


def test_structured_logs_have_request_id_and_no_secrets(authed_client, settings):
    response = authed_client.get("/health", headers={"X-Request-ID": "req-12345678"})
    assert response.headers["x-request-id"] == "req-12345678"
    assert login(authed_client, "wrong-password").status_code == 401

    log_text = (settings.log_dir / "athena.log").read_text(encoding="utf-8")
    assert DEFAULT_API_KEY not in log_text
    assert DEFAULT_PASSWORD not in log_text
    assert "wrong-password" not in log_text
    records = [json.loads(line) for line in log_text.splitlines() if line.strip()]
    assert any(record.get("request_id") == "req-12345678" for record in records)
    assert all("timestamp" in record and "message" in record for record in records)


def test_provider_failure_response_and_logs_do_not_leak_secrets(tmp_path):
    settings = make_settings(tmp_path)
    provider = MockProvider(error=RuntimeError(f"leaked {DEFAULT_API_KEY}"))
    app = create_app(settings=settings, provider=provider)
    with TestClient(app, raise_server_exceptions=False) as client:
        assert login(client).status_code == 200
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic question", "stream": False},
        )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        assert DEFAULT_API_KEY not in response.text
        log_text = (settings.log_dir / "athena.log").read_text(encoding="utf-8")
        assert DEFAULT_API_KEY not in log_text


def test_host_validation_rejects_unknown_host(client):
    response = client.get("/health", headers={"host": "evil.example"})
    assert response.status_code == 400


def test_tailscale_host_origin_and_secure_cookie_configuration(tmp_path):
    settings = make_settings(
        tmp_path,
        allowed_hosts="athena-laptop.tailnet-example.ts.net",
        allowed_origins="https://athena-laptop.tailnet-example.ts.net:8443",
        session_cookie_secure=True,
    )
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app, base_url="https://athena-laptop.tailnet-example.ts.net") as client:
        login_response = login(
            client,
            headers={"Origin": "https://athena-laptop.tailnet-example.ts.net:8443"},
        )
        assert login_response.status_code == 200
        assert "secure" in login_response.headers["set-cookie"].lower()
        response = client.get(
            "/conversations",
            headers={"Origin": "https://athena-laptop.tailnet-example.ts.net:8443"},
        )
        assert response.status_code == 200


def test_origin_validation_rejects_cross_origin_mutation(authed_client):
    blocked = authed_client.post(
        "/conversations",
        json={"title": "Synthetic"},
        headers={"Origin": "https://evil.example"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "origin_not_allowed"
    blocked_put = authed_client.put(
        "/conversations/synthetic/override",
        json={"model_key": None},
        headers={"Origin": "https://evil.example"},
    )
    assert blocked_put.status_code == 403
    assert blocked_put.json()["error"]["code"] == "origin_not_allowed"
    allowed = authed_client.post(
        "/conversations",
        json={"title": "Synthetic"},
        headers={"Origin": "http://testserver"},
    )
    assert allowed.status_code == 201


def test_protected_intelligence_and_override_endpoints():
    cases = [
        ("GET", "/intelligence", None),
        ("PUT", "/intelligence/mode", {"mode": "auto"}),
        (
            "PUT",
            "/intelligence/tasks/everyday_conversation",
            {"model_keys": []},
        ),
        ("POST", "/intelligence/models/mock/test", None),
        ("PUT", "/conversations/synthetic/override", {"model_key": None}),
    ]
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    from backend.tests.helpers import make_settings
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        app = create_app(settings=make_settings(Path(directory)))
        with TestClient(app) as client:
            for method, path, body in cases:
                response = client.request(method, path, json=body)
                assert response.status_code == 401
                assert response.json()["error"]["code"] == "unauthenticated"


def test_validation_error_does_not_echo_input(client):
    response = client.post(
        "/auth/login",
        json={"password": 123, "extra": "hidden-input-value"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "hidden-input-value" not in response.text
    assert "123" not in response.text


def test_unknown_route_returns_generic_404(client):
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert "Traceback" not in response.text
