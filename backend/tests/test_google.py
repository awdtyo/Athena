"""Phase 7 Google integration tests using mocked Google HTTP responses only.

No test in this file contacts Google. All HTTP traffic is routed through an
in-memory httpx.MockTransport, and all tokens/databases live under tmp_path.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.google.errors import (
    GoogleAPIError,
    GoogleClassroomUnavailableError,
    GoogleConfirmationRequiredError,
    GoogleFeatureDisabledError,
    GoogleNotConfiguredError,
    GoogleScopeMissingError,
    GoogleServiceDisabledError,
    GoogleValidationError,
)
from backend.app.google.scopes import (
    DOCUMENTS,
    DRIVE_FILE,
    DRIVE_METADATA_READONLY,
    DRIVE_READONLY,
    GMAIL_COMPOSE,
    GMAIL_READONLY,
    GMAIL_SEND,
    TASKS,
    TASKS_READONLY,
    WRITE_FEATURE_SCOPES,
    required_scopes,
)
from backend.app.google.tokens import GoogleTokenStore
from backend.app.logging_config import SecretRedactor
from backend.app.main import create_app
from backend.tests.helpers import MockProvider, login, make_settings
from backend.tests.phase6_helpers import FakeSearchProvider, FakeWebFetcher

CLIENT_ID = "synthetic-client-id.apps.googleusercontent.com"
CLIENT_SECRET = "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et"
ACCESS_TOKEN = "ya29.synthetic-access-token-1234567890"
REFRESH_TOKEN = "1//synthetic-refresh-token-1234567890"
ACCOUNT_EMAIL = "synthetic.student@example.test"
ACCOUNT_SUB = "synthetic-google-sub-123"


def google_settings(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "google_enabled": True,
        "google_client_id": CLIENT_ID,
        "google_client_secret": CLIENT_SECRET,
        "google_public_base_url": "https://athena.example.test",
        "google_redirect_path": "/google/oauth/callback",
        "google_token_file": tmp_path / "google" / "tokens.json",
        "google_read_services": "calendar",
        "google_write_features": "",
        "google_consent_required": True,
        "google_ui_url": "https://athena.example.test",
        "google_max_results": 25,
        "google_max_content_chars": 12000,
    }
    defaults.update(overrides)
    return defaults


@contextmanager
def google_client(
    tmp_path: Path,
    *,
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
    overrides: dict[str, Any] | None = None,
    authenticate: bool = True,
) -> Iterator[tuple[TestClient, Settings, list[httpx.Request]]]:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if handler is None:
            return httpx.Response(
                500,
                json={"error": {"code": 500, "message": "Unexpected synthetic request."}},
            )
        return handler(request)

    settings = make_settings(
        tmp_path, **google_settings(tmp_path, **(overrides or {}))
    )
    app = create_app(
        settings=settings,
        provider=MockProvider(),
        search_provider=FakeSearchProvider(),
        web_fetcher=FakeWebFetcher(),
        google_transport=httpx.MockTransport(respond),
    )
    with TestClient(app) as client:
        if authenticate:
            assert login(client).status_code == 200
        yield client, settings, requests


def save_tokens(
    settings: Settings,
    *,
    scopes: list[str] | None = None,
    access: str = ACCESS_TOKEN,
    refresh: str | None = REFRESH_TOKEN,
    expiry: str | None = None,
    email: str = ACCOUNT_EMAIL,
    sub: str = ACCOUNT_SUB,
) -> None:
    if scopes is None:
        scopes = required_scopes(read_services=["calendar"], write_features=[])
    if expiry is None:
        expiry = (
            datetime.now(timezone.utc) + timedelta(hours=1)
        ).isoformat()
    GoogleTokenStore(settings.google_token_file).save(
        {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "expiry": expiry,
            "scopes": scopes,
            "account_email": email,
            "account_sub": sub,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    )


def token_payload(
    scopes: list[str],
    *,
    access: str = ACCESS_TOKEN,
    refresh: str | None = REFRESH_TOKEN,
    email: str = ACCOUNT_EMAIL,
    sub: str = ACCOUNT_SUB,
    expires_in: int = 3600,
    include_id_token: bool = True,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "scope": " ".join(scopes),
    }
    if refresh is not None:
        payload["refresh_token"] = refresh
    if include_id_token:
        claims = base64.urlsafe_b64encode(
            json.dumps({"email": email, "sub": sub}).encode("utf-8")
        ).rstrip(b"=").decode("ascii")
        payload["id_token"] = f"synthetic-header.{claims}.synthetic-signature"
    return payload


def start_oauth(
    client: TestClient,
) -> tuple[dict[str, Any], dict[str, str]]:
    response = client.post("/google/oauth/start")
    assert response.status_code == 200
    body = response.json()
    parsed = urlparse(body["authorization_url"])
    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    params = {key: values[0] for key, values in parse_qs(parsed.query).items()}
    return body, params


def state_row(settings: Settings, state: str) -> dict[str, Any] | None:
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    conn = sqlite3.connect(settings.database_path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT * FROM google_oauth_states WHERE state_hash = ?",
            (state_hash,),
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row is not None else None


def form_body(request: httpx.Request) -> dict[str, str]:
    parsed = parse_qs(request.content.decode("utf-8"))
    return {key: values[0] for key, values in parsed.items()}


def json_body(request: httpx.Request) -> dict[str, Any]:
    return json.loads(request.content.decode("utf-8"))


def db_bytes(settings: Settings) -> bytes:
    return settings.database_path.read_bytes()


def test_google_routes_require_auth_and_default_is_disabled(tmp_path):
    with google_client(tmp_path, overrides={"google_enabled": False}) as (
        client,
        settings,
        requests,
    ):
        client.cookies.clear()
        for method, path, body in [
            ("GET", "/google/status", None),
            ("POST", "/google/oauth/start", None),
            ("POST", "/google/disconnect", None),
            ("PUT", "/google/consent", {"service": "calendar", "granted": True}),
            ("GET", "/google/audit", None),
            ("POST", "/google/check", {"service": "calendar"}),
        ]:
            response = client.request(method, path, json=body)
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "unauthenticated"

        assert login(client).status_code == 200
        status = client.get("/google/status").json()
        assert status["enabled"] is False
        assert status["configured"] is False
        assert status["connected"] is False
        assert status["account"] is None
        assert "disabled" in status["notice"]
        assert status["granted_scopes"] == []
        assert status["write_features"]
        assert all(item["enabled"] is False for item in status["write_features"])

        start = client.post("/google/oauth/start")
        assert start.status_code == 409
        assert start.json()["error"]["code"] == "google_not_configured"
        assert requests == []

        catalog = client.get("/tools").json()
        tool_names = {item["name"] for item in catalog["tools"]}
        assert not any(name.startswith("google_") for name in tool_names)
        assert not any(
            item["name"].startswith("google_")
            for item in catalog["model_tools"]
        )

        unavailable = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_calendar_list_calendars",
                "arguments": {},
            },
        )
        assert unavailable.status_code == 404
        assert unavailable.json()["error"]["code"] == "tool_not_found"


def test_google_config_validation_rejects_unsafe_values(tmp_path):
    with pytest.raises(ValidationError):
        make_settings(
            tmp_path,
            google_enabled=True,
            google_public_base_url="http://athena.example.test",
        )
    with pytest.raises(ValidationError):
        make_settings(
            tmp_path,
            google_enabled=True,
            google_public_base_url="https://user:pass@athena.example.test",
        )
    with pytest.raises(ValidationError):
        make_settings(
            tmp_path,
            google_enabled=True,
            google_public_base_url="https://athena.example.test/path",
        )
    with pytest.raises(ValidationError):
        make_settings(tmp_path, google_read_services="calendar,unknown")
    with pytest.raises(ValidationError):
        make_settings(tmp_path, google_write_features="gmail_send,unknown")
    with pytest.raises(ValidationError):
        make_settings(tmp_path, google_redirect_path="relative/path")
    settings = make_settings(
        tmp_path,
        google_enabled=True,
        google_public_base_url="https://athena.example.test/",
        google_redirect_path="/custom/callback",
        google_client_secret=CLIENT_SECRET,
    )
    assert settings.google_redirect_uri == (
        "https://athena.example.test/custom/callback"
    )
    assert settings.google_configured is False
    assert CLIENT_SECRET in settings.secret_values


def test_oauth_start_builds_pkce_state_and_minimal_scopes(tmp_path):
    with google_client(
        tmp_path,
        overrides={
            "google_read_services": "calendar",
            "google_write_features": "",
        },
    ) as (client, settings, requests):
        body, params = start_oauth(client)
        scopes = body["scopes"]
        assert scopes == required_scopes(
            read_services=["calendar"], write_features=[]
        )
        assert "openid" in scopes
        assert "https://www.googleapis.com/auth/userinfo.email" in scopes
        assert "https://www.googleapis.com/auth/calendar.calendarlist.readonly" in scopes
        assert "https://www.googleapis.com/auth/calendar.events.readonly" in scopes
        assert GMAIL_READONLY not in scopes
        assert GMAIL_SEND not in scopes
        assert DRIVE_READONLY not in scopes
        assert TASKS_READONLY not in scopes
        assert DOCUMENTS not in scopes
        assert params["client_id"] == CLIENT_ID
        assert params["redirect_uri"] == (
            "https://athena.example.test/google/oauth/callback"
        )
        assert params["response_type"] == "code"
        assert params["access_type"] == "offline"
        assert params["prompt"] == "consent"
        assert params["include_granted_scopes"] == "true"
        assert params["code_challenge_method"] == "S256"
        assert len(params["code_challenge"]) >= 43
        assert len(params["state"]) >= 20
        assert "code_verifier" not in params
        assert CLIENT_SECRET not in body["authorization_url"]

        row = state_row(settings, params["state"])
        assert row is not None
        assert row["state_hash"] == hashlib.sha256(
            params["state"].encode("utf-8")
        ).hexdigest()
        assert row["state_hash"] != params["state"]
        assert row["code_verifier"]
        assert row["scopes"].split() == scopes
        assert row["redirect_uri"] == params["redirect_uri"]
        assert row["used_at"] is None
        raw_db = db_bytes(settings)
        assert params["state"].encode("utf-8") not in raw_db
        assert row["code_verifier"].encode("utf-8") in raw_db
        assert requests == []

        audit = client.get("/google/audit").json()["actions"]
        assert any(
            item["action"] == "oauth_started" and item["status"] == "pending"
            for item in audit
        )


def test_oauth_start_requests_extra_scopes_only_for_enabled_features(tmp_path):
    with google_client(
        tmp_path,
        overrides={
            "google_read_services": "gmail,calendar,classroom,drive,tasks",
            "google_write_features": (
                "gmail_draft,gmail_send,calendar_write,drive_create,"
                "drive_organize,docs_write,tasks_write"
            ),
        },
    ) as (client, settings, requests):
        body, _ = start_oauth(client)
        scopes = set(body["scopes"])
        for scope in [
            GMAIL_READONLY,
            GMAIL_COMPOSE,
            GMAIL_SEND,
            "https://www.googleapis.com/auth/calendar.events",
            "https://www.googleapis.com/auth/calendar.events.readonly",
            "https://www.googleapis.com/auth/classroom.courses.readonly",
            DRIVE_METADATA_READONLY,
            DRIVE_READONLY,
            DRIVE_FILE,
            DOCUMENTS,
            TASKS_READONLY,
            TASKS,
        ]:
            assert scope in scopes
        assert requests == []
        row = state_row(
            settings, parse_qs(urlparse(body["authorization_url"]).query)["state"][0]
        )
        assert row is not None
        assert not any("classroom" in scope and "readonly" not in scope for scope in scopes)


def test_oauth_callback_validates_state_and_handles_denial_and_success(tmp_path):
    calendar_scopes = required_scopes(
        read_services=["calendar"], write_features=[]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and str(request.url) == (
            "https://oauth2.googleapis.com/token"
        ):
            return httpx.Response(
                200, json=token_payload(calendar_scopes, access=ACCESS_TOKEN)
            )
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "calendar",
            "google_write_features": "",
        },
    ) as (client, settings, requests):
        _, params = start_oauth(client)
        bad = client.get(
            "/google/oauth/callback",
            params={"state": "x" * 40, "code": "synthetic-code"},
        )
        assert bad.status_code == 400
        assert "not connected" in bad.text.lower()
        assert ACCESS_TOKEN not in bad.text
        assert state_row(settings, params["state"]) is not None

        denied = client.get(
            "/google/oauth/callback",
            params={"state": params["state"], "error": "access_denied"},
        )
        assert denied.status_code == 400
        assert "failed" in denied.text.lower()
        assert state_row(settings, params["state"])["used_at"] is not None
        reuse = client.get(
            "/google/oauth/callback",
            params={"state": params["state"], "code": "synthetic-code"},
        )
        assert reuse.status_code == 400
        assert requests == []

        _, params = start_oauth(client)
        row = state_row(settings, params["state"])
        assert row is not None
        success = client.get(
            "/google/oauth/callback",
            params={"state": params["state"], "code": "synthetic-code"},
        )
        assert success.status_code == 200
        assert "Google account connected" in success.text
        assert ACCOUNT_EMAIL in success.text
        assert "Return to ATHENA" in success.text
        assert "Content-Security-Policy" in success.headers
        assert ACCESS_TOKEN not in success.text
        assert REFRESH_TOKEN not in success.text
        assert CLIENT_SECRET not in success.text
        assert "Code" not in success.text  # HTML escapes only rendered text

        token_requests = [
            request
            for request in requests
            if str(request.url) == "https://oauth2.googleapis.com/token"
        ]
        assert len(token_requests) == 1
        payload = form_body(token_requests[0])
        assert payload["code"] == "synthetic-code"
        assert payload["client_id"] == CLIENT_ID
        assert payload["client_secret"] == CLIENT_SECRET
        assert payload["redirect_uri"] == (
            "https://athena.example.test/google/oauth/callback"
        )
        assert payload["grant_type"] == "authorization_code"
        assert payload["code_verifier"] == row["code_verifier"]

        assert state_row(settings, params["state"])["used_at"] is not None
        replay = client.get(
            "/google/oauth/callback",
            params={"state": params["state"], "code": "another-code"},
        )
        assert replay.status_code == 400
        assert len(requests) == 1

        token_file = settings.google_token_file
        assert token_file.exists()
        assert (token_file.stat().st_mode & 0o777) == 0o600
        assert (token_file.parent.stat().st_mode & 0o777) == 0o700
        stored = json.loads(token_file.read_text(encoding="utf-8"))
        assert stored["access_token"] == ACCESS_TOKEN
        assert stored["refresh_token"] == REFRESH_TOKEN
        assert stored["scopes"] == calendar_scopes
        assert stored["account_email"] == ACCOUNT_EMAIL

        raw_db = db_bytes(settings)
        assert ACCESS_TOKEN.encode() not in raw_db
        assert REFRESH_TOKEN.encode() not in raw_db
        assert CLIENT_SECRET.encode() not in raw_db

        status_response = client.get("/google/status")
        status = status_response.json()
        assert status_response.status_code == 200
        assert status["connected"] is True
        assert status["account"] == {"email": ACCOUNT_EMAIL, "sub": ACCOUNT_SUB}
        assert status["granted_scopes"] == calendar_scopes
        assert status["missing_scopes"] == []
        assert status["configured"] is True
        calendar_payload = next(
            item for item in status["services"] if item["id"] == "calendar"
        )
        assert calendar_payload["state"] == "needs_consent"
        assert calendar_payload["consent_granted"] is False
        assert calendar_payload["read_available"] is False
        for secret in [ACCESS_TOKEN, REFRESH_TOKEN, CLIENT_SECRET]:
            assert secret not in status_response.text

        audit_response = client.get("/google/audit")
        assert audit_response.status_code == 200
        for secret in [ACCESS_TOKEN, REFRESH_TOKEN, CLIENT_SECRET]:
            assert secret not in audit_response.text
        audit_actions = audit_response.json()["actions"]
        assert any(
            item["action"] == "oauth_callback" and item["status"] == "success"
            for item in audit_actions
        )
        assert any(
            item["error_code"] == "access_denied" for item in audit_actions
        )
        assert any(
            item["error_code"] == "invalid_state" for item in audit_actions
        )
        assert all(
            "state" not in json.dumps(item.get("metadata", {}))
            for item in audit_actions
        )

        consent = client.put(
            "/google/consent", json={"service": "calendar", "granted": True}
        )
        assert consent.status_code == 200
        assert consent.json()["consent_granted"] is True
        status = client.get("/google/status").json()
        calendar_payload = next(
            item for item in status["services"] if item["id"] == "calendar"
        )
        assert calendar_payload["read_available"] is True
        assert calendar_payload["state"] == "ready"

        invalid_consent = client.put(
            "/google/consent", json={"service": "unknown", "granted": True}
        )
        assert invalid_consent.status_code == 422
        assert invalid_consent.json()["error"]["code"] == "validation_error"

        log_text = (settings.log_dir / "athena.log").read_text(encoding="utf-8")
        for secret in [ACCESS_TOKEN, REFRESH_TOKEN, CLIENT_SECRET]:
            assert secret not in log_text


def test_oauth_callback_reports_token_endpoint_errors_without_tokens(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://oauth2.googleapis.com/token":
            return httpx.Response(400, json={"error": "invalid_client"})
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(tmp_path, handler=handler) as (client, settings, requests):
        _, params = start_oauth(client)
        response = client.get(
            "/google/oauth/callback",
            params={"state": params["state"], "code": "synthetic-code"},
        )
        assert response.status_code == 409
        assert "Google connection failed" in response.text
        assert not settings.google_token_file.exists()
        assert len(requests) == 1
        audit = client.get("/google/audit").json()["actions"]
        assert any(
            item["error_code"] == "token_invalid_client"
            and item["status"] == "failure"
            for item in audit
        )

    def access_denied_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://oauth2.googleapis.com/token":
            return httpx.Response(400, json={"error": "access_denied"})
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(tmp_path, handler=access_denied_handler) as (
        client,
        settings,
        requests,
    ):
        _, params = start_oauth(client)
        response = client.get(
            "/google/oauth/callback",
            params={"state": params["state"], "code": "synthetic-code"},
        )
        assert response.status_code == 400
        assert "Google connection failed" in response.text
        assert not settings.google_token_file.exists()


def test_token_refresh_401_retry_and_invalid_grant_clears_tokens(tmp_path):
    calendar_scopes = required_scopes(
        read_services=["calendar"], write_features=[]
    )
    refreshed_access = "ya29.refreshed-access-token-1234567890"
    retry_access = "ya29.retry-refreshed-token-1234567890"
    expired = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()

    state = {"phase": "refresh"}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            payload = form_body(request)
            if state["phase"] == "refresh":
                assert payload["grant_type"] == "refresh_token"
                assert payload["refresh_token"] == REFRESH_TOKEN
                assert payload["client_id"] == CLIENT_ID
                assert payload["client_secret"] == CLIENT_SECRET
                return httpx.Response(
                    200,
                    json=token_payload(
                        calendar_scopes,
                        access=refreshed_access,
                        refresh=None,
                        include_id_token=False,
                    ),
                )
            if state["phase"] == "retry":
                assert payload["grant_type"] == "refresh_token"
                return httpx.Response(
                    200,
                    json=token_payload(
                        calendar_scopes,
                        access=retry_access,
                        refresh=None,
                        include_id_token=False,
                    ),
                )
            return httpx.Response(400, json={"error": "invalid_grant"})
        if url.startswith(
            "https://www.googleapis.com/calendar/v3/users/me/calendarList"
        ):
            if state["phase"] == "refresh":
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "id": "primary",
                                "summary": "Synthetic Primary",
                                "primary": True,
                                "accessRole": "owner",
                                "timeZone": "Asia/Kolkata",
                            }
                        ]
                    },
                )
            if state["phase"] == "retry":
                if request.headers.get("Authorization") == f"Bearer {expired}":
                    return httpx.Response(
                        401,
                        json={"error": {"code": 401, "message": "Invalid Credentials"}},
                    )
                assert request.headers.get("Authorization") == f"Bearer {retry_access}"
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "id": "primary",
                                "summary": "Synthetic Primary",
                                "primary": True,
                                "accessRole": "owner",
                            }
                        ]
                    },
                )
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "calendar",
            "google_write_features": "",
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "calendar", "granted": True})

        # Expired access token triggers refresh; existing refresh token is preserved.
        save_tokens(
            settings,
            scopes=calendar_scopes,
            access=expired,
            refresh=REFRESH_TOKEN,
            expiry=expired,
        )
        result = client.post("/google/check", json={"service": "calendar"})
        assert result.status_code == 200
        assert result.json()["ok"] is True
        assert result.json()["status"] == "available"
        stored = service.token_store.load()
        assert stored is not None
        assert stored["access_token"] == refreshed_access
        assert stored["refresh_token"] == REFRESH_TOKEN
        assert "https://oauth2.googleapis.com/token" in [
            str(item.url) for item in requests
        ]
        audit = client.get("/google/audit").json()["actions"]
        assert any(
            item["action"] == "token_refresh" and item["status"] == "success"
            for item in audit
        )

        # A 401 from the API triggers one forced refresh and one retry.
        requests.clear()
        state["phase"] = "retry"
        save_tokens(
            settings,
            scopes=calendar_scopes,
            access=expired,
            refresh=REFRESH_TOKEN,
            expiry=future,
        )
        result = client.post("/google/check", json={"service": "calendar"})
        assert result.status_code == 200
        assert result.json()["ok"] is True
        calendar_calls = [
            item
            for item in requests
            if "/calendar/v3/users/me/calendarList" in str(item.url)
        ]
        assert len(calendar_calls) == 2
        assert calendar_calls[0].headers["Authorization"] == f"Bearer {expired}"
        assert calendar_calls[1].headers["Authorization"] == f"Bearer {retry_access}"
        stored = service.token_store.load()
        assert stored is not None
        assert stored["access_token"] == retry_access

        # invalid_grant clears local tokens and reports a reauthentication error.
        requests.clear()
        state["phase"] = "invalid"
        save_tokens(
            settings,
            scopes=calendar_scopes,
            access="ya29.old-access-token-1234567890",
            refresh=REFRESH_TOKEN,
            expiry=expired,
        )
        result = client.post("/google/check", json={"service": "calendar"})
        assert result.status_code == 200
        body = result.json()
        assert body["ok"] is False
        assert body["status"] == "error"
        assert body["error_code"] == "google_reauth_required"
        assert not settings.google_token_file.exists()
        status = client.get("/google/status").json()
        assert status["connected"] is False


def test_scope_service_consent_and_confirmation_enforcement(tmp_path):
    calendar_only = required_scopes(
        read_services=["calendar"], write_features=[]
    )
    calendar_write_scopes = required_scopes(
        read_services=["calendar"], write_features=["calendar_write"]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(
            "https://www.googleapis.com/calendar/v3/users/me/calendarList"
        ):
            return httpx.Response(200, json={"items": []})
        if "/calendar/v3/calendars/primary/events" in url:
            return httpx.Response(200, json={"items": []})
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "gmail,calendar",
            "google_write_features": "calendar_write,gmail_draft",
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "calendar", "granted": True})
        client.put("/google/consent", json={"service": "gmail", "granted": True})
        save_tokens(settings, scopes=calendar_only)

        status = client.get("/google/status").json()
        services = {item["id"]: item for item in status["services"]}
        assert services["calendar"]["read_available"] is True
        assert services["gmail"]["read_available"] is False
        assert services["gmail"]["missing_read_scopes"] == [GMAIL_READONLY]
        assert services["gmail"]["state"] == "needs_scope"
        assert GMAIL_READONLY in status["missing_scopes"]
        feature_states = {item["id"]: item for item in status["write_features"]}
        assert feature_states["gmail_draft"]["enabled"] is True
        assert GMAIL_COMPOSE in feature_states["gmail_draft"]["missing_scopes"]
        assert feature_states["gmail_draft"]["available"] is False
        assert DRIVE_FILE not in status["required_scopes"]

        gmail_check = client.post("/google/check", json={"service": "gmail"})
        assert gmail_check.status_code == 403
        assert gmail_check.json()["error"]["code"] == "google_scope_missing"

        catalog = client.get("/tools").json()
        names = {item["name"] for item in catalog["tools"]}
        assert "google_calendar_list_calendars" in names
        assert "google_calendar_list_events" in names
        assert "google_gmail_search" not in names
        assert "google_gmail_create_draft" not in names
        assert "google_calendar_create_event" not in names
        assert requests == []

        # Missing scope prevents execution before confirmation checks.
        with pytest.raises(GoogleScopeMissingError):
            service.gmail_search(query="synthetic")
        with pytest.raises(GoogleScopeMissingError):
            service.gmail_create_draft(
                to="synthetic@example.test",
                subject="Synthetic",
                body="Synthetic body",
                confirm=True,
            )

        # Calendar write feature is enabled but its scope was never granted.
        with pytest.raises(GoogleScopeMissingError):
            service.calendar_create_event(
                summary="Synthetic",
                start="2026-07-01T09:00:00+05:30",
                end="2026-07-01T10:00:00+05:30",
                confirm=True,
            )
        assert requests == []

        # Granting all and enabling a write feature still requires confirm=True.
        save_tokens(settings, scopes=calendar_write_scopes)
        with pytest.raises(GoogleConfirmationRequiredError):
            service.calendar_create_event(
                summary="Synthetic",
                start="2026-07-01T09:00:00+05:30",
                end="2026-07-01T10:00:00+05:30",
                confirm=False,
            )
        assert requests == []

    with google_client(
        tmp_path / "service-disabled",
        handler=handler,
        overrides={
            "google_read_services": "calendar",
            "google_write_features": "",
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        all_scopes = required_scopes(
            read_services=["calendar"], write_features=[]
        ) + [GMAIL_READONLY]
        save_tokens(settings, scopes=all_scopes)
        client.put("/google/consent", json={"service": "gmail", "granted": True})
        check = client.post("/google/check", json={"service": "gmail"})
        assert check.status_code == 403
        assert check.json()["error"]["code"] == "google_service_disabled"
        with pytest.raises(GoogleServiceDisabledError):
            service.gmail_search(query="synthetic")
        assert requests == []

    with google_client(
        tmp_path / "consent",
        handler=handler,
        overrides={
            "google_read_services": "calendar",
            "google_write_features": "",
            "google_consent_required": True,
        },
    ) as (client, settings, requests):
        save_tokens(settings, scopes=calendar_only)
        status = client.get("/google/status").json()
        calendar = next(
            item for item in status["services"] if item["id"] == "calendar"
        )
        assert calendar["state"] == "needs_consent"
        assert calendar["read_available"] is False
        check = client.post("/google/check", json={"service": "calendar"})
        assert check.status_code == 409
        assert check.json()["error"]["code"] == "google_consent_required"
        catalog = client.get("/tools").json()
        assert "google_calendar_list_calendars" not in {
            item["name"] for item in catalog["tools"]
        }
        assert requests == []

        granted = client.put(
            "/google/consent", json={"service": "calendar", "granted": True}
        )
        assert granted.status_code == 200
        check = client.post("/google/check", json={"service": "calendar"})
        assert check.status_code == 200
        assert check.json()["ok"] is True
        executed = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_calendar_list_calendars",
                "arguments": {},
            },
        )
        assert executed.status_code == 200
        assert executed.json()["result"]["calendars"] == []

        withdrawn = client.put(
            "/google/consent", json={"service": "calendar", "granted": False}
        )
        assert withdrawn.status_code == 200
        check = client.post("/google/check", json={"service": "calendar"})
        assert check.status_code == 409
        assert check.json()["error"]["code"] == "google_consent_required"


def test_read_adapters_with_mocked_google_responses(tmp_path):
    read_prod = required_scopes(
        read_services=["gmail", "calendar", "classroom", "drive", "tasks"],
        write_features=[],
    )
    attachment_bytes = b"Synthetic attachment text."

    def handler(request: httpx.Request) -> httpx.Response:
        url = request.url
        path = url.path
        params = dict(url.params)
        if path == "/gmail/v1/users/me/messages":
            return httpx.Response(
                200, json={"messages": [{"id": "message-1"}], "resultSizeEstimate": 1}
            )
        if path == "/gmail/v1/users/me/messages/message-1":
            return httpx.Response(
                200,
                json={
                    "id": "message-1",
                    "threadId": "thread-1",
                    "labelIds": ["INBOX"],
                    "snippet": "Synthetic snippet",
                    "payload": {
                        "mimeType": "multipart/alternative",
                        "headers": [
                            {"name": "From", "value": "sender@example.test"},
                            {"name": "To", "value": ACCOUNT_EMAIL},
                            {"name": "Subject", "value": "Synthetic subject"},
                            {"name": "Date", "value": "Wed, 1 Jul 2026 09:00:00 +0530"},
                        ],
                        "parts": [
                            {
                                "mimeType": "text/plain",
                                "body": {
                                    "data": base64.urlsafe_b64encode(
                                        b"Synthetic message body."
                                    )
                                    .rstrip(b"=")
                                    .decode("ascii")
                                },
                            }
                        ],
                    },
                },
            )
        if path == (
            "/gmail/v1/users/me/messages/message-1/attachments/attachment-1"
        ):
            return httpx.Response(
                200,
                json={
                    "data": base64.urlsafe_b64encode(attachment_bytes)
                    .rstrip(b"=")
                    .decode("ascii")
                },
            )
        if path == "/calendar/v3/calendars/primary/events":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "event-1",
                            "summary": "Synthetic study block",
                            "start": {"dateTime": "2026-07-01T09:00:00+05:30"},
                            "end": {"dateTime": "2026-07-01T10:00:00+05:30"},
                        }
                    ]
                },
            )
        if path == "/drive/v3/files" and params.get("q", "").startswith(
            "trashed = false"
        ):
            if "fields" in params and "files(id,name" in params["fields"]:
                return httpx.Response(
                    200,
                    json={
                        "files": [
                            {
                                "id": "drive-file-1",
                                "name": "synthetic.txt",
                                "mimeType": "text/plain",
                                "size": "21",
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "drive-file-1",
                            "name": "synthetic.txt",
                            "mimeType": "text/plain",
                            "size": "21",
                        }
                    ]
                },
            )
        if path == "/drive/v3/files/drive-file-1":
            if params.get("alt") == "media":
                return httpx.Response(200, content=b"Synthetic file content")
            return httpx.Response(
                200,
                json={
                    "id": "drive-file-1",
                    "name": "synthetic.txt",
                    "mimeType": "text/plain",
                    "size": "21",
                    "parents": ["root-folder"],
                },
            )
        if path == "/v1/courses":
            return httpx.Response(
                200,
                json={
                    "courses": [
                        {
                            "id": "course-1",
                            "name": "Synthetic Course",
                            "courseState": "ACTIVE",
                            "alternateLink": "https://classroom.google.com/c/synthetic",
                        }
                    ]
                },
            )
        if path == (
            "/v1/courses/course-1/courseWork/work-1/studentSubmissions"
        ):
            return httpx.Response(
                200,
                json={
                    "studentSubmissions": [
                        {
                            "id": "submission-1",
                            "courseId": "course-1",
                            "courseWorkId": "work-1",
                            "state": "TURNED_IN",
                            "late": False,
                            "assignedGrade": 100,
                            "draftGrade": 90,
                        }
                    ]
                },
            )
        if path == "/tasks/v1/users/@me/lists":
            return httpx.Response(
                200,
                json={"items": [{"id": "list-1", "title": "Synthetic list"}]},
            )
        if path == "/tasks/v1/lists/list-1/tasks":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "task-1",
                            "title": "Synthetic Google task",
                            "status": "needsAction",
                        }
                    ]
                },
            )
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "gmail,calendar,classroom,drive,tasks",
            "google_write_features": "",
        },
    ) as (client, settings, requests):
        for service_name in ["gmail", "calendar", "classroom", "drive", "tasks"]:
            consent = client.put(
                "/google/consent",
                json={"service": service_name, "granted": True},
            )
            assert consent.status_code == 200
        save_tokens(settings, scopes=read_prod)

        catalog = client.get("/tools").json()
        model_tool_names = {item["name"] for item in catalog["model_tools"]}
        expected_read_tools = {
            "google_gmail_search",
            "google_gmail_read_message",
            "google_gmail_read_thread",
            "google_gmail_read_attachment",
            "google_calendar_list_calendars",
            "google_calendar_list_events",
            "google_calendar_get_event",
            "google_calendar_find_conflicts",
            "google_calendar_suggest_study_slots",
            "google_classroom_list_courses",
            "google_classroom_list_announcements",
            "google_classroom_list_coursework",
            "google_classroom_list_coursework_materials",
            "google_classroom_list_my_submissions",
            "google_drive_search_files",
            "google_drive_get_file",
            "google_drive_read_file",
            "google_tasks_list_tasklists",
            "google_tasks_list_tasks",
            "google_tasks_get_task",
        }
        assert expected_read_tools <= model_tool_names
        all_tools = {item["name"]: item for item in catalog["tools"]}
        assert all(
            all_tools[name]["tier"] == "free" and all_tools[name]["exposed_to_model"]
            for name in expected_read_tools
        )
        assert not any(
            name.startswith("google_") and all_tools[name]["tier"] == "approval"
            for name in all_tools
        )

        gmail_search = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_gmail_search",
                "arguments": {"query": "synthetic", "max_results": 5},
            },
        )
        assert gmail_search.status_code == 200
        assert gmail_search.json()["result"]["count"] == 1
        assert gmail_search.json()["result"]["messages"][0]["subject"] == (
            "Synthetic subject"
        )

        message = client.app.state.google.gmail_read_message(message_id="message-1")
        assert message["message"]["body_text"] == "Synthetic message body."
        attachment = client.app.state.google.gmail_read_attachment(
            message_id="message-1",
            attachment_id="attachment-1",
            filename="synthetic.txt",
            mime_type="text/plain",
        )
        assert attachment["text"] == attachment_bytes.decode("utf-8")

        events = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_calendar_list_events",
                "arguments": {
                    "time_min": "2026-07-01T00:00:00+05:30",
                    "time_max": "2026-07-02T00:00:00+05:30",
                    "max_results": 5,
                },
            },
        )
        assert events.status_code == 200
        assert events.json()["result"]["events"][0]["summary"] == (
            "Synthetic study block"
        )

        courses = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_classroom_list_courses",
                "arguments": {"page_size": 5},
            },
        )
        assert courses.status_code == 200
        assert courses.json()["result"]["courses"][0]["name"] == "Synthetic Course"
        submissions = client.app.state.google.classroom_list_my_submissions(
            course_id="course-1", coursework_id="work-1"
        )
        assert submissions["submissions"][0]["state"] == "TURNED_IN"
        serialized_submissions = json.dumps(submissions)
        assert "assignedGrade" not in serialized_submissions
        assert "draftGrade" not in serialized_submissions
        assert "grade" not in serialized_submissions.lower()

        drive_search = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_drive_search_files",
                "arguments": {"query": "synthetic", "max_results": 5},
            },
        )
        assert drive_search.status_code == 200
        assert drive_search.json()["result"]["files"][0]["name"] == "synthetic.txt"
        drive_read = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_drive_read_file",
                "arguments": {"file_id": "drive-file-1"},
            },
        )
        assert drive_read.status_code == 200
        assert drive_read.json()["result"]["text"] == "Synthetic file content"

        tasklists = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_tasks_list_tasklists",
                "arguments": {},
            },
        )
        assert tasklists.status_code == 200
        assert tasklists.json()["result"]["tasklists"][0]["title"] == "Synthetic list"
        tasks = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_tasks_list_tasks",
                "arguments": {"tasklist_id": "list-1"},
            },
        )
        assert tasks.status_code == 200
        assert tasks.json()["result"]["tasks"][0]["title"] == "Synthetic Google task"
        # Google Tasks are separate from ATHENA-native tasks.
        assert client.get("/tasks").json()["total"] == 0


def test_gmail_approval_workflow_confirmation_and_api_confirmation(tmp_path):
    scopes = required_scopes(
        read_services=["gmail"], write_features=["gmail_draft", "gmail_send"]
    )
    sent_messages = {"confirmed": True}

    def handler(request: httpx.Request) -> httpx.Response:
        url = request.url.path
        if url == "/gmail/v1/users/me/messages/send":
            if not sent_messages["confirmed"]:
                return httpx.Response(200, json={})
            return httpx.Response(
                200,
                json={
                    "id": "synthetic-sent-1",
                    "threadId": "synthetic-thread-1",
                    "labelIds": ["SENT"],
                },
            )
        if url == "/gmail/v1/users/me/drafts":
            return httpx.Response(
                200,
                json={
                    "id": "synthetic-draft-1",
                    "message": {"id": "synthetic-message-1", "threadId": "t-1"},
                },
            )
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "gmail",
            "google_write_features": "gmail_draft,gmail_send",
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "gmail", "granted": True})
        save_tokens(settings, scopes=scopes)

        catalog = client.get("/tools").json()
        tools = {item["name"]: item for item in catalog["tools"]}
        model_names = {item["name"] for item in catalog["model_tools"]}
        assert "google_gmail_search" in model_names
        assert tools["google_gmail_create_draft"]["tier"] == "approval"
        assert tools["google_gmail_send_message"]["tier"] == "approval"
        assert tools["google_gmail_send_message"]["exposed_to_model"] is False
        assert "google_gmail_send_message" not in model_names

        with pytest.raises(GoogleConfirmationRequiredError):
            service.gmail_send_message(
                to="friend@example.test",
                subject="Synthetic subject",
                body="Synthetic body",
                confirm=False,
            )
        assert requests == []

        send_args = {
            "to": "friend@example.test",
            "subject": "Synthetic subject",
            "body": "Synthetic body for approval.",
        }
        requested = client.post(
            "/tools/approvals",
            json={"tool_name": "google_gmail_send_message", "arguments": send_args},
        )
        assert requested.status_code == 201
        approval = requested.json()["approval"]
        assert approval["status"] == "pending"
        assert approval["arguments"] == send_args
        assert "friend@example.test" in approval["summary"]
        assert "Synthetic subject" in approval["summary"]
        assert "Synthetic body for approval." in approval["summary"]
        assert requests == []

        approval_id = approval["id"]
        early = client.post(f"/tools/approvals/{approval_id}/execute")
        assert early.status_code == 409
        assert early.json()["error"]["code"] == "tool_approval_required"
        assert requests == []

        assert client.post(f"/tools/approvals/{approval_id}/approve").status_code == 200
        executed = client.post(f"/tools/approvals/{approval_id}/execute")
        assert executed.status_code == 200
        result = executed.json()["result"]
        assert result["message_id"] == "synthetic-sent-1"
        assert result["status"] == "sent"
        assert result["to"] == ["friend@example.test"]
        assert len(requests) == 1
        send_request = requests[0]
        assert send_request.method == "POST"
        assert send_request.url.path == "/gmail/v1/users/me/messages/send"
        raw = json_body(send_request)["raw"]
        decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        assert "To: friend@example.test" in decoded
        assert "Subject: Synthetic subject" in decoded
        assert "Synthetic body for approval." in decoded

        # Google must confirm the send; a missing id is reported as failure.
        sent_messages["confirmed"] = False
        requests.clear()
        second = client.post(
            "/tools/approvals",
            json={"tool_name": "google_gmail_send_message", "arguments": send_args},
        ).json()["approval"]
        client.post(f"/tools/approvals/{second['id']}/approve")
        failed = client.post(f"/tools/approvals/{second['id']}/execute")
        assert failed.status_code == 502
        assert failed.json()["error"]["code"] == "google_api_error"
        approval_after = client.get(f"/tools/approvals/{second['id']}").json()[
            "approval"
        ]
        assert approval_after["status"] == "failed"
        assert approval_after["error_code"] == "google_api_error"

        # Draft creation uses a separate approval and never calls send.
        requests.clear()
        draft_args = {
            "to": "friend@example.test",
            "subject": "Synthetic draft",
            "body": "Synthetic draft body.",
        }
        draft_request = client.post(
            "/tools/approvals",
            json={"tool_name": "google_gmail_create_draft", "arguments": draft_args},
        )
        assert draft_request.status_code == 201
        draft_summary = draft_request.json()["approval"]["summary"]
        assert "does not send" in draft_summary
        assert "Synthetic draft body." in draft_summary
        draft_id = draft_request.json()["approval"]["id"]
        client.post(f"/tools/approvals/{draft_id}/approve")
        draft_executed = client.post(f"/tools/approvals/{draft_id}/execute")
        assert draft_executed.status_code == 200
        assert draft_executed.json()["result"]["status"] == "draft_created"
        assert draft_executed.json()["result"]["draft_id"] == "synthetic-draft-1"
        assert [request.url.path for request in requests] == [
            "/gmail/v1/users/me/drafts"
        ]


def test_calendar_writes_require_confirmation_and_use_safe_params(tmp_path):
    scopes = required_scopes(
        read_services=["calendar"], write_features=["calendar_write"]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = request.url.path
        if request.method == "POST" and url.endswith("/calendars/primary/events"):
            return httpx.Response(
                200,
                json={
                    "id": "event-created-1",
                    "summary": "Synthetic study session",
                    "start": {"dateTime": "2026-07-01T09:00:00+05:30"},
                    "end": {"dateTime": "2026-07-01T10:00:00+05:30"},
                },
            )
        if request.method == "PATCH" and url.endswith(
            "/calendars/primary/events/event-created-1"
        ):
            return httpx.Response(
                200,
                json={
                    "id": "event-created-1",
                    "summary": "Synthetic updated session",
                    "start": {"dateTime": "2026-07-02T09:00:00+05:30"},
                    "end": {"dateTime": "2026-07-02T10:00:00+05:30"},
                },
            )
        if request.method == "DELETE" and url.endswith(
            "/calendars/primary/events/event-created-1"
        ):
            return httpx.Response(204)
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "calendar",
            "google_write_features": "calendar_write",
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "calendar", "granted": True})
        save_tokens(settings, scopes=scopes)

        with pytest.raises(GoogleConfirmationRequiredError):
            service.calendar_create_event(
                summary="Synthetic study session",
                start="2026-07-01T09:00:00+05:30",
                end="2026-07-01T10:00:00+05:30",
                location="Synthetic Library",
                attendees="study@example.test",
                confirm=False,
            )
        assert requests == []

        create_args = {
            "summary": "Synthetic study session",
            "start": "2026-07-01T09:00:00+05:30",
            "end": "2026-07-01T10:00:00+05:30",
            "location": "Synthetic Library",
            "attendees": "study@example.test",
        }
        approval_request = client.post(
            "/tools/approvals",
            json={
                "tool_name": "google_calendar_create_event",
                "arguments": create_args,
            },
        )
        assert approval_request.status_code == 201
        summary = approval_request.json()["approval"]["summary"]
        assert "Synthetic study session" in summary
        assert "2026-07-01T09:00:00+05:30" in summary
        assert "Synthetic Library" in summary
        approval_id = approval_request.json()["approval"]["id"]
        client.post(f"/tools/approvals/{approval_id}/approve")
        executed = client.post(f"/tools/approvals/{approval_id}/execute")
        assert executed.status_code == 200
        result = executed.json()["result"]
        assert result["status"] == "created"
        assert result["event"]["id"] == "event-created-1"
        assert result["send_updates"] == "none"
        post_request = requests[0]
        assert post_request.method == "POST"
        assert post_request.url.params["sendUpdates"] == "none"
        body = json_body(post_request)
        assert body["summary"] == "Synthetic study session"
        assert body["start"] == {"dateTime": "2026-07-01T03:30:00+00:00"}
        assert body["end"] == {"dateTime": "2026-07-01T04:30:00+00:00"}
        assert body["location"] == "Synthetic Library"
        assert body["attendees"] == [{"email": "study@example.test"}]

        with pytest.raises(GoogleConfirmationRequiredError):
            service.calendar_update_event(
                event_id="event-created-1", summary="Synthetic updated", confirm=False
            )
        update = service.calendar_update_event(
            event_id="event-created-1",
            summary="Synthetic updated session",
            start="2026-07-02T09:00:00+05:30",
            end="2026-07-02T10:00:00+05:30",
            confirm=True,
        )
        assert update["status"] == "updated"
        patch_request = requests[1]
        assert patch_request.method == "PATCH"
        assert patch_request.url.params["sendUpdates"] == "none"
        assert json_body(patch_request)["summary"] == "Synthetic updated session"

        with pytest.raises(GoogleConfirmationRequiredError):
            service.calendar_delete_event(
                event_id="event-created-1", confirm=False
            )
        deleted = service.calendar_delete_event(
            event_id="event-created-1", confirm=True
        )
        assert deleted["status"] == "deleted"
        assert deleted["deleted"] is True
        delete_request = requests[2]
        assert delete_request.method == "DELETE"
        assert delete_request.url.params["sendUpdates"] == "none"

        with pytest.raises(GoogleValidationError):
            service.calendar_update_event(
                event_id="event-created-1", confirm=True
            )


def test_drive_docs_tasks_writes_confirmation_and_delete_gate(tmp_path):
    scopes = required_scopes(
        read_services=["drive", "tasks"],
        write_features=[
            "drive_create",
            "drive_organize",
            "docs_write",
            "tasks_write",
        ],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = request.url
        path = url.path
        if request.method == "POST" and path == "/upload/drive/v3/files":
            return httpx.Response(
                200,
                json={
                    "id": "drive-file-1",
                    "name": "synthetic.txt",
                    "mimeType": "text/plain",
                    "parents": ["root-folder"],
                },
            )
        if request.method == "POST" and path == "/v1/documents":
            return httpx.Response(200, json={"documentId": "doc-1"})
        if request.method == "GET" and path == "/v1/documents/doc-1":
            return httpx.Response(
                200,
                json={
                    "documentId": "doc-1",
                    "body": {"content": [{"endIndex": 12}]},
                },
            )
        if request.method == "POST" and path == "/v1/documents/doc-1:batchUpdate":
            return httpx.Response(
                200,
                json={
                    "documentId": "doc-1",
                    "writeControl": {"requiredRevisionId": "rev-2"},
                },
            )
        if request.method == "GET" and path == "/drive/v3/files/drive-file-1":
            return httpx.Response(
                200,
                json={
                    "id": "drive-file-1",
                    "name": "synthetic.txt",
                    "mimeType": "text/plain",
                    "parents": ["old-folder"],
                },
            )
        if request.method == "PATCH" and path == "/drive/v3/files/drive-file-1":
            return httpx.Response(
                200,
                json={
                    "id": "drive-file-1",
                    "name": "synthetic.txt",
                    "mimeType": "text/plain",
                    "parents": ["new-folder"],
                },
            )
        if request.method == "DELETE" and path == "/drive/v3/files/drive-file-1":
            return httpx.Response(204)
        if request.method == "POST" and path == "/tasks/v1/lists/list-1/tasks":
            return httpx.Response(
                200,
                json={
                    "id": "task-1",
                    "title": "Synthetic Google task",
                    "notes": "Synthetic notes",
                    "status": "needsAction",
                },
            )
        if request.method == "PATCH" and path == "/tasks/v1/lists/list-1/tasks/task-1":
            body = json_body(request)
            status = body.get("status", "needsAction")
            return httpx.Response(
                200,
                json={
                    "id": "task-1",
                    "title": body.get("title", "Synthetic Google task"),
                    "notes": body.get("notes", "Synthetic notes"),
                    "status": status,
                },
            )
        if request.method == "DELETE" and path == "/tasks/v1/lists/list-1/tasks/task-1":
            return httpx.Response(204)
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "drive,tasks",
            "google_write_features": (
                "drive_create,drive_organize,docs_write,tasks_write"
            ),
            "google_allow_drive_delete": False,
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "drive", "granted": True})
        client.put("/google/consent", json={"service": "tasks", "granted": True})
        save_tokens(settings, scopes=scopes)

        catalog = client.get("/tools").json()
        tool_map = {item["name"]: item for item in catalog["tools"]}
        for name in [
            "google_drive_create_text_file",
            "google_drive_create_google_doc",
            "google_docs_update_document",
            "google_drive_move_file",
            "google_tasks_create_task",
            "google_tasks_update_task",
            "google_tasks_complete_task",
            "google_tasks_delete_task",
        ]:
            assert tool_map[name]["tier"] == "approval"
            assert tool_map[name]["requires_approval"] is True
            assert tool_map[name]["exposed_to_model"] is False
        assert "google_drive_delete_file" not in tool_map

        with pytest.raises(GoogleConfirmationRequiredError):
            service.drive_create_text_file(
                name="synthetic.txt", content="Synthetic content", confirm=False
            )
        with pytest.raises(GoogleConfirmationRequiredError):
            service.drive_create_google_doc(
                name="Synthetic Doc", content="Synthetic content", confirm=False
            )
        with pytest.raises(GoogleConfirmationRequiredError):
            service.docs_update_document(
                document_id="doc-1", content="Synthetic addition", confirm=False
            )
        with pytest.raises(GoogleConfirmationRequiredError):
            service.drive_move_file(
                file_id="drive-file-1", folder_id="new-folder", confirm=False
            )
        with pytest.raises(GoogleConfirmationRequiredError):
            service.tasks_create_task(
                tasklist_id="list-1", title="Synthetic Google task", confirm=False
            )
        with pytest.raises(GoogleConfirmationRequiredError):
            service.tasks_update_task(
                tasklist_id="list-1",
                task_id="task-1",
                title="Synthetic update",
                confirm=False,
            )
        with pytest.raises(GoogleConfirmationRequiredError):
            service.tasks_complete_task(
                tasklist_id="list-1", task_id="task-1", confirm=False
            )
        with pytest.raises(GoogleConfirmationRequiredError):
            service.tasks_delete_task(
                tasklist_id="list-1", task_id="task-1", confirm=False
            )
        assert requests == []

        created_file = service.drive_create_text_file(
            name="synthetic.txt",
            content="Synthetic content",
            confirm=True,
        )
        assert created_file["status"] == "created"
        assert created_file["file"]["id"] == "drive-file-1"
        upload_request = requests[-1]
        assert upload_request.url.params["uploadType"] == "multipart"
        assert upload_request.headers["content-type"].startswith(
            "multipart/related; boundary="
        )
        assert b"Synthetic content" in upload_request.content

        created_doc = service.drive_create_google_doc(
            name="Synthetic Doc", content="Synthetic doc body", confirm=True
        )
        assert created_doc["status"] == "created"
        assert created_doc["document_id"] == "doc-1"
        assert created_doc["revision_id"] == "rev-2"

        appended = service.docs_update_document(
            document_id="doc-1", content="Synthetic addition", confirm=True
        )
        assert appended["status"] == "updated"
        append_batch = [
            item
            for item in requests
            if item.url.path == "/v1/documents/doc-1:batchUpdate"
        ][-1]
        append_requests = json_body(append_batch)["requests"]
        assert append_requests == [
            {
                "insertText": {
                    "location": {"index": 11},
                    "text": "Synthetic addition",
                }
            }
        ]

        replaced = service.docs_update_document(
            document_id="doc-1",
            content="Synthetic replacement",
            mode="replace",
            confirm=True,
        )
        assert replaced["mode"] == "replace"
        replace_batch = [
            item
            for item in requests
            if item.url.path == "/v1/documents/doc-1:batchUpdate"
        ][-1]
        replace_requests = json_body(replace_batch)["requests"]
        assert replace_requests[0] == {
            "deleteContentRange": {
                "range": {"startIndex": 1, "endIndex": 11}
            }
        }
        assert replace_requests[1]["insertText"]["text"] == (
            "Synthetic replacement"
        )
        with pytest.raises(GoogleValidationError):
            service.docs_update_document(
                document_id="doc-1", content="", mode="append", confirm=True
            )

        moved = service.drive_move_file(
            file_id="drive-file-1", folder_id="new-folder", confirm=True
        )
        assert moved["status"] == "moved"
        assert moved["previous_parents"] == ["old-folder"]
        patch_move = [
            item
            for item in requests
            if item.method == "PATCH" and item.url.path == "/drive/v3/files/drive-file-1"
        ][-1]
        assert patch_move.url.params["addParents"] == "new-folder"
        assert patch_move.url.params["removeParents"] == "old-folder"

        with pytest.raises(GoogleFeatureDisabledError):
            service.drive_delete_file(file_id="drive-file-1", confirm=True)
        assert not any(item.method == "DELETE" for item in requests)

        created_task = service.tasks_create_task(
            tasklist_id="list-1",
            title="Synthetic Google task",
            notes="Synthetic notes",
            confirm=True,
        )
        assert created_task["status"] == "created"
        assert created_task["task"]["id"] == "task-1"
        updated_task = service.tasks_update_task(
            tasklist_id="list-1",
            task_id="task-1",
            title="Synthetic updated",
            confirm=True,
        )
        assert updated_task["status"] == "updated"
        assert updated_task["task"]["title"] == "Synthetic updated"
        completed_task = service.tasks_complete_task(
            tasklist_id="list-1", task_id="task-1", confirm=True
        )
        assert completed_task["status"] == "completed"
        deleted_task = service.tasks_delete_task(
            tasklist_id="list-1", task_id="task-1", confirm=True
        )
        assert deleted_task["status"] == "deleted"
        assert deleted_task["deleted"] is True
        assert client.get("/tasks").json()["total"] == 0

    # Explicit opt-in enables Drive deletion, still behind approval + confirm.
    with google_client(
        tmp_path / "delete-enabled",
        handler=handler,
        overrides={
            "google_read_services": "drive",
            "google_write_features": "drive_organize",
            "google_allow_drive_delete": True,
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "drive", "granted": True})
        save_tokens(
            settings,
            scopes=required_scopes(
                read_services=["drive"], write_features=["drive_organize"]
            ),
        )
        tool_map = {item["name"]: item for item in client.get("/tools").json()["tools"]}
        assert tool_map["google_drive_delete_file"]["tier"] == "approval"
        requested = client.post(
            "/tools/approvals",
            json={
                "tool_name": "google_drive_delete_file",
                "arguments": {"file_id": "drive-file-1"},
            },
        )
        assert requested.status_code == 201
        assert "Delete Drive file drive-file-1" in requested.json()["approval"]["summary"]
        approval_id = requested.json()["approval"]["id"]
        assert requests == []
        client.post(f"/tools/approvals/{approval_id}/approve")
        executed = client.post(f"/tools/approvals/{approval_id}/execute")
        assert executed.status_code == 200
        assert executed.json()["result"]["deleted"] is True
        assert requests[-1].method == "DELETE"
        assert requests[-1].url.path == "/drive/v3/files/drive-file-1"

    # A missing Google confirmation in API responses is reported as failure.
    with google_client(
        tmp_path / "unconfirmed-writes",
        handler=lambda request: httpx.Response(200, json={}),
        overrides={
            "google_read_services": "drive,tasks",
            "google_write_features": "drive_create,drive_organize,tasks_write",
            "google_allow_drive_delete": True,
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "drive", "granted": True})
        client.put("/google/consent", json={"service": "tasks", "granted": True})
        save_tokens(
            settings,
            scopes=required_scopes(
                read_services=["drive", "tasks"],
                write_features=["drive_create", "drive_organize", "tasks_write"],
            ),
        )
        with pytest.raises(GoogleAPIError):
            service.drive_create_text_file(
                name="synthetic.txt", content="Synthetic", confirm=True
            )
        with pytest.raises(GoogleAPIError):
            service.tasks_complete_task(
                tasklist_id="list-1", task_id="task-1", confirm=True
            )


def test_classroom_access_denial_and_read_only_boundary(tmp_path):
    scopes = required_scopes(read_services=["classroom"], write_features=[])

    def denied_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v1/"):
            return httpx.Response(
                403,
                json={
                    "error": {
                        "code": 403,
                        "message": "The caller does not have permission",
                    }
                },
            )
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=denied_handler,
        overrides={
            "google_read_services": "classroom",
            "google_write_features": "",
        },
    ) as (client, settings, requests):
        service = client.app.state.google
        client.put("/google/consent", json={"service": "classroom", "granted": True})
        save_tokens(settings, scopes=scopes)

        with pytest.raises(GoogleClassroomUnavailableError):
            service.classroom_list_courses()

        check = client.post("/google/check", json={"service": "classroom"})
        assert check.status_code == 200
        body = check.json()
        assert body["ok"] is False
        assert body["status"] == "unavailable"
        assert body["error_code"] == "google_classroom_unavailable"

        tool_call = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_classroom_list_courses",
                "arguments": {},
            },
        )
        assert tool_call.status_code == 403
        assert tool_call.json()["error"]["code"] == "google_classroom_unavailable"

        audit = client.get("/google/audit", params={"service": "classroom"}).json()
        assert audit["total"] >= 2
        assert all(item["service"] == "classroom" for item in audit["actions"])
        assert any(
            item["status"] == "denied"
            and item["error_code"] == "google_classroom_unavailable"
            for item in audit["actions"]
        )

        catalog = client.get("/tools").json()
        classroom_tools = [
            item["name"]
            for item in catalog["tools"]
            if item["name"].startswith("google_classroom_")
        ]
        assert classroom_tools
        assert all("list_" in name for name in classroom_tools)
        assert not hasattr(service.classroom, "submit_coursework")
        assert not hasattr(service.classroom, "update_grade")
        assert all("readonly" in scope for scope in scopes if "classroom" in scope)
        assert all(
            "classroom" not in scope.lower()
            or scope.endswith(".readonly")
            for scope in scopes
        )


def test_disconnect_revocation_statuses_and_token_deletion(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://oauth2.googleapis.com/revoke":
            token = form_body(request)["token"]
            if token == "refresh-ok":
                return httpx.Response(200)
            if token == "refresh-invalid":
                return httpx.Response(400, json={"error": "invalid_token"})
            return httpx.Response(500, json={"error": "temporarily_unavailable"})
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(tmp_path, handler=handler) as (
        client,
        settings,
        requests,
    ):
        service = client.app.state.google
        scopes = required_scopes(read_services=["calendar"], write_features=[])

        # Successful revocation uses refresh token and deletes local tokens.
        save_tokens(settings, scopes=scopes, refresh="refresh-ok")
        response = client.post("/google/disconnect")
        assert response.status_code == 200
        body = response.json()
        assert body["connected"] is False
        assert body["revoked"] is True
        assert body["revoke_status"] == "revoked"
        assert body["local_tokens_deleted"] is True
        assert "Google confirmed" in body["message"]
        assert form_body(requests[-1]) == {"token": "refresh-ok"}
        assert not settings.google_token_file.exists()

        save_tokens(settings, scopes=scopes, refresh="refresh-invalid")
        response = client.post("/google/disconnect")
        assert response.status_code == 200
        body = response.json()
        assert body["revoked"] is True
        assert body["revoke_status"] == "already_invalid"
        assert body["local_tokens_deleted"] is True
        assert not settings.google_token_file.exists()

        save_tokens(settings, scopes=scopes, refresh="refresh-fail")
        response = client.post("/google/disconnect")
        assert response.status_code == 200
        body = response.json()
        assert body["connected"] is False
        assert body["revoked"] is False
        assert body["revoke_status"] == "failed"
        assert body["local_tokens_deleted"] is True
        assert "could not be confirmed" in body["message"]
        assert not settings.google_token_file.exists()

        # Without refresh token, the access token is revoked.
        save_tokens(settings, scopes=scopes, refresh=None, access="access-only-token")
        response = client.post("/google/disconnect")
        assert response.status_code == 200
        assert response.json()["revoke_status"] == "failed"
        assert form_body(requests[-1]) == {"token": "access-only-token"}

        before = len(requests)
        no_tokens = client.post("/google/disconnect")
        assert no_tokens.status_code == 200
        assert no_tokens.json()["revoke_status"] == "not_connected"
        assert no_tokens.json()["local_tokens_deleted"] is False
        assert len(requests) == before

        audit = client.get("/google/audit").json()["actions"]
        disconnect_events = [
            item for item in audit if item["action"] == "disconnect"
        ]
        assert any(item["status"] == "success" for item in disconnect_events)
        assert any(
            item["status"] == "failure" and item["error_code"] == "revoke_failed"
            for item in disconnect_events
        )
        for event in audit:
            serialized = json.dumps(event)
            assert "refresh-ok" not in serialized
            assert "access-only-token" not in serialized


def test_audit_metadata_filtering_and_secret_redaction(tmp_path):
    with google_client(tmp_path) as (client, settings, requests):
        repo = client.app.state.google_repo
        audit = repo.add_audit(
            action="synthetic_audit",
            service="gmail",
            status="success",
            metadata={
                "safe_count": 3,
                "access_token": "secret-access-token",
                "refresh_token": "secret-refresh-token",
                "client_secret": "secret-client-secret",
                "password": "secret-password",
                "authorization": "Bearer secret-bearer",
                "code_verifier": "secret-verifier",
                "body": "private body",
                "content": "private content",
                "query": "private query",
                "email": "private@example.test",
                "subject": "private subject",
                "description": "private description",
                "note": "private note",
                "text": "private text",
                "prompt": "private prompt",
                "message": "private message",
                "url": "https://private.example.test",
                "code": "private-code",
                "nested": {
                    "safe_flag": True,
                    "token": "nested-secret",
                    "deep": [1, "x", {"secret": "hidden"}],
                },
                "list": [1, 2, "three"],
            },
        )
        assert audit["metadata"]["safe_count"] == 3
        assert audit["metadata"]["nested"]["safe_flag"] is True
        serialized = json.dumps(audit["metadata"])
        assert "secret" not in serialized
        assert "private" not in serialized
        for key in [
            "access_token",
            "refresh_token",
            "client_secret",
            "password",
            "authorization",
            "code_verifier",
            "body",
            "content",
            "query",
            "email",
            "subject",
            "description",
            "note",
            "text",
            "prompt",
            "message",
            "url",
            "code",
        ]:
            assert key not in audit["metadata"]

        listing = client.get("/google/audit", params={"limit": 10, "service": "gmail"})
        assert listing.status_code == 200
        body = listing.json()
        assert body["total"] == 1
        assert body["actions"][0]["action"] == "synthetic_audit"
        assert "private" not in listing.text
        assert "secret" not in listing.text

        invalid_limit = client.get("/google/audit", params={"limit": 0})
        assert invalid_limit.status_code == 422
        invalid_service = client.get("/google/audit", params={"service": "unknown"})
        assert invalid_service.status_code == 422
        assert invalid_service.json()["error"]["code"] == "google_invalid_request"

        redactor = SecretRedactor([CLIENT_SECRET])
        text = " ".join(
            [
                f"token={ACCESS_TOKEN}",
                f"refresh={REFRESH_TOKEN}",
                f"secret={CLIENT_SECRET}",
                "Authorization: Bearer synthetic-bearer-token-123",
            ]
        )
        redacted = redactor.redact(text)
        assert ACCESS_TOKEN not in redacted
        assert REFRESH_TOKEN not in redacted
        assert CLIENT_SECRET not in redacted
        assert "synthetic-bearer-token-123" not in redacted
        assert "[REDACTED]" in redacted


def test_google_tool_availability_tracks_connection_scope_and_features(tmp_path):
    calendar_read = required_scopes(
        read_services=["calendar"], write_features=[]
    )
    all_calendar = required_scopes(
        read_services=["calendar"], write_features=["calendar_write"]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "unexpected"}})

    with google_client(
        tmp_path,
        handler=handler,
        overrides={
            "google_read_services": "calendar",
            "google_write_features": "calendar_write",
        },
    ) as (client, settings, requests):
        client.put("/google/consent", json={"service": "calendar", "granted": True})
        baseline = {item["name"] for item in client.get("/tools").json()["tools"]}
        assert not any(name.startswith("google_") for name in baseline)

        save_tokens(settings, scopes=calendar_read)
        catalog = client.get("/tools").json()
        tool_names = {item["name"] for item in catalog["tools"]}
        assert "google_calendar_list_calendars" in tool_names
        assert "google_calendar_list_events" in tool_names
        assert "google_calendar_create_event" not in tool_names
        assert "google_calendar_update_event" not in tool_names
        assert "google_calendar_delete_event" not in tool_names

        save_tokens(settings, scopes=all_calendar)
        catalog = client.get("/tools").json()
        tool_names = {item["name"] for item in catalog["tools"]}
        model_names = {item["name"] for item in catalog["model_tools"]}
        for name in [
            "google_calendar_create_event",
            "google_calendar_update_event",
            "google_calendar_delete_event",
        ]:
            assert name in tool_names
            assert name not in model_names
        assert all(
            item["name"] in model_names
            for item in catalog["model_tools"]
            if item["name"].startswith("google_calendar_")
            and "create" not in item["name"]
            and "update" not in item["name"]
            and "delete" not in item["name"]
        )

        # An unavailable/approval tool cannot be invoked through free execute.
        forbidden = client.post(
            "/tools/execute",
            json={
                "tool_name": "google_calendar_create_event",
                "arguments": {
                    "summary": "Synthetic",
                    "start": "2026-07-01T09:00:00+05:30",
                    "end": "2026-07-01T10:00:00+05:30",
                },
            },
        )
        assert forbidden.status_code == 409
        assert forbidden.json()["error"]["code"] == "tool_approval_required"
        assert requests == []

        # Missing/invalid required args are rejected by the tool schema.
        bad_args = client.post(
            "/tools/approvals",
            json={
                "tool_name": "google_calendar_create_event",
                "arguments": {"summary": "Synthetic"},
            },
        )
        assert bad_args.status_code == 422
        assert bad_args.json()["error"]["code"] == "invalid_tool_arguments"

        # Disconnect removes Google tools from the catalog.
        settings.google_token_file.unlink()
        catalog = client.get("/tools").json()
        assert not any(
            item["name"].startswith("google_") for item in catalog["tools"]
        )
        assert not any(
            item["name"].startswith("google_")
            for item in catalog["model_tools"]
        )
