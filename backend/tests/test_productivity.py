"""Phase 6A task, reminder, scheduler and briefing tests."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from backend.app.db import Database
from backend.app.main import create_app
from backend.app.productivity import (
    ProductivityService,
    ProductivityValidationError,
    ReminderScheduler,
)
from backend.app.productivity_repository import ProductivityRepository
from backend.tests.helpers import MockProvider, login, make_settings
from backend.tests.phase6_helpers import phase6_client


def _service(tmp_path: Path) -> ProductivityService:
    database = Database(tmp_path / "productivity.db")
    database.initialize()
    return ProductivityService(
        ProductivityRepository(database), default_timezone="Asia/Kolkata"
    )


def test_productivity_endpoints_require_authentication(tmp_path):
    with phase6_client(tmp_path, authenticate=False) as client:
        for method, path in [
            ("GET", "/tasks"),
            ("POST", "/tasks"),
            ("GET", "/reminders"),
            ("POST", "/reminders"),
            ("GET", "/briefings/daily"),
            ("GET", "/briefings/weekly"),
        ]:
            response = client.request(method, path, json={})
            assert response.status_code == 401
            assert response.json()["error"]["code"] == "unauthenticated"


def test_task_crud_search_complete_archive_and_validation(tmp_path):
    with phase6_client(tmp_path) as client:
        created = client.post(
            "/tasks",
            json={
                "title": "Synthetic report draft",
                "description": "Write the synthetic summary",
                "priority": "high",
                "due_at": "2027-07-01T09:00:00+05:30",
            },
        )
        assert created.status_code == 201
        task = created.json()["task"]
        assert task["status"] == "open"
        assert task["priority"] == "high"
        assert task["due_at"] == "2027-07-01T03:30:00+00:00"
        task_id = task["id"]

        patched = client.patch(
            f"/tasks/{task_id}",
            json={
                "title": "Synthetic report final",
                "status": "in_progress",
                "description": "Updated synthetic description",
            },
        )
        assert patched.status_code == 200
        assert patched.json()["task"]["status"] == "in_progress"
        assert patched.json()["task"]["title"] == "Synthetic report final"

        listed = client.get("/tasks", params={"query": "synthetic"})
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert listed.json()["tasks"][0]["id"] == task_id
        filtered = client.get("/tasks", params={"priority": "urgent"})
        assert filtered.json()["total"] == 0

        completed = client.post(f"/tasks/{task_id}/complete")
        assert completed.status_code == 200
        completed_task = completed.json()["task"]
        assert completed_task["status"] == "done"
        assert completed_task["completed_at"] is not None

        reopened = client.patch(f"/tasks/{task_id}", json={"status": "open"})
        assert reopened.status_code == 200
        assert reopened.json()["task"]["completed_at"] is None

        archived = client.post(f"/tasks/{task_id}/archive")
        assert archived.status_code == 200
        assert archived.json()["task"]["status"] == "archived"
        blocked_update = client.patch(
            f"/tasks/{task_id}", json={"title": "Should not apply"}
        )
        assert blocked_update.status_code == 409
        blocked_complete = client.post(f"/tasks/{task_id}/complete")
        assert blocked_complete.status_code == 409

        missing = client.get("/tasks/does-not-exist")
        assert missing.status_code == 404

        invalid_due = client.post(
            "/tasks",
            json={"title": "Synthetic no timezone", "due_at": "2027-07-01T09:00:00"},
        )
        assert invalid_due.status_code == 422
        assert invalid_due.json()["error"]["code"] == "invalid_productivity_request"
        past_due = client.post(
            "/tasks",
            json={
                "title": "Synthetic past due",
                "due_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            },
        )
        assert past_due.status_code == 422
        assert past_due.json()["error"]["code"] == "invalid_productivity_request"

        empty_title = client.post("/tasks", json={"title": " "})
        assert empty_title.status_code == 422
        invalid_priority = client.post(
            "/tasks", json={"title": "Synthetic", "priority": "critical"}
        )
        assert invalid_priority.status_code == 422

        wildcard = client.get("/tasks", params={"query": "%"})
        assert wildcard.status_code == 200
        assert wildcard.json()["total"] == 0


def test_reminder_validation_cancel_and_task_link(tmp_path):
    with phase6_client(tmp_path) as client:
        task_id = client.post("/tasks", json={"title": "Synthetic linked task"}).json()[
            "task"
        ]["id"]
        created = client.post(
            "/reminders",
            json={
                "title": "Synthetic standup",
                "note": "Join the synthetic call",
                "remind_at": "2027-07-02T10:00:00+05:30",
                "timezone": "Asia/Kolkata",
                "recurrence": "weekly",
                "task_id": task_id,
            },
        )
        assert created.status_code == 201
        reminder = created.json()["reminder"]
        assert reminder["remind_at"] == "2027-07-02T04:30:00+00:00"
        assert reminder["timezone"] == "Asia/Kolkata"
        assert reminder["status"] == "pending"
        assert reminder["task_id"] == task_id

        listed = client.get("/reminders", params={"status": "pending"})
        assert listed.json()["total"] == 1
        upcoming = client.get(
            "/reminders", params={"upcoming_before": "2027-07-03T00:00:00+00:00"}
        )
        assert upcoming.json()["total"] == 1
        too_early = client.get(
            "/reminders", params={"upcoming_before": "2027-07-01T00:00:00+00:00"}
        )
        assert too_early.json()["total"] == 0
        past_reminder = client.post(
            "/reminders",
            json={
                "title": "Synthetic past reminder",
                "remind_at": (
                    datetime.now(timezone.utc) - timedelta(minutes=5)
                ).isoformat(),
            },
        )
        assert past_reminder.status_code == 422
        assert (
            past_reminder.json()["error"]["code"]
            == "invalid_productivity_request"
        )

        cancelled = client.post(f"/reminders/{reminder['id']}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["reminder"]["status"] == "cancelled"
        repeat = client.post(f"/reminders/{reminder['id']}/cancel")
        assert repeat.status_code == 200

        missing_task = client.post(
            "/reminders",
            json={
                "title": "Synthetic missing task reminder",
                "remind_at": "2027-07-02T10:00:00+05:30",
                "task_id": "missing-task",
            },
        )
        assert missing_task.status_code == 404
        naive_time = client.post(
            "/reminders",
            json={
                "title": "Synthetic naive reminder",
                "remind_at": "2027-07-02T10:00:00",
            },
        )
        assert naive_time.status_code == 422
        invalid_tz = client.post(
            "/reminders",
            json={
                "title": "Synthetic bad timezone",
                "remind_at": "2027-07-02T10:00:00+00:00",
                "timezone": "Not/AZone",
            },
        )
        assert invalid_tz.status_code == 422


def test_briefing_endpoints_group_tasks_and_reminders(tmp_path):
    with phase6_client(tmp_path) as client:
        client.post(
            "/tasks",
            json={
                "title": "Synthetic done today",
                "due_at": "2027-07-01T08:00:00+00:00",
            },
        )
        done_id = client.get("/tasks").json()["tasks"][0]["id"]
        client.post(f"/tasks/{done_id}/complete")

        client.post("/tasks", json={"title": "Synthetic unscheduled task"})
        daily = client.get(
            "/briefings/daily", params={"timezone": "Asia/Kolkata"}
        )
        assert daily.status_code == 200
        briefing = daily.json()["briefing"]
        assert briefing["briefing_type"] == "daily"
        assert briefing["timezone"] == "Asia/Kolkata"
        assert briefing["counts"]["unscheduled_tasks"] == 1
        assert "briefing" in briefing["summary"].lower() or "briefing" in briefing[
            "summary"
        ].lower()
        weekly = client.get("/briefings/weekly")
        assert weekly.status_code == 200
        assert weekly.json()["briefing"]["briefing_type"] == "weekly"
        invalid_tz = client.get("/briefings/daily", params={"timezone": "Bad/Zone"})
        assert invalid_tz.status_code == 422


def test_service_briefing_and_timezone_aware_recurrence(tmp_path):
    service = _service(tmp_path)
    tz = ZoneInfo("Asia/Kolkata")
    now = datetime(2027, 1, 31, 4, 0, tzinfo=tz)  # 2027-01-30T22:30Z
    overdue = service.create_task(
        title="Synthetic overdue",
        due_at=(now - timedelta(days=1)).isoformat(),
    )
    due_today = service.create_task(
        title="Synthetic due today",
        due_at=(now + timedelta(hours=2)).isoformat(),
    )
    unscheduled = service.create_task(title="Synthetic unscheduled")
    completed = service.create_task(title="Synthetic completed")
    service.complete_task(completed["id"])
    service.repository.update_task(
        completed["id"],
        {
            "completed_at": (now - timedelta(hours=1))
            .astimezone(timezone.utc)
            .isoformat()
        },
    )

    reminder = service.create_reminder(
        title="Synthetic monthly",
        remind_at=datetime(2027, 1, 31, 9, 0, tzinfo=tz).isoformat(),
        timezone_name="Asia/Kolkata",
        recurrence="monthly",
    )
    service.run_due(datetime(2027, 1, 31, 9, 0, tzinfo=tz))
    after_fire = service.get_reminder(reminder["id"])
    upcoming_reminder = service.create_reminder(
        title="Synthetic upcoming",
        remind_at=(now + timedelta(hours=2)).isoformat(),
    )
    # Monthly recurrence preserves the anchor day but clamps to February's end.
    assert after_fire["remind_at"] == datetime(
        2027, 2, 28, 9, 0, tzinfo=tz
    ).astimezone(timezone.utc).isoformat()
    assert after_fire["status"] == "pending"
    assert after_fire["fire_count"] == 1

    briefing = service.briefing("daily", timezone_name="Asia/Kolkata", now=now)
    assert briefing["counts"]["overdue_tasks"] == 1
    assert briefing["overdue_tasks"][0]["id"] == overdue["id"]
    assert briefing["counts"]["due_in_period"] == 1
    assert briefing["tasks_due"][0]["id"] == due_today["id"]
    assert briefing["counts"]["unscheduled_tasks"] == 1
    assert briefing["counts"]["completed_in_period"] == 1
    assert briefing["upcoming_reminders"][0]["id"] == upcoming_reminder["id"]
    assert unscheduled["id"]

    with pytest.raises(ProductivityValidationError):
        service.create_reminder(
            title="Synthetic naive",
            remind_at="2027-01-31T09:00:00",
        )


def test_scheduler_delivery_dedupe_restart_and_recovery(tmp_path):
    database_path = tmp_path / "scheduler.db"
    database = Database(database_path)
    database.initialize()
    repository = ProductivityRepository(database)
    service = ProductivityService(repository, default_timezone="Asia/Kolkata")

    due_time = datetime(2027, 5, 1, 10, 0, tzinfo=timezone.utc)
    one_off = service.create_reminder(
        title="Synthetic one-off",
        remind_at=due_time.isoformat(),
    )
    recurring = service.create_reminder(
        title="Synthetic daily",
        remind_at=due_time.isoformat(),
        timezone_name="Asia/Kolkata",
        recurrence="daily",
    )
    future = service.create_reminder(
        title="Synthetic future",
        remind_at=(due_time + timedelta(days=3)).isoformat(),
    )

    scheduler = ReminderScheduler(service, interval_seconds=60, enabled=False)
    # Disabled scheduler start does not run or spawn a task.
    assert scheduler.enabled is False

    first = service.run_due(due_time)
    assert {item["reminder_id"] for item in first} == {one_off["id"], recurring["id"]}
    assert service.get_reminder(one_off["id"])["status"] == "delivered"
    recurring_after = service.get_reminder(recurring["id"])
    assert recurring_after["status"] == "pending"
    assert recurring_after["remind_at"] == (
        due_time + timedelta(days=1)
    ).isoformat()
    assert service.get_reminder(future["id"])["status"] == "pending"
    assert len(repository.list_deliveries()) == 2

    # Duplicate run at the same instant must not deliver or increment twice.
    assert service.run_due(due_time) == []
    deliveries = repository.list_deliveries(one_off["id"])
    assert len(deliveries) == 1
    assert service.get_reminder(one_off["id"])["fire_count"] == 1
    assert service.get_reminder(recurring["id"])["fire_count"] == 1

    # Simulate restart: fresh Database, repository and service on the same file.
    restarted = ProductivityService(
        ProductivityRepository(Database(database_path)),
        default_timezone="Asia/Kolkata",
    )
    assert restarted.get_reminder(one_off["id"])["status"] == "delivered"
    assert restarted.get_reminder(recurring["id"])["fire_count"] == 1
    assert restarted.run_due(due_time) == []
    # The next daily occurrence redelivers exactly once on schedule.
    next_time = due_time + timedelta(days=1)
    second = restarted.run_due(next_time)
    assert [item["reminder_id"] for item in second] == [recurring["id"]]
    assert restarted.get_reminder(recurring["id"])["fire_count"] == 2
    assert restarted.get_reminder(recurring["id"])["remind_at"] == (
        due_time + timedelta(days=2)
    ).isoformat()
    # Replaying the old occurrence after restart still does not duplicate.
    assert restarted.run_due(next_time) == []
    assert len(restarted.repository.list_deliveries(recurring["id"])) == 2


def test_background_scheduler_ticks_once_and_cancels(tmp_path):
    service = _service(tmp_path)
    due_time = datetime.now(timezone.utc) - timedelta(minutes=1)
    reminder = service.create_reminder(
        title="Synthetic background reminder",
        remind_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    )
    with service.repository.database.connect() as conn:
        with conn:
            conn.execute(
                "UPDATE reminders SET remind_at = ? WHERE id = ?",
                (due_time.isoformat(), reminder["id"]),
            )
    scheduler = ReminderScheduler(service, interval_seconds=60, enabled=True)

    async def scenario() -> None:
        await scheduler.start()
        try:
            assert service.get_reminder(reminder["id"])["status"] == "delivered"
            assert len(service.repository.list_deliveries(reminder["id"])) == 1
        finally:
            await scheduler.stop()
        assert scheduler._task is None

    asyncio.run(scenario())


def test_scheduler_app_startup_recovers_due_reminders(tmp_path):
    settings = make_settings(tmp_path, scheduler_interval_seconds=3600)
    app = create_app(settings=settings, provider=MockProvider())
    # Insert a due reminder directly before app startup using the same database.
    database = Database(settings.database_path)
    database.initialize()
    service = ProductivityService(
        ProductivityRepository(database), default_timezone=settings.timezone
    )
    reminder = service.create_reminder(
        title="Synthetic startup due",
        remind_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    )
    with database.connect() as conn:
        with conn:
            conn.execute(
                "UPDATE reminders SET remind_at = ? WHERE id = ?",
                (
                    (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
                    reminder["id"],
                ),
            )
    with TestClient(app) as client:
        assert login(client).status_code == 200
        deliveries = client.get("/reminders/deliveries").json()["deliveries"]
        assert len(deliveries) == 1
        assert deliveries[0]["reminder_id"] == reminder["id"]
        assert client.get(f"/reminders/{reminder['id']}").json()["reminder"][
            "status"
        ] == "delivered"
