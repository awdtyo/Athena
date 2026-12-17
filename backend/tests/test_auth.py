"""Password hashing and session authentication tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.db import Database
from backend.app.main import create_app
from backend.app.passwords import hash_password, validate_password_hash, verify_password
from backend.tests.helpers import DEFAULT_PASSWORD, MockProvider, login, make_settings


def test_password_hash_roundtrip():
    encoded = hash_password("synthetic-password")
    assert encoded.startswith("scrypt$")
    assert validate_password_hash(encoded) is True
    assert verify_password("synthetic-password", encoded) is True
    assert verify_password("wrong-password", encoded) is False
    assert verify_password("", encoded) is False
    assert validate_password_hash("not-a-hash") is False


def test_protected_endpoints_require_authentication(client):
    for method, path in [
        ("GET", "/conversations"),
        ("POST", "/conversations"),
        ("GET", "/auth/session"),
    ]:
        response = client.request(method, path, json={} if method == "POST" else None)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthenticated"


def test_login_session_cookie_and_logout(client):
    wrong = login(client, "wrong-password")
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_credentials"

    response = login(client)
    assert response.status_code == 200
    assert response.json()["authenticated"] is True
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=strict" in set_cookie
    assert "path=/" in set_cookie

    session_response = client.get("/auth/session")
    assert session_response.status_code == 200
    assert session_response.json()["authenticated"] is True

    logout_response = client.post("/auth/logout")
    assert logout_response.status_code == 200
    assert client.get("/auth/session").status_code == 401


def test_expired_session_is_rejected(client, settings):
    assert login(client).status_code == 200
    database = Database(settings.database_path)
    with database.connect() as conn:
        with conn:
            conn.execute(
                "UPDATE sessions SET expires_at = '2000-01-01T00:00:00+00:00'"
            )
    response = client.get("/conversations")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_secure_cookie_flag_when_configured(tmp_path):
    settings = make_settings(tmp_path, session_cookie_secure=True)
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        response = login(client)
        assert response.status_code == 200
        assert "secure" in response.headers["set-cookie"].lower()


def test_login_unavailable_when_auth_not_configured(tmp_path):
    settings = make_settings(tmp_path, auth_password_hash=None)
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        response = login(client, DEFAULT_PASSWORD)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "auth_not_configured"
