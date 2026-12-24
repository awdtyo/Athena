"""Phase 6 UX tests: activity/undo, progressive trust, permissions and context."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.activity import ActivityRateLimitError, ActivityService
from backend.app.db import Database
from backend.app.main import create_app
from backend.app.tool_policy import is_trust_eligible
from backend.app.tools import ToolService
from backend.app.tools_repository import TrustRuleRepository
from backend.tests.helpers import MockProvider, login, make_settings


def _activities(client: TestClient, limit: int = 20) -> list[dict[str, Any]]:
    response = client.get("/activity", params={"limit": limit})
    assert response.status_code == 200, response.text
    return response.json()["activity"]


def _latest(client: TestClient) -> dict[str, Any]:
    entries = _activities(client, limit=1)
    assert entries
    return entries[0]


def _create_task(client: TestClient, title: str, **extra: Any) -> dict[str, Any]:
    response = client.post("/tasks", json={"title": title, **extra})
    assert response.status_code == 201, response.text
    return response.json()["task"]


def _seed_approval(
    client: TestClient,
    tool_name: str,
    *,
    status: str = "approved",
    decided_at: str | None = None,
) -> str:
    repository = client.app.state.tool_approvals_repo
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    record = repository.create_approval(
        tool_name=tool_name,
        tier="approval",
        arguments={"tool_name": tool_name},
        summary="Synthetic approval.",
        expires_at=expires_at,
    )
    if status == "rejected":
        assert repository.decide(record["id"], "rejected", decided_at or datetime.now(timezone.utc).isoformat())
    else:
        assert repository.decide(
            record["id"],
            "approved",
            decided_at or datetime.now(timezone.utc).isoformat(),
        )
    return str(record["id"])


# ----------------------------------------------------------------------
# Activity + undo
# ----------------------------------------------------------------------


def test_activity_task_reminder_lifecycle_and_privacy(authed_client, caplog) -> None:
    client = authed_client
    caplog.set_level(logging.INFO, logger="athena")
    assert client.get("/activity").status_code == 200

    # Create + undo task
    task = _create_task(client, "Secret task title 123", priority="high")
    entry = _latest(client)
    assert entry["kind"] == "task"
    assert entry["action"] == "created"
    assert entry["summary"] == "Created task."
    assert entry["undoable"] is True
    assert entry["undo_state"] == "available"
    assert entry["target_id"] == task["id"]
    serialized = json.dumps(_activities(client, limit=50))
    assert "Secret task title 123" not in serialized
    assert "undo_data" not in serialized

    undone = client.post(f"/activity/{entry['id']}/undo")
    assert undone.status_code == 200, undone.text
    assert undone.json()["activity"]["undo_state"] == "used"
    assert undone.json()["activity"]["undone_at"] is not None
    assert client.get(f"/tasks/{task['id']}").status_code == 404

    again = client.post(f"/activity/{entry['id']}/undo")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "activity_not_undoable"

    # Update + undo restores previous fields
    task2 = _create_task(client, "Original title", description="Original")
    assert client.patch(
        f"/tasks/{task2['id']}", json={"title": "Changed title", "priority": "urgent"}
    ).status_code == 200
    entry = _latest(client)
    assert entry["action"] == "updated"
    assert entry["summary"] == "Updated task."
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    restored = client.get(f"/tasks/{task2['id']}").json()["task"]
    assert restored["title"] == "Original title"
    assert restored["priority"] == "medium"

    # Complete + undo restores open status
    assert client.post(f"/tasks/{task2['id']}/complete").status_code == 200
    entry = _latest(client)
    assert entry["action"] == "completed"
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    restored = client.get(f"/tasks/{task2['id']}").json()["task"]
    assert restored["status"] == "open"
    assert restored["completed_at"] is None

    # Archive + undo restores previous status
    assert client.post(f"/tasks/{task2['id']}/archive").status_code == 200
    entry = _latest(client)
    assert entry["action"] == "archived"
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    restored = client.get(f"/tasks/{task2['id']}").json()["task"]
    assert restored["status"] == "open"

    # Reminder create + undo deletes; cancel + undo reopens pending
    reminder_response = client.post(
        "/reminders",
        json={
            "title": "Secret reminder title 456",
            "remind_at": "2031-01-01T09:00:00+05:30",
            "timezone": "Asia/Kolkata",
        },
    )
    assert reminder_response.status_code == 201
    reminder = reminder_response.json()["reminder"]
    entry = _latest(client)
    assert entry["action"] == "created"
    assert entry["summary"] == "Created reminder."
    assert "Secret reminder title 456" not in json.dumps(_activities(client, limit=50))
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    assert client.get(f"/reminders/{reminder['id']}").status_code == 404

    reminder2 = client.post(
        "/reminders",
        json={
            "title": "Another reminder",
            "remind_at": "2031-01-01T09:00:00+05:30",
            "timezone": "Asia/Kolkata",
        },
    ).json()["reminder"]
    assert client.post(f"/reminders/{reminder2['id']}/cancel").status_code == 200
    entry = _latest(client)
    assert entry["action"] == "cancelled"
    assert entry["summary"] == "Cancelled reminder."
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    reopened = client.get(f"/reminders/{reminder2['id']}").json()["reminder"]
    assert reopened["status"] == "pending"

    logs = " ".join(record.getMessage() for record in caplog.records)
    logs += " ".join(str(record.__dict__.get("fields", "")) for record in caplog.records)
    assert "Secret task title 123" not in logs
    assert "Secret reminder title 456" not in logs


def test_activity_memory_and_style_notes_undo(authed_client, caplog) -> None:
    client = authed_client
    caplog.set_level(logging.INFO, logger="athena")

    # Style notes
    assert client.put("/style-notes", json={"notes": ["Use short bullets."]}).status_code == 200
    assert client.put(
        "/style-notes", json={"notes": ["Use short bullets.", "Avoid emoji."]}
    ).status_code == 200
    entry = _latest(client)
    assert entry["kind"] == "style_notes"
    assert entry["summary"] == "Updated style notes."
    assert entry["target_id"] is None
    assert "Avoid emoji." not in json.dumps(_activities(client, limit=50))
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    assert client.get("/style-notes").json() == {"notes": ["Use short bullets."]}

    # Memory create
    created = client.post(
        "/memories",
        json={
            "category": "user_fact",
            "content": "Private memory content 987",
            "subject": "private subject",
        },
    )
    assert created.status_code == 201, created.text
    memory = created.json()["memory"]
    entry = _latest(client)
    assert entry["summary"] == "Saved memory."
    assert entry["kind"] == "memory"
    serialized = json.dumps(_activities(client, limit=50))
    assert "Private memory content 987" not in serialized
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    assert client.get(f"/memories/{memory['id']}").status_code == 404

    # Memory update + undo restores previous content
    memory2 = client.post(
        "/memories",
        json={"category": "user_fact", "content": "Original memory body"},
    ).json()["memory"]
    assert client.put(
        f"/memories/{memory2['id']}",
        json={"content": "Updated memory body", "source": "memory_correction"},
    ).status_code == 200
    entry = _latest(client)
    assert entry["action"] == "updated"
    assert entry["summary"] == "Updated memory."
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    restored = client.get(f"/memories/{memory2['id']}").json()["memory"]
    assert restored["content"] == "Original memory body"

    # Memory delete + undo restores record
    assert client.delete(f"/memories/{memory2['id']}").status_code == 200
    entry = _latest(client)
    assert entry["action"] == "deleted"
    assert entry["summary"] == "Deleted memory."
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    restored = client.get(f"/memories/{memory2['id']}").json()["memory"]
    assert restored["content"] == "Original memory body"

    # Supersede + undo re-activates the previous memory
    old = client.post(
        "/memories",
        json={"category": "user_fact", "content": "Pet name is Rex", "subject": "pet"},
    ).json()["memory"]
    new = client.post(
        "/memories",
        json={"category": "user_fact", "content": "Pet name is Max", "subject": "pet"},
    ).json()["memory"]
    assert new["supersedes_id"] == old["id"]
    old_row = client.get(f"/memories/{old['id']}").json()["memory"]
    assert old_row["status"] == "superseded"
    entry = _latest(client)
    assert entry["summary"] == "Saved memory."
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    assert client.get(f"/memories/{new['id']}").status_code == 404
    old_row = client.get(f"/memories/{old['id']}").json()["memory"]
    assert old_row["status"] == "active"
    assert old_row["superseded_by"] is None

    logs = " ".join(record.getMessage() for record in caplog.records)
    logs += " ".join(str(record.__dict__.get("fields", "")) for record in caplog.records)
    assert "Private memory content 987" not in logs
    assert "Updated memory body" not in logs


def test_activity_expiry_cross_origin_and_missing(authed_client) -> None:
    client = authed_client
    assert client.get("/activity").status_code == 200

    task = _create_task(client, "Expiring task")
    entry = _latest(client)
    database = client.app.state.db
    with database.connect() as conn:
        with conn:
            conn.execute(
                "UPDATE activity_log SET expires_at = ? WHERE id = ?",
                ("2000-01-01T00:00:00+00:00", entry["id"]),
            )
    expired = client.post(f"/activity/{entry['id']}/undo")
    assert expired.status_code == 409
    assert expired.json()["error"]["code"] == "activity_undo_expired"
    assert client.get(f"/tasks/{task['id']}").status_code == 200
    assert _latest(client)["undo_state"] == "expired"

    # Missing entry
    missing = client.post("/activity/does-not-exist/undo")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "activity_not_found"

    # Cross-origin state change is rejected
    task2 = _create_task(client, "Cross origin task")
    entry2 = _latest(client)
    cross = client.post(
        f"/activity/{entry2['id']}/undo",
        headers={"Origin": "https://evil.example"},
    )
    assert cross.status_code == 403
    assert cross.json()["error"]["code"] == "origin_not_allowed"
    assert client.get(f"/tasks/{task2['id']}").status_code == 200

    # Unauthenticated access is rejected
    anonymous = TestClient(client.app)
    assert anonymous.get("/activity").status_code == 401
    assert anonymous.post(f"/activity/{entry['id']}/undo").status_code == 401


def test_activity_tool_approval_and_no_undo_for_non_undoables(authed_client) -> None:
    client = authed_client
    requested = client.post(
        "/tools/approvals",
        json={"tool_name": "create_task", "arguments": {"title": "Approved activity task"}},
    )
    assert requested.status_code == 201
    approval_id = requested.json()["approval"]["id"]
    assert client.post(f"/tools/approvals/{approval_id}/approve").status_code == 200
    executed = client.post(f"/tools/approvals/{approval_id}/execute")
    assert executed.status_code == 200, executed.text
    body = executed.json()
    assert body["activity"]["summary"] == "Created task."
    task_id = body["result"]["task"]["id"]
    entry = _latest(client)
    assert entry["source"] == "athena"
    assert client.post(f"/activity/{entry['id']}/undo").status_code == 200
    assert client.get(f"/tasks/{task_id}").status_code == 404

    # Sent email / Drive changes never produce undoable activity
    activity = client.app.state.activity
    assert activity.record_tool_result(
        "google_gmail_send_message", {"status": "sent", "message_id": "m1"}
    ) is None
    assert activity.record_tool_result(
        "google_drive_create_folder", {"folder": {"id": "f1"}}
    ) is None
    entry = activity.record(
        kind="google_gmail",
        action="sent",
        target_type="google_gmail_message",
        target_id="m1",
        summary="Sent email.",
    )
    assert entry["target_id"] is None
    undo = client.post(f"/activity/{entry['id']}/undo")
    assert undo.status_code == 409
    assert undo.json()["error"]["code"] == "activity_not_undoable"


class _FakeGoogle:
    def __init__(self, available: bool = True) -> None:
        self.available = available
        self.calendar_deletes: list[dict[str, Any]] = []
        self.task_deletes: list[dict[str, Any]] = []

    def is_available(self, service: str, feature: str | None = None) -> bool:
        return self.available

    def calendar_delete_event(self, **kwargs: Any) -> dict[str, Any]:
        self.calendar_deletes.append(kwargs)
        return {"deleted": True}

    def tasks_delete_task(self, **kwargs: Any) -> dict[str, Any]:
        self.task_deletes.append(kwargs)
        return {"deleted": True}


def _direct_activity(tmp_path: Path, google: _FakeGoogle) -> ActivityService:
    database = Database(tmp_path / "activity.db")
    database.initialize()
    return ActivityService(
        database=database,
        google_service=google,
        undo_seconds=30,
    )


def test_google_undo_is_gated_and_rate_limited(tmp_path: Path) -> None:
    google = _FakeGoogle(available=True)
    activity = _direct_activity(tmp_path, google)

    event_entry = activity.record_tool_result(
        "google_calendar_create_event",
        {
            "calendar_id": "primary",
            "event": {"id": "event-123"},
            "status": "created",
        },
    )
    assert event_entry is not None
    assert event_entry["target_id"] is None
    assert event_entry["target_type"] == "google_calendar_event"
    assert "event-123" not in json.dumps(activity.list()[0])
    undone = activity.undo(event_entry["id"])
    assert undone["undo_state"] == "used"
    assert google.calendar_deletes == [
        {"event_id": "event-123", "calendar_id": "primary", "confirm": True}
    ]

    task_entry = activity.record_tool_result(
        "google_tasks_create_task",
        {"tasklist_id": "list-1", "task": {"id": "task-1"}, "status": "created"},
    )
    assert task_entry is not None
    assert task_entry["target_id"] is None
    activity.undo(task_entry["id"])
    assert google.task_deletes == [
        {"tasklist_id": "list-1", "task_id": "task-1", "confirm": True}
    ]

    # Once write access is unavailable, undo fails safely and marks failed.
    google.available = False
    blocked = activity.record_tool_result(
        "google_calendar_create_event",
        {"calendar_id": "primary", "event": {"id": "event-999"}},
    )
    assert blocked is not None
    with pytest.raises(Exception) as excinfo:
        activity.undo(blocked["id"])
    assert getattr(excinfo.value, "code", None) == "activity_undo_failed"
    entries = {item["id"]: item for item in activity.list(limit=50)[0]}
    assert entries[blocked["id"]]["undo_state"] == "failed"
    assert google.calendar_deletes == [
        {"event_id": "event-123", "calendar_id": "primary", "confirm": True}
    ]

    # Rate limit allows 5 outbound undos per window, then raises 429-style error.
    google.available = True
    for index in range(2):
        entry = activity.record_tool_result(
            "google_calendar_create_event",
            {"calendar_id": "primary", "event": {"id": f"rate-{index}"}},
        )
        assert entry is not None
        activity.undo(entry["id"])
    extra = activity.record_tool_result(
        "google_calendar_create_event",
        {"calendar_id": "primary", "event": {"id": "rate-over"}},
    )
    assert extra is not None
    with pytest.raises(ActivityRateLimitError) as rate_exc:
        activity.undo(extra["id"])
    assert rate_exc.value.code == "rate_limited"
    assert rate_exc.value.status_code == 429
    entries = {item["id"]: item for item in activity.list(limit=50)[0]}
    assert entries[extra["id"]]["undo_state"] == "available"


# ----------------------------------------------------------------------
# Progressive trust
# ----------------------------------------------------------------------


def test_trust_eligibility_rules(authed_client) -> None:
    registry = authed_client.app.state.tool_registry
    eligible = {
        "create_task",
        "create_reminder",
    }
    for name in (
        "create_task",
        "create_reminder",
        "cancel_reminder",
        "delete_processed_document",
        "web_search",
        "read_webpage",
        "web_research",
        "summarize_document_external",
        "google_calendar_create_event",
        "google_tasks_create_task",
        "shell_command",
    ):
        definition = registry.raw_definition(name)
        assert definition is not None
        assert is_trust_eligible(definition.spec) is (name in eligible), name


def test_trust_offers_grants_auto_execution_and_revoke(authed_client) -> None:
    client = authed_client
    service = client.app.state.tools

    policy = client.get("/tools/policy").json()
    assert policy["trusted_tools"] == []
    assert policy["trust_offers"] == []
    assert policy["trust_threshold"] == 10

    # Not enough approvals yet
    early = client.post("/tools/trust", json={"tool_name": "create_task"})
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "trust_not_eligible"

    # Ineligible tools always fail even with a streak
    for _ in range(2):
        _seed_approval(client, "cancel_reminder")
    ineligible = client.post("/tools/trust", json={"tool_name": "cancel_reminder"})
    assert ineligible.status_code == 409
    assert ineligible.json()["error"]["code"] == "trust_not_eligible"

    for _ in range(10):
        _seed_approval(client, "create_task")
    policy = client.get("/tools/policy").json()
    assert policy["trust_offers"] == [
        {"tool_name": "create_task", "approvals_count": 10, "threshold": 10}
    ]
    assert service.auto_approves("create_task") is False

    granted = client.post("/tools/trust", json={"tool_name": "create_task"})
    assert granted.status_code == 200, granted.text
    assert "create_task" in granted.json()["trusted_tools"]
    assert granted.json()["trust_offers"] == []
    assert service.auto_approves("create_task") is True
    policy = client.get("/tools/policy").json()
    assert "create_task" in policy["trusted_tools"]

    # Trusted local tool runs without an approval request and is recorded
    result = asyncio.run(
        service.execute_chat_auto_approved("create_task", {"title": "Trusted task"})
    )
    assert result["result"]["task"]["title"] == "Trusted task"
    assert result["activity"]["summary"] == "Created task."
    assert client.get("/tasks").json()["total"] == 1

    # Google tools never auto-approve, even with a permissive policy
    class _PermissivePolicy:
        def auto_approves(self, tool_name: str) -> bool:
            return True

    permissive = ToolService(
        registry=client.app.state.tool_registry,
        repository=client.app.state.tool_approvals_repo,
        policy=_PermissivePolicy(),
        trust_repository=TrustRuleRepository(client.app.state.db),
    )
    assert permissive.auto_approves("google_calendar_create_event") is False
    assert permissive.auto_approves("google_tasks_create_task") is False
    try:
        asyncio.run(
            permissive.execute_chat_auto_approved(
                "google_calendar_create_event",
                {"summary": "Blocked", "start": "2031-01-01T09:00:00+05:30", "end": "2031-01-01T10:00:00+05:30"},
            )
        )
        raise AssertionError("Google auto-approval should be rejected.")
    except Exception as exc:
        assert getattr(exc, "code", None) == "tool_approval_required"

    revoked = client.delete("/tools/trust/create_task")
    assert revoked.status_code == 200
    assert revoked.json()["removed"] is True
    assert revoked.json()["trusted_tools"] == []
    assert service.auto_approves("create_task") is False


def test_trust_streak_resets_after_rejection(authed_client) -> None:
    client = authed_client
    base = datetime.now(timezone.utc)
    for index in range(6):
        _seed_approval(
            client,
            "create_reminder",
            decided_at=(base + timedelta(seconds=index)).isoformat(),
        )
    _seed_approval(
        client,
        "create_reminder",
        status="rejected",
        decided_at=(base + timedelta(seconds=10)).isoformat(),
    )
    for index in range(4):
        _seed_approval(
            client,
            "create_reminder",
            decided_at=(base + timedelta(seconds=20 + index)).isoformat(),
        )
    assert client.app.state.tools.auto_approves("create_reminder") is False
    repository = TrustRuleRepository(client.app.state.db)
    assert repository.approval_streak("create_reminder") == 4
    blocked = client.post("/tools/trust", json={"tool_name": "create_reminder"})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "trust_not_eligible"


# ----------------------------------------------------------------------
# Permissions summary
# ----------------------------------------------------------------------


def test_permissions_endpoint_is_safe_and_authenticated(tmp_path: Path) -> None:
    secret_llm = "gsk_permissions_secret_123456789"
    secret_tavily = "tvly_permissions_secret_987654"
    secret_telegram = "telegram_permissions_secret_555"
    settings = make_settings(
        tmp_path,
        llm_api_key=SecretStr(secret_llm),
        tavily_api_key=SecretStr(secret_tavily),
        telegram_bot_token=SecretStr(secret_telegram),
        telegram_chat_id="123456",
        voice_enabled=True,
        capture_gmail_enabled=True,
        capture_drive_enabled=False,
        google_enabled=False,
    )
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        assert client.get("/permissions").status_code == 401
        assert login(client).status_code == 200
        response = client.get("/permissions")
        assert response.status_code == 200
        text = response.text
        for secret in (secret_llm, secret_tavily, secret_telegram):
            assert secret not in text
        payload = response.json()
        assert payload["auth_configured"] is True
        assert payload["provider"]["configured"] is True
        assert payload["search"]["configured"] is True
        assert payload["search"]["providers"]["tavily"] is True
        assert payload["search"]["providers"]["exa"] is False
        assert isinstance(payload["search"]["order"], list)
        assert payload["google"]["enabled"] is False
        assert payload["google"]["configured"] is False
        assert payload["google"]["connected"] is False
        assert payload["telegram"]["configured"] is True
        assert payload["voice"]["enabled"] is True
        assert isinstance(payload["voice"]["stt_configured"], bool)
        assert payload["voice"]["tts_configured"] is True
        assert payload["capture"] == {
            "gmail_enabled": True,
            "drive_enabled": False,
        }
        assert payload["drive_delete_enabled"] is False


# ----------------------------------------------------------------------
# Why-this-answer message context
# ----------------------------------------------------------------------


def test_message_context_is_bounded_and_private(authed_client) -> None:
    client = authed_client
    conversation_id = client.post(
        "/conversations", json={"title": "Context chat"}
    ).json()["conversation"]["id"]

    # Private memory content should never be copied into context
    client.post(
        "/memories",
        json={
            "category": "user_preference",
            "content": "Ultra private memory body text",
            "subject": "writing style",
        },
    )

    response = client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "Synthetic private question body", "stream": False},
    )
    assert response.status_code == 200, response.text
    assistant = response.json()["assistant_message"]
    assert assistant["status"] == "complete"
    assert isinstance(assistant["context"], dict)

    context_response = client.get(
        f"/conversations/{conversation_id}/messages/{assistant['id']}/context"
    )
    assert context_response.status_code == 200
    context = context_response.json()["context"]
    assert context["route"]["mode"] in {"auto", "chat"}
    assert context["route"]["task_category"]
    assert context["model"]["model_key"]
    assert context["model"]["provider_id"]
    assert isinstance(context["style_notes"], dict)
    assert isinstance(context["memories"], list)
    assert isinstance(context["sources"], list)
    assert isinstance(context["tools"], list)
    for item in context["memories"]:
        assert set(item) == {"id", "category", "subject"}
    serialized = json.dumps(context)
    assert "Ultra private memory body text" not in serialized
    assert "Synthetic private question body" not in serialized
    assert "Hello world" not in serialized
    assert len(serialized) < 4000

    # Message lookup is scoped to its conversation
    other_id = client.post(
        "/conversations", json={"title": "Other chat"}
    ).json()["conversation"]["id"]
    wrong = client.get(
        f"/conversations/{other_id}/messages/{assistant['id']}/context"
    )
    assert wrong.status_code == 404
    assert wrong.json()["error"]["code"] == "message_not_found"
    missing_conv = client.get(
        f"/conversations/does-not-exist/messages/{assistant['id']}/context"
    )
    assert missing_conv.status_code == 404
    assert missing_conv.json()["error"]["code"] == "conversation_not_found"

    anonymous = TestClient(client.app)
    assert (
        anonymous.get(
            f"/conversations/{conversation_id}/messages/{assistant['id']}/context"
        ).status_code
        == 401
    )
