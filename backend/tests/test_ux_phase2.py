"""UX Phase 2 tests: login throttling, sliding sessions and named devices."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.app.db import Database
from backend.app.device_utils import (
    clean_device_name,
    derive_device_id,
    ip_network_prefix,
    summarize_user_agent,
)
from backend.app.main import create_app
from backend.tests.helpers import (
    DEFAULT_PASSWORD,
    MockProvider,
    login,
    make_settings,
)


def _use_session(client: TestClient, settings: Any, token: str) -> None:
    client.cookies.clear()
    client.cookies.set(settings.session_cookie_name, token)


def _token_from(response: Any) -> str:
    set_cookie = response.headers["set-cookie"]
    return set_cookie.split(";", 1)[0].split("=", 1)[1]


def test_device_metadata_helpers_are_safe():
    token_hash = "a" * 64
    device_id = derive_device_id(token_hash)
    assert len(device_id) == 16
    assert token_hash[:8] not in device_id
    assert clean_device_name("  My\nPhone\x00  ") == "My Phone"
    assert clean_device_name("") is None
    assert clean_device_name(None) is None
    assert summarize_user_agent("Mozilla/5.0 (iPhone) Safari/604") == "Safari on iOS"
    assert summarize_user_agent("Mozilla/5.0 (Windows NT 10.0) Firefox/120") == \
        "Firefox on Windows"
    assert summarize_user_agent(None) == "Unknown device"
    assert ip_network_prefix("192.168.1.55") == "192.168.1.0/24"
    assert ip_network_prefix("2001:db8:1:2:3:4:5:6") == "2001:db8:1::/48"
    assert ip_network_prefix("::ffff:10.0.0.7") == "10.0.0.0/24"
    assert ip_network_prefix("not-an-ip") == "unknown"
    assert ip_network_prefix(None) == "unknown"


def test_named_devices_list_rename_and_revoke(client, settings):
    first_login = client.post(
        "/auth/login",
        json={"password": DEFAULT_PASSWORD, "device_name": "Work Laptop"},
        headers={"User-Agent": "Mozilla/5.0 (Macintosh) Chrome/130"},
    )
    assert first_login.status_code == 200
    assert "device_id" in first_login.json()
    first_token = _token_from(first_login)

    second_login = client.post(
        "/auth/login",
        json={"password": DEFAULT_PASSWORD, "device_name": "Phone"},
        headers={"User-Agent": "Mozilla/5.0 (iPhone) Safari/604"},
    )
    assert second_login.status_code == 200
    second_device_id = second_login.json()["device_id"]
    second_token = _token_from(second_login)

    _use_session(client, settings, first_token)
    listed = client.get("/auth/devices")
    assert listed.status_code == 200
    body = listed.json()
    assert len(body["devices"]) == 2
    current = [item for item in body["devices"] if item["current"]]
    assert len(current) == 1
    assert current[0]["name"] == "Work Laptop"
    assert body["current_device_id"] == current[0]["id"]
    serialized = listed.text
    assert "token_hash" not in serialized
    assert first_token not in serialized
    assert second_token not in serialized
    assert "Work Laptop" in serialized
    for device in body["devices"]:
        assert set(device) == {
            "id",
            "name",
            "user_agent_summary",
            "ip_prefix",
            "created_at",
            "last_seen_at",
            "expires_at",
            "current",
        }

    renamed = client.patch(
        f"/auth/devices/{second_device_id}",
        json={"device_name": "Travel Phone"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["device"]["name"] == "Travel Phone"
    assert renamed.json()["device"]["current"] is False

    missing = client.patch(
        "/auth/devices/does-not-exist", json={"device_name": "Nope"}
    )
    assert missing.status_code == 404

    revoked_other = client.delete(f"/auth/devices/{second_device_id}")
    assert revoked_other.status_code == 200
    assert revoked_other.json() == {
        "revoked": True,
        "current": False,
        "device_id": second_device_id,
    }
    _use_session(client, settings, second_token)
    assert client.get("/auth/session").status_code == 401
    _use_session(client, settings, first_token)
    assert client.get("/auth/session").status_code == 200

    current_device_id = body["current_device_id"]
    revoked_current = client.delete(f"/auth/devices/{current_device_id}")
    assert revoked_current.status_code == 200
    assert revoked_current.json()["current"] is True
    assert "set-cookie" in revoked_current.headers
    assert client.get("/auth/session").status_code == 401


def test_revoke_others_and_device_auth_requirements(client, settings):
    assert client.get("/auth/devices").status_code == 401
    assert client.patch(
        "/auth/devices/x", json={"device_name": "x"}
    ).status_code == 401
    assert client.delete("/auth/devices/x").status_code == 401
    assert client.post("/auth/devices/revoke-others").status_code == 401

    tokens = []
    for name in ("First", "Second", "Third"):
        response = client.post(
            "/auth/login",
            json={"password": DEFAULT_PASSWORD, "device_name": name},
        )
        assert response.status_code == 200
        tokens.append(_token_from(response))

    _use_session(client, settings, tokens[0])
    response = client.post("/auth/devices/revoke-others")
    assert response.status_code == 200
    assert response.json()["revoked_count"] == 2
    _use_session(client, settings, tokens[1])
    assert client.get("/auth/session").status_code == 401
    _use_session(client, settings, tokens[2])
    assert client.get("/auth/session").status_code == 401
    _use_session(client, settings, tokens[0])
    assert client.get("/auth/session").status_code == 200

    cross_origin = client.post(
        "/auth/devices/revoke-others",
        headers={"Origin": "https://evil.example"},
    )
    assert cross_origin.status_code == 403
    assert cross_origin.json()["error"]["code"] == "origin_not_allowed"


def test_login_throttle_adds_increasing_capped_delay_without_leaking(
    client, monkeypatch, caplog
):
    sleeps: list[float] = []
    monkeypatch.setattr(
        "backend.app.login_throttle.time.sleep",
        lambda seconds: sleeps.append(seconds),
    )
    wrong = "wrong-secret-password"
    with caplog.at_level(logging.INFO, logger="athena"):
        for index in range(8):
            response = login(client, wrong)
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "invalid_credentials"
            assert response.json()["error"]["message"] == "Invalid credentials."
            if index < 5:
                assert sleeps == [] or index == 5
        # After five recorded failures the next attempts wait with growing delay.
        assert sleeps == [0.15, 0.3, 0.6]
        for _ in range(6):
            response = login(client, wrong)
            assert response.status_code == 401
            error = response.json()["error"]
            assert error["code"] == "invalid_credentials"
            assert error["message"] == "Invalid credentials."
            assert "request_id" in error
        assert sleeps[-1] == 2.0
        assert all(0 < value <= 2.0 for value in sleeps)
        assert wrong not in caplog.text
        assert DEFAULT_PASSWORD not in caplog.text

        # A successful login clears the failure history.
        assert login(client, DEFAULT_PASSWORD).status_code == 200
        before = len(sleeps)
        assert login(client, wrong).status_code == 401
        assert len(sleeps) == before


def test_sliding_session_expiry_is_renewed_and_cookie_refreshed(client, settings):
    cookie_name = settings.session_cookie_name
    assert login(client).status_code == 200
    token = client.cookies.get(cookie_name)
    assert token
    database = Database(settings.database_path)
    near = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    old_seen = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    with database.connect() as conn:
        with conn:
            conn.execute(
                "UPDATE sessions SET expires_at = ?, last_seen_at = ?",
                (near, old_seen),
            )
    response = client.get("/auth/session")
    assert response.status_code == 200
    body = response.json()
    new_expiry = datetime.fromisoformat(body["expires_at"])
    assert new_expiry > datetime.now(timezone.utc) + timedelta(days=29)
    assert "set-cookie" in response.headers
    assert cookie_name in response.headers["set-cookie"]
    with database.connect() as conn:
        row = conn.execute(
            "SELECT expires_at, last_seen_at FROM sessions"
        ).fetchone()
    assert datetime.fromisoformat(row["expires_at"]) > datetime.now(
        timezone.utc
    ) + timedelta(days=29)
    assert datetime.fromisoformat(row["last_seen_at"]) > datetime.now(
        timezone.utc
    ) - timedelta(minutes=1)


def test_session_ttl_days_overrides_legacy_hours(tmp_path):
    settings = make_settings(tmp_path, session_ttl_days=7, session_ttl_hours=2)
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        response = login(client)
        assert response.status_code == 200
        expiry = datetime.fromisoformat(response.json()["expires_at"])
        delta = expiry - datetime.now(timezone.utc)
        assert timedelta(days=6, hours=23) < delta <= timedelta(days=7)
        set_cookie = response.headers["set-cookie"].lower()
        assert f"max-age={7 * 24 * 3600}" in set_cookie


def test_legacy_session_ttl_hours_still_supported(tmp_path):
    settings = make_settings(tmp_path, session_ttl_hours=3)
    assert settings.session_ttl_days is None
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        response = login(client)
        expiry = datetime.fromisoformat(response.json()["expires_at"])
        delta = expiry - datetime.now(timezone.utc)
        assert timedelta(hours=2, minutes=59) < delta <= timedelta(hours=3)
        assert "max-age=10800" in response.headers["set-cookie"].lower()


def test_production_disables_api_docs(tmp_path):
    settings = make_settings(tmp_path, environment="production")
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404
    dev_settings = make_settings(tmp_path / "dev", environment="test")
    dev_app = create_app(settings=dev_settings, provider=MockProvider())
    with TestClient(dev_app) as client:
        assert client.get("/openapi.json").status_code == 200


def test_legacy_session_without_device_columns_is_backfilled(client, settings):
    assert login(client).status_code == 200
    database = Database(settings.database_path)
    with database.connect() as conn:
        with conn:
            conn.execute(
                "UPDATE sessions SET device_id = NULL, device_name = NULL"
            )
    response = client.get("/auth/session")
    assert response.status_code == 200
    assert response.json()["device_id"]
    listed = client.get("/auth/devices").json()["devices"]
    assert listed[0]["current"] is True
    assert listed[0]["name"] not in ("", None)
    assert "testclient" not in listed[0]["name"].lower()
