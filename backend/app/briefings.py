"""Proactive briefings for task deadlines and upcoming calendar events."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from starlette.concurrency import run_in_threadpool

from backend.app.google.errors import GoogleError
from backend.app.productivity import parse_aware_datetime
from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")

_MANUAL_REFRESH_COOLDOWN_SECONDS = 30


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _public(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "kind": row.get("kind"),
        "ref_id": row.get("ref_id"),
        "title": row.get("title"),
        "body": row.get("body"),
        "due_at": row.get("due_at"),
        "deliver_at": row.get("deliver_at"),
        "status": row.get("status"),
        "created_at": row.get("created_at"),
        "delivered_at": row.get("delivered_at"),
    }


class BriefingRepository:
    """Persistence for pending/delivered briefings."""

    def __init__(self, database: Any) -> None:
        self.database = database

    def insert_pending(
        self,
        *,
        kind: str,
        ref_id: str,
        title: str,
        body: str,
        due_at: str,
        deliver_at: str,
    ) -> tuple[dict[str, Any], bool]:
        briefing_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO briefings
                        (id, kind, ref_id, title, body, due_at, deliver_at,
                         status, created_at, delivered_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL)
                    ON CONFLICT(kind, ref_id, due_at) DO NOTHING
                    """,
                    (
                        briefing_id,
                        kind,
                        ref_id,
                        title,
                        body,
                        due_at,
                        deliver_at,
                        now,
                    ),
                )
                row = conn.execute(
                    """
                    SELECT * FROM briefings
                    WHERE kind = ? AND ref_id = ? AND due_at = ?
                    """,
                    (kind, ref_id, due_at),
                ).fetchone()
        created = cursor.rowcount > 0
        return (_public(dict(row)) if row is not None else {}), created

    def list(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.connect() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) AS count FROM briefings {where}",
                    params,
                ).fetchone()["count"]
            )
            rows = conn.execute(
                f"""
                SELECT * FROM briefings {where}
                ORDER BY deliver_at ASC, rowid ASC
                LIMIT ? OFFSET ?
                """,
                (*params, limit, offset),
            ).fetchall()
        return [_public(dict(row)) for row in rows], total

    def due_pending(self, *, now_iso: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM briefings
                WHERE status = 'pending' AND deliver_at <= ?
                ORDER BY deliver_at ASC, rowid ASC
                LIMIT ?
                """,
                (now_iso, limit),
            ).fetchall()
        return [_public(dict(row)) for row in rows]

    def mark_delivered(
        self, briefing_id: str, *, delivered_at: str
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE briefings
                    SET status = 'delivered', delivered_at = ?
                    WHERE id = ? AND status = 'pending'
                    """,
                    (delivered_at, briefing_id),
                )
                if cursor.rowcount == 0:
                    return None
                row = conn.execute(
                    "SELECT * FROM briefings WHERE id = ?", (briefing_id,)
                ).fetchone()
        return _public(dict(row)) if row is not None else None

    def dismiss(self, briefing_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE briefings
                    SET status = 'dismissed'
                    WHERE id = ? AND status = 'pending'
                    """,
                    (briefing_id,),
                )
                if cursor.rowcount == 0:
                    return None
                row = conn.execute(
                    "SELECT * FROM briefings WHERE id = ?", (briefing_id,)
                ).fetchone()
        return _public(dict(row)) if row is not None else None


class BriefingService:
    """Generates task-deadline and calendar briefings and delivers due ones."""

    def __init__(
        self,
        *,
        settings: Any,
        repository: BriefingRepository,
        productivity: Any,
        google_service: Any = None,
        notifier: Callable[[dict[str, Any]], None] | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.productivity = productivity
        self.google = google_service
        self.notifier = notifier
        self._now_fn = now_fn
        self._last_manual_refresh: float | None = None

    def _now(self) -> datetime:
        if self._now_fn is not None:
            return self._now_fn().astimezone(timezone.utc)
        return datetime.now(timezone.utc)

    def _tz(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.settings.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo("UTC")

    def _task_deliver_at(
        self, due_at: datetime, *, now: datetime
    ) -> tuple[str, str]:
        local_due = due_at.astimezone(self._tz())
        evening_hour = int(self.settings.briefing_evening_hour)
        day_before = (local_due.date() - timedelta(days=1))
        evening = datetime(
            day_before.year,
            day_before.month,
            day_before.day,
            evening_hour,
            0,
            tzinfo=self._tz(),
        )
        deliver_utc = evening.astimezone(timezone.utc)
        if deliver_utc <= now:
            deliver_utc = now
        return _utc_iso(deliver_utc), _utc_iso(due_at)

    def _generate_tasks(self, now: datetime) -> int:
        horizon = now + timedelta(hours=int(self.settings.briefing_horizon_hours))
        tasks, _total = self.productivity.repository.list_tasks(
            limit=1000, offset=0
        )
        created = 0
        for task in tasks:
            if task.get("status") not in {"open", "in_progress"}:
                continue
            due = _parse_iso(task.get("due_at"))
            if due is None or due <= now or due > horizon:
                continue
            deliver_at, due_iso = self._task_deliver_at(due, now=now)
            title = " ".join(str(task.get("title") or "").split())[:200]
            if not title:
                title = "Task deadline"
            body = f"Task deadline: {title}"
            _brief, was_created = self.repository.insert_pending(
                kind="task_deadline",
                ref_id=str(task.get("id") or ""),
                title=title,
                body=body,
                due_at=due_iso,
                deliver_at=deliver_at,
            )
            if was_created:
                created += 1
        return created

    def _generate_calendar(self, now: datetime) -> tuple[int, list[str]]:
        errors: list[str] = []
        if self.google is None or not self.google.is_available("calendar"):
            return 0, errors
        horizon = now + timedelta(hours=int(self.settings.briefing_horizon_hours))
        minutes = int(self.settings.briefing_calendar_minutes)
        try:
            result = self.google.calendar_list_events(
                time_min=_utc_iso(now),
                time_max=_utc_iso(horizon),
                max_results=50,
            )
        except GoogleError as exc:
            errors.append(getattr(exc, "code", "google_error"))
            return 0, errors
        created = 0
        for event in result.get("events") or []:
            if not isinstance(event, dict):
                continue
            if event.get("status") == "cancelled":
                continue
            start = event.get("start") if isinstance(event.get("start"), dict) else {}
            start_dt = _parse_iso(start.get("dateTime"))
            if start_dt is None or start_dt <= now or start_dt > horizon:
                continue
            ref_id = str(event.get("id") or "")
            if not ref_id:
                continue
            deliver_dt = start_dt - timedelta(minutes=minutes)
            if deliver_dt <= now:
                deliver_dt = now
            title = " ".join(str(event.get("summary") or "").split())[:200]
            if not title:
                title = "Calendar event"
            body = f"Upcoming calendar event at {_utc_iso(start_dt)}: {title}"
            _brief, was_created = self.repository.insert_pending(
                kind="calendar_event",
                ref_id=ref_id,
                title=title,
                body=body,
                due_at=_utc_iso(start_dt),
                deliver_at=_utc_iso(deliver_dt),
            )
            if was_created:
                created += 1
        return created, errors

    def deliver_due(self, now: datetime | None = None, *, limit: int = 50) -> list[dict[str, Any]]:
        now_utc = (now or self._now()).astimezone(timezone.utc)
        due = self.repository.due_pending(now_iso=_utc_iso(now_utc), limit=limit)
        delivered: list[dict[str, Any]] = []
        for briefing in due:
            if self.notifier is not None:
                try:
                    self.notifier(dict(briefing))
                except Exception as exc:
                    logger.error(
                        "briefing_notify_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
                    continue
            updated = self.repository.mark_delivered(
                str(briefing["id"]), delivered_at=_utc_iso(now_utc)
            )
            if updated is not None:
                delivered.append(updated)
        if delivered:
            logger.info(
                "briefings_delivered",
                extra={"fields": {"count": len(delivered)}},
            )
        return delivered

    def run_once(self, now: datetime | None = None) -> dict[str, Any]:
        now_utc = (now or self._now()).astimezone(timezone.utc)
        if not self.settings.briefing_enabled:
            return {
                "enabled": False,
                "generated_tasks": 0,
                "generated_calendar": 0,
                "delivered": 0,
                "errors": [],
            }
        generated_tasks = self._generate_tasks(now_utc)
        generated_calendar, errors = self._generate_calendar(now_utc)
        delivered = self.deliver_due(now_utc)
        return {
            "enabled": True,
            "generated_tasks": generated_tasks,
            "generated_calendar": generated_calendar,
            "delivered": len(delivered),
            "errors": errors,
        }

    def refresh(self, now: datetime | None = None) -> dict[str, Any]:
        """Manual refresh with a small cooldown to bound outbound calls."""
        current = time.monotonic()
        if (
            self._last_manual_refresh is not None
            and current - self._last_manual_refresh
            < _MANUAL_REFRESH_COOLDOWN_SECONDS
        ):
            raise BriefingRateLimitError()
        self._last_manual_refresh = current
        return self.run_once(now)

    def list_briefings(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        return self.repository.list(status=status, limit=limit, offset=offset)

    def dismiss(self, briefing_id: str) -> dict[str, Any] | None:
        return self.repository.dismiss(briefing_id)


class BriefingRateLimitError(Exception):
    """Raised when manual briefing refresh is requested too frequently."""


class BriefingScheduler:
    """Background scheduler that generates and delivers due briefings."""

    def __init__(
        self,
        service: BriefingService,
        *,
        interval_seconds: int = 15,
        enabled: bool = True,
    ) -> None:
        self.service = service
        self.interval_seconds = max(1, int(interval_seconds))
        self.enabled = enabled
        self._task: asyncio.Task[None] | None = None

    async def tick(self, now: datetime | None = None) -> dict[str, Any]:
        return await run_in_threadpool(self.service.run_once, now)

    async def start(self) -> None:
        if not self.enabled or self._task is not None:
            return
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.interval_seconds)
                try:
                    await self.tick()
                except Exception as exc:
                    logger.error(
                        "briefing_scheduler_failed",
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
