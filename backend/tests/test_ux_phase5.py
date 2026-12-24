"""Phase 5 UX tests: in-app notifications, quiet hours, Telegram and Google warnings."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.briefings import BriefingRepository, BriefingService
from backend.app.db import Database
from backend.app.google.repository import GoogleRepository
from backend.app.google.scopes import SERVICE_READ_SCOPES
from backend.app.google.service import GoogleService
from backend.app.google.tokens import GoogleTokenStore
from backend.app.main import create_app
from backend.app.notifications import (
    NotificationRepository,
    NotificationService,
    TelegramChannel,
)
from backend.app.productivity import ProductivityService
from backend.app.productivity_repository import ProductivityRepository
from backend.tests.helpers import MockProvider, login, make_settings


def _service(
    tmp_path: Path,
    *,
    now_fn=None,
    telegram: TelegramChannel | None = None,
    google: Any = None,
    **overrides: Any,
) -> NotificationService:
    database = Database(tmp_path / "notifications.db")
    database.initialize()
    settings = make_settings(
        tmp_path,
        timezone="UTC",
        scheduler_enabled=False,
        **overrides,
    )
    return NotificationService(
        settings=settings,
        repository=NotificationRepository(database),
        telegram=telegram,
        google_service=google,
        now_fn=now_fn,
    )


def _utc(hour: int, minute: int = 0, *, day: int = 24) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def test_notification_dedupe_window_and_secret_redaction(tmp_path: Path, caplog) -> None:
    now = {"value": _utc(12)}
    service = _service(
        tmp_path,
        now_fn=lambda: now["value"],
        notify_dedupe_minutes=30,
        telegram_bot_token=SecretStr("telegram-secret-token-123456"),
    )
    caplog.set_level(logging.INFO, logger="athena")

    first, created = service.notify(
        kind="reminder",
        title="Synthetic reminder",
        body="Synthetic body",
        dedupe_key="reminder:1",
    )
    assert created is True
    second, created_again = service.notify(
        kind="reminder",
        title="Synthetic reminder",
        body="Synthetic body",
        dedupe_key="reminder:1",
    )
    assert created_again is False
    assert second["id"] == first["id"]
    assert len(service.list_notifications()[0]) == 1

    now["value"] = now["value"] + timedelta(minutes=31)
    third, created_later = service.notify(
        kind="reminder",
        title="Synthetic reminder",
        body="Synthetic body",
        dedupe_key="reminder:1",
    )
    assert created_later is True
    assert third["id"] != first["id"]

    redacted, _ = service.notify(
        kind="system",
        title="Token telegram-secret-token-123456 leaked",
        body="Also telegram-secret-token-123456",
    )
    assert "telegram-secret-token-123456" not in redacted["title"]
    assert "telegram-secret-token-123456" not in redacted["body"]
    logs = " ".join(record.getMessage() for record in caplog.records)
    logs += " ".join(str(record.__dict__.get("fields", "")) for record in caplog.records)
    assert "telegram-secret-token-123456" not in logs
    assert "Synthetic body" not in logs


def test_quiet_hours_urgent_normal_and_low_digest(tmp_path: Path) -> None:
    now = {"value": _utc(23)}
    service = _service(tmp_path, now_fn=lambda: now["value"])

    urgent, _ = service.notify(kind="system", title="Urgent", priority="urgent")
    normal, _ = service.notify(kind="system", title="Normal", priority="normal")
    low, _ = service.notify(kind="system", title="Low", priority="low")
    assert urgent["channel_state"] == "pending"
    assert normal["channel_state"] == "held"
    assert low["channel_state"] == "held"

    rows, _total, unread = service.list_notifications()
    assert unread == 3
    by_title = {row["title"]: row for row in rows}
    assert by_title["Normal"]["deliver_at"] == "2026-12-25T07:00:00+00:00"
    assert by_title["Low"]["deliver_at"] == "2026-12-25T09:00:00+00:00"

    now["value"] = _utc(12, day=25)
    daytime, _ = service.notify(kind="system", title="Daytime normal")
    assert daytime["channel_state"] == "pending"
    low_day, _ = service.notify(kind="system", title="Daytime low", priority="low")
    assert low_day["channel_state"] == "held"
    assert low_day["deliver_at"] == "2026-12-26T09:00:00+00:00"


def test_telegram_privacy_generic_and_include_details() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    channel = TelegramChannel(
        token="bot-secret-token-abc",
        chat_id="12345",
        transport=httpx.MockTransport(handler),
    )
    row = {
        "title": "Private email subject",
        "body": "Sensitive body text",
        "kind": "briefing",
    }
    generic = channel.format_notification(row, include_details=False)
    assert "Private email subject" not in generic
    assert "Sensitive body text" not in generic
    detailed = channel.format_notification(row, include_details=True)
    assert "Private email subject" in detailed
    assert "Sensitive body text" in detailed

    digest = channel.format_digest([row, row], include_details=False)
    assert "2 new notifications" in digest
    assert "Private email subject" not in digest

    assert channel.send_message("Synthetic generic message") is True
    body = requests[-1].content.decode("utf-8")
    assert "Synthetic generic message" in body
    assert requests[-1].url.path == "/botbot-secret-token-abc/sendMessage"


def test_telegram_polling_ignores_other_chats_and_commands() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "ok": True,
                "result": [
                    {
                        "update_id": 10,
                        "message": {
                            "chat": {"id": 999},
                            "text": "message from another chat",
                        },
                    },
                    {
                        "update_id": 11,
                        "message": {
                            "chat": {"id": 12345},
                            "text": "/start",
                        },
                    },
                    {
                        "update_id": 12,
                        "message": {
                            "chat": {"id": 12345},
                            "text": "plain message",
                        },
                    },
                ],
            },
        )

    channel = TelegramChannel(
        token="bot-secret-token-xyz",
        chat_id="12345",
        poll_timeout_seconds=0,
        transport=httpx.MockTransport(handler),
    )
    result = channel.poll_once()
    assert result["ignored"] == 3
    assert result["offset"] == 13
    assert "offset" not in requests[0].url.params
    channel.poll_once()
    assert requests[1].url.params["offset"] == "13"
    assert float(requests[1].url.params["timeout"]) == 0.0

    disabled = TelegramChannel(token=None, chat_id=None)
    assert disabled.enabled is False
    assert disabled.poll_once()["enabled"] is False


class FakeTelegram(TelegramChannel):
    def __init__(self, *, enabled: bool = True) -> None:
        super().__init__(
            token="synthetic-token" if enabled else None,
            chat_id="123" if enabled else None,
        )
        self.sent: list[str] = []

    def send_message(self, text: str) -> bool:
        self.sent.append(text)
        return True


def test_channel_delivery_digest_and_disabled_skip(tmp_path: Path) -> None:
    now = {"value": _utc(12)}
    telegram = FakeTelegram()
    service = _service(
        tmp_path,
        now_fn=lambda: now["value"],
        telegram=telegram,
        notify_include_details=False,
    )
    normal, _ = service.notify(
        kind="briefing", title="Private title", body="Private body"
    )
    low1, _ = service.notify(kind="system", title="Low one", priority="low")
    low2, _ = service.notify(kind="system", title="Low two", priority="low")
    assert normal["channel_state"] == "pending"

    result = service.run_due(now=now["value"])
    assert result["delivered"] == 1
    assert result["digests"] == 0
    assert len(telegram.sent) == 1
    assert "Private title" not in telegram.sent[0]

    # Low notifications are held until the next digest hour.
    assert service.run_due(now=now["value"])["delivered"] == 0
    next_day = _utc(9, day=25)
    result = service.run_due(now=next_day)
    assert result["digests"] == 1
    assert result["delivered"] == 2
    assert len(telegram.sent) == 2
    assert "2 new notifications" in telegram.sent[-1]
    assert "Low one" not in telegram.sent[-1]

    rows, _total, _unread = service.list_notifications()
    states = {row["id"]: row["channel_state"] for row in rows}
    assert states[low1["id"]] == "delivered"
    assert states[low2["id"]] == "delivered"

    now2 = {"value": _utc(12)}
    disabled_dir = tmp_path / "disabled"
    disabled_dir.mkdir()
    disabled_service = _service(
        disabled_dir,
        now_fn=lambda: now2["value"],
        telegram=FakeTelegram(enabled=False),
    )
    row, _ = disabled_service.notify(kind="system", title="Skipped")
    outcome = disabled_service.run_due(now=now2["value"])
    assert outcome["skipped"] == 1
    listed = disabled_service.list_notifications()[0][0]
    assert listed["id"] == row["id"]
    assert listed["channel_state"] == "skipped"


class FakeGoogleHealth:
    def __init__(self, status: dict[str, Any], token: dict[str, Any] | None) -> None:
        self._status = status
        self._token = token
        self.token_store = self

    def status(self) -> dict[str, Any]:
        return dict(self._status)

    def load(self) -> dict[str, Any] | None:
        return dict(self._token) if self._token is not None else None


def test_google_expiry_and_reauth_warning_action(tmp_path: Path) -> None:
    now = _utc(12)
    google = FakeGoogleHealth(
        {"connected": True, "needs_reauth": False, "token_store_error": False},
        {
            "expiry": (now + timedelta(days=3)).isoformat(),
            "refresh_token": None,
        },
    )
    service = _service(
        tmp_path,
        now_fn=lambda: now,
        google=google,
        google_expiry_warning_days=6,
    )
    warnings = service.check_google_health(now=now)
    assert len(warnings) == 1
    warning = warnings[0]
    assert warning["kind"] == "google_expiry"
    assert warning["action_label"] == "Reconnect Google"
    assert warning["action_target"] == "google"

    # A second check within the dedupe window does not create a duplicate.
    assert service.check_google_health(now=now) == []

    far_dir = tmp_path / "far"
    far_dir.mkdir()
    far_google = FakeGoogleHealth(
        {"connected": True, "needs_reauth": False, "token_store_error": False},
        {
            "expiry": (now + timedelta(days=10)).isoformat(),
            "refresh_token": None,
        },
    )
    far_service = _service(far_dir, now_fn=lambda: now, google=far_google)
    assert far_service.check_google_health(now=now) == []

    # A refresh token keeps the account self-renewing; no warning.
    refresh_dir = tmp_path / "refresh"
    refresh_dir.mkdir()
    refresh_google = FakeGoogleHealth(
        {"connected": True, "needs_reauth": False, "token_store_error": False},
        {
            "expiry": (now + timedelta(days=1)).isoformat(),
            "refresh_token": "synthetic-refresh",
        },
    )
    refresh_service = _service(refresh_dir, now_fn=lambda: now, google=refresh_google)
    assert refresh_service.check_google_health(now=now) == []

    reauth_dir = tmp_path / "reauth"
    reauth_dir.mkdir()
    reauth_google = FakeGoogleHealth(
        {"connected": False, "needs_reauth": True, "token_store_error": False},
        None,
    )
    reauth_service = _service(reauth_dir, now_fn=lambda: now, google=reauth_google)
    warnings = reauth_service.check_google_health(now=now)
    assert len(warnings) == 1
    assert warnings[0]["title"] == "Reconnect Google"


def test_google_invalid_grant_triggers_reconnect_notification(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith("https://oauth2.googleapis.com/token"):
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(401, json={"error": {"message": "unexpected"}})

    settings = make_settings(
        tmp_path,
        scheduler_enabled=False,
        google_enabled=True,
        google_client_id="synthetic-client-id",
        google_client_secret=SecretStr("synthetic-client-secret-value"),
        google_public_base_url="https://athena.example.test",
        google_read_services="calendar",
        google_consent_required=False,
    )
    app = create_app(
        settings=settings,
        provider=MockProvider(),
        google_transport=httpx.MockTransport(handler),
    )
    with TestClient(app) as client:
        response = login(client)
        assert response.status_code == 200
        expired = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        GoogleTokenStore(settings.google_token_file).save(
            {
                "access_token": "ya29.expired-access-token",
                "refresh_token": "synthetic-refresh-token",
                "token_type": "Bearer",
                "expiry": expired,
                "scopes": SERVICE_READ_SCOPES["calendar"],
            }
        )
        checked = client.post("/google/check", json={"service": "calendar"})
        assert checked.status_code == 200
        assert checked.json()["error_code"] == "google_reauth_required"

        listed = client.get("/notifications")
        assert listed.status_code == 200
        notifications = listed.json()["notifications"]
        assert any(
            item["kind"] == "google_expiry"
            and item["action_label"] == "Reconnect Google"
            and item["action_target"] == "google"
            for item in notifications
        )
        # No token values ever reach notification text or logs.
        serialized = listed.text
        assert "synthetic-refresh-token" not in serialized
        assert "synthetic-client-secret-value" not in serialized


def test_briefing_delivery_is_notified_once(tmp_path: Path) -> None:
    service = _service(tmp_path)
    database = Database(tmp_path / "notifications.db")
    productivity_repo = ProductivityRepository(database)
    productivity = ProductivityService(productivity_repo, default_timezone="UTC")
    now = _utc(18)
    due_iso = (now - timedelta(minutes=1)).isoformat()
    briefing_repo = BriefingRepository(database)
    briefing, created = briefing_repo.insert_pending(
        kind="task_deadline",
        ref_id="task-1",
        title="Synthetic deadline",
        body="Task deadline: Synthetic deadline",
        due_at=(now + timedelta(hours=12)).isoformat(),
        deliver_at=due_iso,
    )
    assert created is True
    briefings = BriefingService(
        settings=make_settings(tmp_path, timezone="UTC", scheduler_enabled=False),
        repository=briefing_repo,
        productivity=productivity,
        notifier=service.notify_briefing,
    )
    delivered = briefings.deliver_due(now=now)
    assert len(delivered) == 1
    assert briefings.deliver_due(now=now) == []
    notifications, total, _unread = service.list_notifications()
    assert total == 1
    assert notifications[0]["kind"] == "briefing"
    assert notifications[0]["title"] == "Synthetic deadline"
    assert briefing["id"]


def test_reminder_delivery_notified_once_via_reminder_deliveries(tmp_path: Path) -> None:
    service = _service(tmp_path)
    database = Database(tmp_path / "notifications.db")
    productivity_repo = ProductivityRepository(database)
    productivity = ProductivityService(productivity_repo, default_timezone="UTC")
    productivity.notifier = service.notify_reminder
    remind_at = datetime.now(timezone.utc) + timedelta(seconds=30)
    reminder = productivity.create_reminder(
        title="Synthetic reminder", remind_at=remind_at.isoformat()
    )
    later = remind_at + timedelta(minutes=1)
    deliveries = productivity.run_due(now=later)
    assert len(deliveries) == 1
    # Running again must not deliver or notify twice.
    assert productivity.run_due(now=later + timedelta(minutes=1)) == []
    notifications, total, _unread = service.list_notifications()
    assert total == 1
    assert notifications[0]["kind"] == "reminder"
    assert notifications[0]["title"] == "Synthetic reminder"
    stored_deliveries = productivity_repo.list_deliveries(reminder["id"])
    assert len(stored_deliveries) == 1


def test_notification_routes_require_auth_and_manage_state(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, scheduler_enabled=False)
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        assert client.get("/notifications").status_code == 401
        assert client.post("/notifications/read-all").status_code == 401
        assert login(client).status_code == 200
        notifications = client.app.state.notifications

        first, _ = notifications.notify(kind="system", title="First")
        second, _ = notifications.notify(kind="system", title="Second")
        listed = client.get("/notifications")
        assert listed.status_code == 200
        payload = listed.json()
        assert payload["unread_count"] == 2
        assert payload["total"] == 2
        assert [item["title"] for item in payload["notifications"]] == [
            "Second",
            "First",
        ]

        read = client.post(f"/notifications/{first['id']}/read")
        assert read.status_code == 200
        assert read.json()["notification"]["status"] == "read"
        assert client.get("/notifications").json()["unread_count"] == 1

        cross_origin = client.post(
            f"/notifications/{second['id']}/dismiss",
            headers={"Origin": "http://evil.example"},
        )
        assert cross_origin.status_code == 403
        assert cross_origin.json()["error"]["code"] == "origin_not_allowed"

        dismissed = client.post(f"/notifications/{second['id']}/dismiss")
        assert dismissed.status_code == 200
        assert dismissed.json()["notification"]["status"] == "dismissed"
        active = client.get("/notifications").json()
        assert active["total"] == 1
        assert active["unread_count"] == 0
        dismissed_only = client.get("/notifications", params={"status": "dismissed"})
        assert dismissed_only.json()["total"] == 1

        third, _ = notifications.notify(kind="system", title="Third")
        assert third["id"]
        read_all = client.post("/notifications/read-all")
        assert read_all.status_code == 200
        assert read_all.json()["updated"] == 1
        assert client.get("/notifications").json()["unread_count"] == 0

        assert client.post("/notifications/missing/read").status_code == 404
        invalid = client.get("/notifications", params={"status": "bogus"})
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "invalid_notification_status"


def test_telegram_settings_are_redacted(tmp_path: Path) -> None:
    settings = make_settings(
        tmp_path,
        telegram_bot_token=SecretStr("123456:secret-telegram-bot-token"),
        telegram_chat_id="12345",
    )
    assert "123456:secret-telegram-bot-token" in settings.secret_values
    assert "123456:secret-telegram-bot-token" not in repr(settings)
    assert settings.notify_include_details is False
