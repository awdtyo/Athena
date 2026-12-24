"""Validated task, reminder, scheduler and briefing services."""

from __future__ import annotations

import asyncio
import calendar
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from starlette.concurrency import run_in_threadpool

from backend.app.productivity_repository import (
    REMINDER_RECURRENCES,
    REMINDER_STATUSES,
    TASK_PRIORITIES,
    TASK_STATUSES,
    ProductivityRepository,
)
from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")


class ProductivityError(ValueError):
    """Base class for safe productivity validation/rule errors."""


class ProductivityValidationError(ProductivityError):
    """Raised when task or reminder input is invalid."""


class ProductivityNotFoundError(LookupError):
    """Raised when a task or reminder does not exist."""


class ProductivityRuleError(ProductivityError):
    """Raised when an operation conflicts with the current record state."""


def parse_aware_datetime(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str):
        raise ProductivityValidationError(f"{field_name} must be an ISO-8601 string.")
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 64:
        raise ProductivityValidationError(f"{field_name} must be an ISO-8601 string.")
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProductivityValidationError(
            f"{field_name} must be a valid ISO-8601 timestamp."
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ProductivityValidationError(
            f"{field_name} must include an explicit timezone offset."
        )
    return parsed.astimezone(timezone.utc)


def _normalize_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def validate_timezone(value: Any, *, default: str | None = None) -> str:
    candidate = default if value is None else value
    if not isinstance(candidate, str):
        raise ProductivityValidationError("timezone must be a valid IANA timezone.")
    cleaned = candidate.strip()
    if not cleaned:
        raise ProductivityValidationError("timezone must not be empty.")
    try:
        ZoneInfo(cleaned)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ProductivityValidationError(
            "timezone must be a valid IANA timezone."
        ) from exc
    return cleaned


class ProductivityService:
    """Task CRUD, reminder lifecycle, recurrence and briefing generation."""

    def __init__(
        self,
        repository: ProductivityRepository,
        *,
        default_timezone: str = "Asia/Kolkata",
    ) -> None:
        self.repository = repository
        self.default_timezone = validate_timezone(default_timezone)
        self.notifier: Callable[[dict[str, Any]], None] | None = None

    @staticmethod
    def _clean_text(
        value: Any,
        *,
        field_name: str,
        max_chars: int,
        required: bool = False,
        allow_empty: bool = True,
    ) -> str:
        if value is None:
            if required:
                raise ProductivityValidationError(f"{field_name} is required.")
            return "" if allow_empty else ""
        if not isinstance(value, str):
            raise ProductivityValidationError(f"{field_name} must be text.")
        cleaned = value.strip()
        if required and not cleaned:
            raise ProductivityValidationError(f"{field_name} must not be empty.")
        if len(cleaned) > max_chars:
            raise ProductivityValidationError(
                f"{field_name} must be {max_chars} characters or fewer."
            )
        return cleaned

    @staticmethod
    def _validate_choice(value: Any, choices: tuple[str, ...], field_name: str) -> str:
        if value not in choices:
            raise ProductivityValidationError(f"Unknown {field_name}.")
        return str(value)

    @staticmethod
    def _ensure_future(value: datetime, field_name: str) -> datetime:
        if value <= datetime.now(timezone.utc):
            raise ProductivityValidationError(
                f"{field_name} must be in the future."
            )
        return value

    @classmethod
    def _clean_due_at(cls, value: Any) -> str | None:
        if value is None:
            return None
        parsed = parse_aware_datetime(value, "due_at")
        cls._ensure_future(parsed, "due_at")
        return _normalize_utc(parsed)

    def create_task(
        self,
        *,
        title: str,
        description: str = "",
        priority: str = "medium",
        due_at: str | None = None,
        source: str = "user",
    ) -> dict[str, Any]:
        return self.repository.create_task(
            title=self._clean_text(
                title, field_name="title", max_chars=200, required=True
            ),
            description=self._clean_text(
                description, field_name="description", max_chars=4000
            ),
            priority=self._validate_choice(priority, TASK_PRIORITIES, "task priority"),
            due_at=self._clean_due_at(due_at),
            source=self._clean_text(
                source or "user", field_name="source", max_chars=40, required=True
            ),
        )

    def get_task(self, task_id: str) -> dict[str, Any]:
        task = self.repository.get_task(task_id)
        if task is None:
            raise ProductivityNotFoundError(task_id)
        return task

    def list_tasks(
        self,
        *,
        query: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        cleaned_query: str | None = None
        if query is not None and query.strip():
            cleaned_query = query.strip()
            if len(cleaned_query) > 200:
                raise ProductivityValidationError(
                    "query must be 200 characters or fewer."
                )
        clean_status = (
            self._validate_choice(status, TASK_STATUSES, "task status")
            if status
            else None
        )
        clean_priority = (
            self._validate_choice(priority, TASK_PRIORITIES, "task priority")
            if priority
            else None
        )
        return self.repository.list_tasks(
            query=cleaned_query,
            status=clean_status,
            priority=clean_priority,
            limit=limit,
            offset=offset,
        )

    def update_task(self, task_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        current = self.get_task(task_id)
        if current["status"] == "archived" and changes:
            raise ProductivityRuleError("Archived tasks cannot be updated.")
        now = utc_now_iso()
        updates: dict[str, Any] = {}
        if "title" in changes and changes["title"] is not None:
            updates["title"] = self._clean_text(
                changes["title"], field_name="title", max_chars=200, required=True
            )
        if "description" in changes and changes["description"] is not None:
            updates["description"] = self._clean_text(
                changes["description"], field_name="description", max_chars=4000
            )
        if "priority" in changes and changes["priority"] is not None:
            updates["priority"] = self._validate_choice(
                changes["priority"], TASK_PRIORITIES, "task priority"
            )
        if "due_at" in changes:
            updates["due_at"] = self._clean_due_at(changes["due_at"])
        if "status" in changes and changes["status"] is not None:
            status = self._validate_choice(
                changes["status"], TASK_STATUSES, "task status"
            )
            updates["status"] = status
            if status == "done":
                updates["completed_at"] = (
                    current.get("completed_at") or now
                    if current["status"] == "done"
                    else now
                )
            else:
                updates["completed_at"] = None
            if status == "archived":
                updates["archived_at"] = (
                    current.get("archived_at")
                    if current["status"] == "archived"
                    else now
                )
            elif current["status"] == "archived":
                raise ProductivityRuleError("Archived tasks cannot be restored.")
        if updates:
            updates["updated_at"] = now
        updated = self.repository.update_task(task_id, updates)
        if updated is None:
            raise ProductivityNotFoundError(task_id)
        return updated

    def complete_task(self, task_id: str) -> dict[str, Any]:
        current = self.get_task(task_id)
        if current["status"] == "archived":
            raise ProductivityRuleError("Archived tasks cannot be completed.")
        if current["status"] == "done":
            return current
        now = utc_now_iso()
        updated = self.repository.update_task(
            task_id,
            {"status": "done", "completed_at": now, "updated_at": now},
        )
        if updated is None:
            raise ProductivityNotFoundError(task_id)
        return updated

    def archive_task(self, task_id: str) -> dict[str, Any]:
        current = self.get_task(task_id)
        if current["status"] == "archived":
            return current
        now = utc_now_iso()
        updated = self.repository.update_task(
            task_id, {"status": "archived", "archived_at": now, "updated_at": now}
        )
        if updated is None:
            raise ProductivityNotFoundError(task_id)
        return updated

    def create_reminder(
        self,
        *,
        title: str,
        note: str = "",
        remind_at: str,
        timezone_name: str | None = None,
        recurrence: str = "none",
        task_id: str | None = None,
        source: str = "user",
    ) -> dict[str, Any]:
        clean_title = self._clean_text(
            title, field_name="title", max_chars=200, required=True
        )
        clean_note = self._clean_text(note, field_name="note", max_chars=2000)
        remind_dt = self._ensure_future(
            parse_aware_datetime(remind_at, "remind_at"), "remind_at"
        )
        remind_utc = _normalize_utc(remind_dt)
        clean_timezone = validate_timezone(
            timezone_name, default=self.default_timezone
        )
        clean_recurrence = self._validate_choice(
            recurrence, REMINDER_RECURRENCES, "reminder recurrence"
        )
        if task_id is not None:
            if not isinstance(task_id, str) or not task_id.strip():
                raise ProductivityValidationError("task_id must be a task identifier.")
            task_id = task_id.strip()
            self.get_task(task_id)
        try:
            return self.repository.create_reminder(
                title=clean_title,
                note=clean_note,
                remind_at=remind_utc,
                timezone=clean_timezone,
                recurrence=clean_recurrence,
                task_id=task_id,
                source=self._clean_text(
                    source or "user",
                    field_name="source",
                    max_chars=40,
                    required=True,
                ),
            )
        except LookupError as exc:
            raise ProductivityNotFoundError(task_id or "") from exc

    def get_reminder(self, reminder_id: str) -> dict[str, Any]:
        reminder = self.repository.get_reminder(reminder_id)
        if reminder is None:
            raise ProductivityNotFoundError(reminder_id)
        return reminder

    def list_reminders(
        self,
        *,
        status: str | None = None,
        upcoming_before: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clean_status = (
            self._validate_choice(status, REMINDER_STATUSES, "reminder status")
            if status
            else None
        )
        clean_before = None
        if upcoming_before:
            clean_before = _normalize_utc(
                parse_aware_datetime(upcoming_before, "upcoming_before")
            )
        return self.repository.list_reminders(
            status=clean_status,
            upcoming_before=clean_before,
            limit=limit,
            offset=offset,
        )

    def cancel_reminder(self, reminder_id: str) -> dict[str, Any]:
        current = self.get_reminder(reminder_id)
        if current["status"] == "cancelled":
            return current
        if current["status"] != "pending":
            raise ProductivityRuleError("Delivered reminders cannot be cancelled.")
        updated = self.repository.cancel_reminder(
            reminder_id, cancelled_at=utc_now_iso()
        )
        if updated is None:
            raise ProductivityNotFoundError(reminder_id)
        return updated

    def _next_recurrence(self, reminder: dict[str, Any], now: datetime) -> str:
        tz = ZoneInfo(reminder["timezone"])
        current_utc = parse_aware_datetime(reminder["remind_at"], "remind_at")
        local = current_utc.astimezone(tz)
        hour, minute = local.hour, local.minute
        second, microsecond = local.second, local.microsecond
        anchor_day = local.day
        candidate = local
        recurrence = reminder["recurrence"]
        for _ in range(10000):
            if recurrence == "daily":
                candidate_date = candidate.date() + timedelta(days=1)
                year, month, day = (
                    candidate_date.year,
                    candidate_date.month,
                    candidate_date.day,
                )
            elif recurrence == "weekly":
                candidate_date = candidate.date() + timedelta(days=7)
                year, month, day = (
                    candidate_date.year,
                    candidate_date.month,
                    candidate_date.day,
                )
            elif recurrence == "monthly":
                month_index = candidate.month
                year = candidate.year + (1 if month_index == 12 else 0)
                month = 1 if month_index == 12 else month_index + 1
                day = min(anchor_day, calendar.monthrange(year, month)[1])
            else:  # pragma: no cover - guarded by schema/service validation
                raise ProductivityValidationError("Unknown reminder recurrence.")
            candidate = datetime(
                year, month, day, hour, minute, second, microsecond, tzinfo=tz
            )
            candidate_utc = candidate.astimezone(timezone.utc)
            if candidate_utc > now:
                return _normalize_utc(candidate_utc)
        raise ProductivityRuleError("Could not compute the next reminder occurrence.")

    def run_due(
        self, now: datetime | None = None
    ) -> list[dict[str, Any]]:
        """Deliver due reminders once and advance recurring schedules safely."""
        now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        deliveries = self.repository.run_due_reminders(
            now_iso=_normalize_utc(now_utc),
            next_occurrence=lambda reminder: self._next_recurrence(
                reminder, now_utc
            ),
        )
        if deliveries:
            logger.info(
                "reminders_delivered",
                extra={"fields": {"count": len(deliveries)}},
            )
            notifier = self.notifier
            if notifier is not None:
                for delivery in deliveries:
                    try:
                        notifier(dict(delivery))
                    except Exception as exc:
                        logger.error(
                            "reminder_notify_failed",
                            extra={"fields": {"error_type": type(exc).__name__}},
                        )
        return deliveries

    def briefing(
        self,
        briefing_type: str,
        *,
        timezone_name: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if briefing_type not in {"daily", "weekly"}:
            raise ProductivityValidationError("Unknown briefing type.")
        tz_name = validate_timezone(timezone_name, default=self.default_timezone)
        tz = ZoneInfo(tz_name)
        now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        local_now = now_utc.astimezone(tz)
        if briefing_type == "daily":
            local_start = local_now.replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            local_end = local_start + timedelta(days=1)
        else:
            start_date = local_now.date() - timedelta(days=local_now.weekday())
            local_start = datetime(
                start_date.year,
                start_date.month,
                start_date.day,
                tzinfo=tz,
            )
            local_end = local_start + timedelta(days=7)
        period_start = local_start.astimezone(timezone.utc)
        period_end = local_end.astimezone(timezone.utc)

        tasks, _ = self.repository.list_tasks(limit=1000, offset=0)
        reminders, _ = self.repository.list_reminders(limit=1000, offset=0)

        def task_due(task: dict[str, Any]) -> datetime | None:
            if not task.get("due_at"):
                return None
            try:
                return parse_aware_datetime(task["due_at"], "due_at")
            except ProductivityValidationError:
                return None

        active_statuses = {"open", "in_progress"}
        active_tasks = [task for task in tasks if task["status"] in active_statuses]
        overdue_tasks = sorted(
            [
                task
                for task in active_tasks
                if (due := task_due(task)) is not None and due < now_utc
            ],
            key=lambda item: item.get("due_at") or "",
        )
        tasks_due = sorted(
            [
                task
                for task in active_tasks
                if (due := task_due(task)) is not None
                and period_start <= due < period_end
            ],
            key=lambda item: item.get("due_at") or "",
        )
        tasks_completed = sorted(
            [
                task
                for task in tasks
                if task["status"] == "done"
                and task.get("completed_at")
                and period_start
                <= parse_aware_datetime(task["completed_at"], "completed_at")
                < period_end
            ],
            key=lambda item: item.get("completed_at") or "",
            reverse=True,
        )
        unscheduled_tasks = [
            task for task in active_tasks if task_due(task) is None
        ]

        pending_reminders = [
            reminder for reminder in reminders if reminder["status"] == "pending"
        ]
        overdue_reminders = sorted(
            [
                reminder
                for reminder in pending_reminders
                if parse_aware_datetime(reminder["remind_at"], "remind_at")
                < now_utc
            ],
            key=lambda item: item["remind_at"],
        )
        upcoming_reminders = sorted(
            [
                reminder
                for reminder in pending_reminders
                if period_start
                <= parse_aware_datetime(reminder["remind_at"], "remind_at")
                < period_end
            ],
            key=lambda item: item["remind_at"],
        )

        label = "Daily" if briefing_type == "daily" else "Weekly"
        summary = (
            f"{label} briefing for {local_now.date().isoformat()} ({tz_name}): "
            f"{len(overdue_tasks)} overdue task(s), "
            f"{len(tasks_due)} due this {('day' if briefing_type == 'daily' else 'week')}, "
            f"{len(tasks_completed)} completed, "
            f"{len(upcoming_reminders)} upcoming reminder(s), "
            f"{len(overdue_reminders)} overdue reminder(s)."
        )
        return {
            "briefing_type": briefing_type,
            "timezone": tz_name,
            "period_start": _normalize_utc(period_start),
            "period_end": _normalize_utc(period_end),
            "generated_at": _normalize_utc(now_utc),
            "summary": summary,
            "counts": {
                "active_tasks": len(active_tasks),
                "due_in_period": len(tasks_due),
                "overdue_tasks": len(overdue_tasks),
                "completed_in_period": len(tasks_completed),
                "unscheduled_tasks": len(unscheduled_tasks),
                "upcoming_reminders": len(upcoming_reminders),
                "overdue_reminders": len(overdue_reminders),
            },
            "overdue_tasks": overdue_tasks,
            "tasks_due": tasks_due,
            "tasks_completed": tasks_completed,
            "upcoming_reminders": upcoming_reminders,
            "overdue_reminders": overdue_reminders,
        }


class ReminderScheduler:
    """Background scheduler that survives restarts and avoids duplicate runs."""

    def __init__(
        self,
        service: ProductivityService,
        *,
        interval_seconds: int = 15,
        enabled: bool = True,
    ) -> None:
        self.service = service
        self.interval_seconds = max(1, int(interval_seconds))
        self.enabled = enabled
        self._task: asyncio.Task[None] | None = None

    async def tick(self, now: datetime | None = None) -> list[dict[str, Any]]:
        return await run_in_threadpool(self.service.run_due, now)

    async def start(self) -> None:
        if not self.enabled or self._task is not None:
            return
        try:
            await self.tick()
        except Exception as exc:
            logger.error(
                "scheduler_startup_tick_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.interval_seconds)
                try:
                    await self.tick()
                except Exception as exc:
                    logger.error(
                        "scheduler_tick_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
        except asyncio.CancelledError:
            return

    async def stop(self) -> None:
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
