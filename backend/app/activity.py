"""Activity log with bounded undo for Athena-initiated mutations.

The public activity payload only carries generic, content-free summaries.
Undo snapshots (which may contain previous local record content) live in the
private ``undo_data_json`` column and are never returned, logged or audited.
"""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4

from backend.app.db import Database
from backend.app.style_notes import save_style_notes

logger = logging.getLogger("athena")

_TASK_SNAPSHOT_FIELDS = (
    "title",
    "description",
    "status",
    "priority",
    "due_at",
    "completed_at",
    "archived_at",
)

_MEMORY_SNAPSHOT_FIELDS = (
    "id",
    "category",
    "content",
    "subject",
    "source",
    "source_ref",
    "confidence",
    "status",
    "supersedes_id",
    "superseded_by",
    "conversation_id",
    "space_id",
    "created_at",
)

_GOOGLE_UNDO_LIMIT = 5
_GOOGLE_UNDO_WINDOW_SECONDS = 60.0


class ActivityNotFoundError(LookupError):
    """Raised when an activity entry does not exist."""


class ActivityUndoError(Exception):
    """Raised when an activity entry cannot be undone."""

    def __init__(
        self,
        code: str,
        status_code: int = 409,
        message: str = "This action cannot be undone.",
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message
        self.headers = headers or {}


class ActivityRateLimitError(ActivityUndoError):
    """Raised when outbound undo actions are attempted too frequently."""

    def __init__(self) -> None:
        super().__init__(
            "rate_limited",
            429,
            "Too many undo requests. Try again shortly.",
            headers={"Retry-After": "60"},
        )


def _task_snapshot(task: dict[str, Any]) -> dict[str, Any]:
    snapshot = {"id": task.get("id")}
    for field in _TASK_SNAPSHOT_FIELDS:
        snapshot[field] = task.get(field)
    return snapshot


def _memory_snapshot(memory: dict[str, Any]) -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    for field in _MEMORY_SNAPSHOT_FIELDS:
        snapshot[field] = memory.get(field)
    snapshot["confidence"] = float(memory.get("confidence", 1.0) or 1.0)
    return snapshot


class ActivityService:
    """Records safe activity summaries and executes bounded local/Google undo."""

    def __init__(
        self,
        *,
        database: Database,
        productivity: Any = None,
        memory_service: Any = None,
        app_settings: Any = None,
        google_service: Any = None,
        undo_seconds: int = 10,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.database = database
        self.productivity = productivity
        self.memory_service = memory_service
        self.app_settings = app_settings
        self.google_service = google_service
        self.undo_seconds = max(1, int(undo_seconds))
        self._now_fn = now_fn
        self._google_undo_times: deque[float] = deque()

    # ------------------------------------------------------------------
    # Time helpers
    # ------------------------------------------------------------------

    def _now(self) -> datetime:
        if self._now_fn is not None:
            current = self._now_fn()
        else:
            current = datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        return current.astimezone(timezone.utc)

    def _refresh_memory_embedding(self, memory: dict[str, Any] | None) -> None:
        service = self.memory_service
        if memory is None or service is None:
            return
        refresh = getattr(service, "refresh_embedding_safe", None)
        if refresh is None:
            return
        try:
            refresh(memory)
        except Exception:
            return

    def _now_iso(self) -> str:
        return self._now().isoformat()

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    @staticmethod
    def _public(row: Any) -> dict[str, Any]:
        data = dict(row)
        target_type = str(data.get("target_type") or "")
        target_id = data.get("target_id")
        if target_type.startswith("google_"):
            target_id = None
        return {
            "id": data["id"],
            "kind": data["kind"],
            "action": data["action"],
            "target_type": target_type,
            "target_id": target_id,
            "summary": data["summary"],
            "undoable": bool(data.get("undoable")),
            "undo_state": data.get("undo_state") or "none",
            "source": data.get("source") or "user",
            "expires_at": data.get("expires_at"),
            "created_at": data.get("created_at"),
            "undone_at": data.get("undone_at"),
        }

    def _expire(self) -> None:
        now_iso = self._now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE activity_log
                    SET undo_state = 'expired'
                    WHERE undo_state = 'available'
                      AND expires_at IS NOT NULL
                      AND expires_at <= ?
                    """,
                    (now_iso,),
                )

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def record(
        self,
        *,
        kind: str,
        action: str,
        target_type: str,
        target_id: str | None,
        summary: str,
        undoable: bool = False,
        undo_data: dict[str, Any] | None = None,
        source: str = "user",
        undo_seconds: int | None = None,
    ) -> dict[str, Any]:
        self._expire()
        entry_id = str(uuid4())
        now = self._now()
        created_at = now.isoformat()
        can_undo = bool(undoable and undo_data is not None)
        state = "available" if can_undo else "none"
        expires_at: str | None = None
        if can_undo:
            window = self.undo_seconds if undo_seconds is None else max(1, int(undo_seconds))
            expires_at = (now + timedelta(seconds=window)).isoformat()
        undo_json = (
            json.dumps(undo_data, ensure_ascii=False, default=str)
            if can_undo
            else None
        )
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO activity_log
                        (id, kind, action, target_type, target_id, summary,
                         undoable, undo_state, undo_data_json, source,
                         expires_at, created_at, undone_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        entry_id,
                        kind,
                        action,
                        target_type,
                        target_id,
                        summary,
                        int(can_undo),
                        state,
                        undo_json,
                        source,
                        expires_at,
                        created_at,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM activity_log WHERE id = ?", (entry_id,)
                ).fetchone()
        logger.info(
            "activity_recorded",
            extra={
                "fields": {
                    "kind": kind,
                    "action": action,
                    "target_type": target_type,
                    "source": source,
                    "undoable": can_undo,
                }
            },
        )
        return self._public(row)

    def record_task_created(
        self, task: dict[str, Any], *, source: str = "user"
    ) -> dict[str, Any] | None:
        task_id = task.get("id")
        if not isinstance(task_id, str) or not task_id:
            return None
        return self.record(
            kind="task",
            action="created",
            target_type="task",
            target_id=task_id,
            summary="Created task.",
            undoable=True,
            undo_data={"type": "task", "id": task_id},
            source=source,
        )

    def record_task_changed(
        self,
        action: str,
        previous: dict[str, Any] | None,
        updated: dict[str, Any] | None,
        *,
        source: str = "user",
    ) -> dict[str, Any] | None:
        if previous is None or updated is None:
            return None
        task_id = updated.get("id")
        if not isinstance(task_id, str) or not task_id or previous == updated:
            return None
        labels = {
            "updated": "Updated task.",
            "completed": "Completed task.",
            "archived": "Archived task.",
        }
        return self.record(
            kind="task",
            action=action,
            target_type="task",
            target_id=task_id,
            summary=labels.get(action, "Updated task."),
            undoable=True,
            undo_data={
                "type": "task_snapshot",
                "task": _task_snapshot(previous),
            },
            source=source,
        )

    def record_reminder_created(
        self, reminder: dict[str, Any], *, source: str = "user"
    ) -> dict[str, Any] | None:
        reminder_id = reminder.get("id")
        if not isinstance(reminder_id, str) or not reminder_id:
            return None
        return self.record(
            kind="reminder",
            action="created",
            target_type="reminder",
            target_id=reminder_id,
            summary="Created reminder.",
            undoable=True,
            undo_data={"type": "reminder", "id": reminder_id},
            source=source,
        )

    def record_reminder_cancelled(
        self, previous: dict[str, Any], *, source: str = "user"
    ) -> dict[str, Any] | None:
        reminder_id = previous.get("id")
        if not isinstance(reminder_id, str) or not reminder_id:
            return None
        return self.record(
            kind="reminder",
            action="cancelled",
            target_type="reminder",
            target_id=reminder_id,
            summary="Cancelled reminder.",
            undoable=True,
            undo_data={"type": "reminder_reopen", "id": reminder_id},
            source=source,
        )

    def _superseded_snapshot(
        self, memory: dict[str, Any]
    ) -> dict[str, Any] | None:
        supersedes_id = memory.get("supersedes_id")
        repository = getattr(self.memory_service, "repository", None)
        if not isinstance(supersedes_id, str) or repository is None:
            return None
        try:
            previous = repository.get_memory(supersedes_id)
        except Exception:
            return None
        return _memory_snapshot(previous) if previous else None

    def record_memory_created(
        self, memory: dict[str, Any], *, source: str = "user"
    ) -> dict[str, Any] | None:
        memory_id = memory.get("id")
        if not isinstance(memory_id, str) or not memory_id:
            return None
        undo_data: dict[str, Any] = {"type": "memory_created", "id": memory_id}
        superseded = self._superseded_snapshot(memory)
        if superseded is not None:
            undo_data["superseded"] = superseded
        return self.record(
            kind="memory",
            action="created",
            target_type="memory",
            target_id=memory_id,
            summary="Saved memory.",
            undoable=True,
            undo_data=undo_data,
            source=source,
        )

    def record_memory_updated(
        self, previous: dict[str, Any], *, source: str = "user"
    ) -> dict[str, Any] | None:
        memory_id = previous.get("id")
        if not isinstance(memory_id, str) or not memory_id:
            return None
        return self.record(
            kind="memory",
            action="updated",
            target_type="memory",
            target_id=memory_id,
            summary="Updated memory.",
            undoable=True,
            undo_data={
                "type": "memory_snapshot",
                "memory": _memory_snapshot(previous),
            },
            source=source,
        )

    def record_memory_deleted(
        self, previous: dict[str, Any], *, source: str = "user"
    ) -> dict[str, Any] | None:
        memory_id = previous.get("id")
        if not isinstance(memory_id, str) or not memory_id:
            return None
        return self.record(
            kind="memory",
            action="deleted",
            target_type="memory",
            target_id=memory_id,
            summary="Deleted memory.",
            undoable=True,
            undo_data={
                "type": "memory_snapshot",
                "memory": _memory_snapshot(previous),
            },
            source=source,
        )

    def record_style_notes_updated(
        self, previous: list[str], *, source: str = "user"
    ) -> dict[str, Any] | None:
        return self.record(
            kind="style_notes",
            action="updated",
            target_type="style_notes",
            target_id=None,
            summary="Updated style notes.",
            undoable=True,
            undo_data={"type": "style_notes", "previous": list(previous)},
            source=source,
        )

    def record_tool_result(
        self,
        tool_name: str,
        result: Any,
        *,
        source: str = "athena",
    ) -> dict[str, Any] | None:
        if not isinstance(result, dict):
            return None
        try:
            if tool_name == "create_task":
                task = result.get("task")
                if isinstance(task, dict):
                    return self.record_task_created(task, source=source)
            elif tool_name == "create_reminder":
                reminder = result.get("reminder")
                if isinstance(reminder, dict):
                    return self.record_reminder_created(reminder, source=source)
            elif tool_name == "cancel_reminder":
                reminder = result.get("reminder")
                if isinstance(reminder, dict) and reminder.get("status") == "cancelled":
                    return self.record_reminder_cancelled(reminder, source=source)
            elif tool_name == "save_memory":
                memory_id = result.get("id")
                if result.get("stored") is True and result.get("created") is True:
                    repository = getattr(self.memory_service, "repository", None)
                    memory = (
                        repository.get_memory(memory_id)
                        if repository is not None and isinstance(memory_id, str)
                        else None
                    )
                    if isinstance(memory, dict):
                        return self.record_memory_created(memory, source=source)
            elif tool_name == "google_calendar_create_event":
                event = result.get("event")
                event_id = event.get("id") if isinstance(event, dict) else None
                calendar_id = result.get("calendar_id") or "primary"
                if isinstance(event_id, str) and event_id:
                    return self.record(
                        kind="google_calendar",
                        action="created",
                        target_type="google_calendar_event",
                        target_id=event_id,
                        summary="Created Google Calendar event.",
                        undoable=True,
                        undo_data={
                            "type": "google_calendar_event",
                            "event_id": event_id,
                            "calendar_id": str(calendar_id),
                        },
                        source=source,
                    )
            elif tool_name == "google_tasks_create_task":
                task = result.get("task")
                task_id = task.get("id") if isinstance(task, dict) else None
                tasklist_id = result.get("tasklist_id")
                if isinstance(task_id, str) and task_id and isinstance(tasklist_id, str):
                    return self.record(
                        kind="google_task",
                        action="created",
                        target_type="google_task",
                        target_id=task_id,
                        summary="Created Google Task.",
                        undoable=True,
                        undo_data={
                            "type": "google_task",
                            "task_id": task_id,
                            "tasklist_id": tasklist_id,
                        },
                        source=source,
                    )
        except Exception as exc:
            logger.error(
                "activity_record_failed",
                extra={
                    "fields": {
                        "tool_name": tool_name,
                        "error_type": type(exc).__name__,
                    }
                },
            )
        return None

    # ------------------------------------------------------------------
    # Listing
    # ------------------------------------------------------------------

    def list(
        self, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        self._expire()
        with self.database.connect() as conn:
            total_row = conn.execute(
                "SELECT COUNT(*) AS total FROM activity_log"
            ).fetchone()
            rows = conn.execute(
                """
                SELECT * FROM activity_log
                ORDER BY created_at DESC, rowid DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        total = int(total_row["total"]) if total_row else 0
        return [self._public(row) for row in rows], total

    # ------------------------------------------------------------------
    # Undo
    # ------------------------------------------------------------------

    def _check_google_rate_limit(self) -> None:
        now = time.monotonic()
        while (
            self._google_undo_times
            and now - self._google_undo_times[0] > _GOOGLE_UNDO_WINDOW_SECONDS
        ):
            self._google_undo_times.popleft()
        if len(self._google_undo_times) >= _GOOGLE_UNDO_LIMIT:
            raise ActivityRateLimitError()
        self._google_undo_times.append(now)

    def _mark_failed(self, activity_id: str) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "UPDATE activity_log SET undo_state = 'failed' WHERE id = ?",
                    (activity_id,),
                )

    def undo(self, activity_id: str) -> dict[str, Any]:
        if not isinstance(activity_id, str) or not activity_id.strip():
            raise ActivityNotFoundError(activity_id)
        clean_id = activity_id.strip()
        now = self._now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE activity_log
                    SET undo_state = 'expired'
                    WHERE undo_state = 'available'
                      AND expires_at IS NOT NULL
                      AND expires_at <= ?
                    """,
                    (now,),
                )
                row = conn.execute(
                    "SELECT * FROM activity_log WHERE id = ?", (clean_id,)
                ).fetchone()
                if row is None:
                    raise ActivityNotFoundError(clean_id)
                state = row["undo_state"]
                expires_at = row["expires_at"]
                if state == "available" and expires_at and expires_at <= now:
                    conn.execute(
                        "UPDATE activity_log SET undo_state = 'expired' WHERE id = ?",
                        (clean_id,),
                    )
                    state = "expired"
                if state == "expired":
                    raise ActivityUndoError(
                        "activity_undo_expired",
                        409,
                        "This action can no longer be undone.",
                    )
                if state != "available" or not row["undoable"]:
                    raise ActivityUndoError(
                        "activity_not_undoable",
                        409,
                        "This action cannot be undone.",
                    )
                try:
                    undo_data = json.loads(row["undo_data_json"] or "{}")
                except (TypeError, ValueError):
                    undo_data = {}
                if not isinstance(undo_data, dict):
                    undo_data = {}
                undo_type = str(undo_data.get("type") or "")
                if undo_type in {"google_calendar_event", "google_task"}:
                    self._check_google_rate_limit()
                cursor = conn.execute(
                    """
                    UPDATE activity_log
                    SET undo_state = 'used', undone_at = ?
                    WHERE id = ? AND undo_state = 'available'
                    """,
                    (now, clean_id),
                )
                if cursor.rowcount == 0:
                    raise ActivityUndoError(
                        "activity_not_undoable",
                        409,
                        "This action cannot be undone.",
                    )

        logger.info(
            "activity_undo_started",
            extra={
                "fields": {
                    "kind": row["kind"],
                    "action": row["action"],
                    "target_type": row["target_type"],
                }
            },
        )
        try:
            self._perform_undo(undo_type, undo_data)
        except ActivityUndoError as exc:
            self._mark_failed(clean_id)
            logger.info(
                "activity_undo_failed",
                extra={
                    "fields": {
                        "kind": row["kind"],
                        "action": row["action"],
                        "error_code": exc.code,
                    }
                },
            )
            raise
        except Exception as exc:
            self._mark_failed(clean_id)
            logger.error(
                "activity_undo_failed",
                extra={
                    "fields": {
                        "kind": row["kind"],
                        "action": row["action"],
                        "error_type": type(exc).__name__,
                    }
                },
            )
            raise ActivityUndoError(
                "activity_undo_failed",
                409,
                "This action could not be undone.",
            ) from exc

        with self.database.connect() as conn:
            updated = conn.execute(
                "SELECT * FROM activity_log WHERE id = ?", (clean_id,)
            ).fetchone()
        logger.info(
            "activity_undo_completed",
            extra={
                "fields": {
                    "kind": row["kind"],
                    "action": row["action"],
                    "success": True,
                }
            },
        )
        return self._public(updated)

    def _perform_undo(self, undo_type: str, data: dict[str, Any]) -> None:
        repository = getattr(self.productivity, "repository", self.productivity)
        memory_repository = getattr(self.memory_service, "repository", None)

        if undo_type == "task":
            task_id = data.get("id")
            if not isinstance(task_id, str) or repository is None:
                raise ActivityUndoError("activity_undo_failed")
            repository.delete_task(task_id)
            return

        if undo_type == "task_snapshot":
            snapshot = data.get("task")
            if not isinstance(snapshot, dict) or repository is None:
                raise ActivityUndoError("activity_undo_failed")
            task_id = snapshot.get("id")
            if not isinstance(task_id, str) or not task_id:
                raise ActivityUndoError("activity_undo_failed")
            now_iso = self._now_iso()
            fields = {
                field: snapshot.get(field)
                for field in _TASK_SNAPSHOT_FIELDS
                if field in snapshot
            }
            fields["updated_at"] = now_iso
            restored = repository.update_task(task_id, fields)
            if restored is None:
                raise ActivityUndoError("activity_undo_failed")
            return

        if undo_type == "reminder":
            reminder_id = data.get("id")
            if not isinstance(reminder_id, str) or repository is None:
                raise ActivityUndoError("activity_undo_failed")
            repository.delete_reminder(reminder_id)
            return

        if undo_type == "reminder_reopen":
            reminder_id = data.get("id")
            if not isinstance(reminder_id, str) or repository is None:
                raise ActivityUndoError("activity_undo_failed")
            reopened = repository.reopen_reminder(reminder_id)
            if reopened is None:
                raise ActivityUndoError("activity_undo_failed")
            return

        if undo_type == "memory_created":
            memory_id = data.get("id")
            if not isinstance(memory_id, str) or memory_repository is None:
                raise ActivityUndoError("activity_undo_failed")
            memory_repository.delete_memory(memory_id)
            superseded = data.get("superseded")
            if isinstance(superseded, dict):
                restored = dict(superseded)
                restored["status"] = "active"
                restored["superseded_by"] = None
                restored_row = memory_repository.restore_memory(restored)
                if restored_row is not None:
                    self._refresh_memory_embedding(restored_row)
            return

        if undo_type == "memory_snapshot":
            snapshot = data.get("memory")
            if not isinstance(snapshot, dict) or memory_repository is None:
                raise ActivityUndoError("activity_undo_failed")
            restored = memory_repository.restore_memory(snapshot)
            if restored is None:
                raise ActivityUndoError("activity_undo_failed")
            self._refresh_memory_embedding(restored)
            return

        if undo_type == "style_notes":
            previous = data.get("previous")
            if not isinstance(previous, list) or self.app_settings is None:
                raise ActivityUndoError("activity_undo_failed")
            save_style_notes(self.app_settings, previous)
            return

        if undo_type == "google_calendar_event":
            event_id = data.get("event_id")
            calendar_id = data.get("calendar_id") or "primary"
            google = self.google_service
            if (
                not isinstance(event_id, str)
                or not event_id
                or google is None
                or not google.is_available("calendar", "calendar_write")
            ):
                raise ActivityUndoError("activity_undo_failed")
            google.calendar_delete_event(
                event_id=event_id,
                calendar_id=str(calendar_id),
                confirm=True,
            )
            return

        if undo_type == "google_task":
            task_id = data.get("task_id")
            tasklist_id = data.get("tasklist_id")
            google = self.google_service
            if (
                not isinstance(task_id, str)
                or not task_id
                or not isinstance(tasklist_id, str)
                or not tasklist_id
                or google is None
                or not google.is_available("tasks", "tasks_write")
            ):
                raise ActivityUndoError("activity_undo_failed")
            google.tasks_delete_task(
                tasklist_id=tasklist_id, task_id=task_id, confirm=True
            )
            return

        raise ActivityUndoError("activity_not_undoable")
