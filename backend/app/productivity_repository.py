"""SQLite persistence for tasks, reminders and reminder deliveries."""

from __future__ import annotations

import sqlite3
from typing import Any, Callable
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso

TASK_STATUSES: tuple[str, ...] = ("open", "in_progress", "done", "archived")
TASK_PRIORITIES: tuple[str, ...] = ("low", "medium", "high", "urgent")
REMINDER_RECURRENCES: tuple[str, ...] = ("none", "daily", "weekly", "monthly")
REMINDER_STATUSES: tuple[str, ...] = ("pending", "delivered", "cancelled")


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ProductivityRepository:
    """Parameterized task and reminder storage with transactional delivery."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_task(
        self,
        *,
        title: str,
        description: str,
        priority: str,
        due_at: str | None,
        source: str,
    ) -> dict[str, Any]:
        task_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO tasks
                        (id, title, description, status, priority, due_at,
                         source, created_at, updated_at, completed_at, archived_at)
                    VALUES (?, ?, ?, 'open', ?, ?, ?, ?, ?, NULL, NULL)
                    """,
                    (
                        task_id,
                        title,
                        description,
                        priority,
                        due_at,
                        source,
                        now,
                        now,
                    ),
                )
        return self.get_task(task_id) or {}

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
        return _row(row)

    def list_tasks(
        self,
        *,
        query: str | None = None,
        status: str | None = None,
        priority: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if priority:
            clauses.append("priority = ?")
            params.append(priority)
        if query:
            pattern = f"%{_escape_like(query)}%"
            clauses.append(
                "(title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')"
            )
            params.extend((pattern, pattern))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM tasks {where}", params
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT * FROM tasks
                {where}
                ORDER BY
                    CASE status
                        WHEN 'open' THEN 0
                        WHEN 'in_progress' THEN 1
                        WHEN 'done' THEN 2
                        ELSE 3
                    END,
                    CASE WHEN due_at IS NULL THEN 1 ELSE 0 END,
                    due_at ASC,
                    updated_at DESC,
                    rowid DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return [dict(row) for row in rows], int(total_row["total"]) if total_row else 0

    def update_task(self, task_id: str, fields: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {
            "title",
            "description",
            "status",
            "priority",
            "due_at",
            "updated_at",
            "completed_at",
            "archived_at",
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if not updates:
            return self.get_task(task_id)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        values = [*updates.values(), task_id]
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    f"UPDATE tasks SET {assignments} WHERE id = ?", values
                )
                if cursor.rowcount == 0:
                    return None
        return self.get_task(task_id)

    def create_reminder(
        self,
        *,
        title: str,
        note: str,
        remind_at: str,
        timezone: str,
        recurrence: str,
        task_id: str | None,
        source: str,
    ) -> dict[str, Any]:
        reminder_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                if task_id is not None:
                    exists = conn.execute(
                        "SELECT 1 FROM tasks WHERE id = ?", (task_id,)
                    ).fetchone()
                    if exists is None:
                        raise LookupError(task_id)
                conn.execute(
                    """
                    INSERT INTO reminders
                        (id, title, note, remind_at, timezone, recurrence, status,
                         task_id, source, created_at, updated_at, last_fired_at,
                         delivered_at, fire_count)
                    VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, NULL, NULL, 0)
                    """,
                    (
                        reminder_id,
                        title,
                        note,
                        remind_at,
                        timezone,
                        recurrence,
                        task_id,
                        source,
                        now,
                        now,
                    ),
                )
        return self.get_reminder(reminder_id) or {}

    def get_reminder(self, reminder_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
        return _row(row)

    def list_reminders(
        self,
        *,
        status: str | None = None,
        upcoming_before: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if upcoming_before:
            clauses.append("remind_at <= ?")
            params.append(upcoming_before)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM reminders {where}", params
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT * FROM reminders
                {where}
                ORDER BY
                    CASE status WHEN 'pending' THEN 0 ELSE 1 END,
                    remind_at ASC,
                    rowid DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return [dict(row) for row in rows], int(total_row["total"]) if total_row else 0

    def delete_task(self, task_id: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "UPDATE reminders SET task_id = NULL WHERE task_id = ?",
                    (task_id,),
                )
                cursor = conn.execute(
                    "DELETE FROM tasks WHERE id = ?", (task_id,)
                )
        return cursor.rowcount > 0

    def delete_reminder(self, reminder_id: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM reminders WHERE id = ?", (reminder_id,)
                )
        return cursor.rowcount > 0

    def reopen_reminder(self, reminder_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE reminders
                    SET status = 'pending', updated_at = ?
                    WHERE id = ? AND status = 'cancelled'
                    """,
                    (utc_now_iso(), reminder_id),
                )
                if cursor.rowcount == 0:
                    return None
        return self.get_reminder(reminder_id)

    def cancel_reminder(
        self, reminder_id: str, *, cancelled_at: str
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE reminders
                    SET status = 'cancelled', updated_at = ?
                    WHERE id = ? AND status = 'pending'
                    """,
                    (cancelled_at, reminder_id),
                )
                if cursor.rowcount == 0:
                    return None
        return self.get_reminder(reminder_id)

    def list_deliveries(
        self, reminder_id: str | None = None, *, limit: int = 100
    ) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            if reminder_id is None:
                rows = conn.execute(
                    """
                    SELECT * FROM reminder_deliveries
                    ORDER BY delivered_at DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM reminder_deliveries
                    WHERE reminder_id = ?
                    ORDER BY delivered_at DESC, id DESC
                    LIMIT ?
                    """,
                    (reminder_id, limit),
                ).fetchall()
        return [dict(row) for row in rows]

    def run_due_reminders(
        self,
        *,
        now_iso: str,
        next_occurrence: Callable[[dict[str, Any]], str | None],
    ) -> list[dict[str, Any]]:
        """Deliver all due reminders atomically without duplicating occurrences."""
        delivered: list[dict[str, Any]] = []
        with self.database.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                due_rows = conn.execute(
                    """
                    SELECT * FROM reminders
                    WHERE status = 'pending' AND remind_at <= ?
                    ORDER BY remind_at ASC, rowid ASC
                    """,
                    (now_iso,),
                ).fetchall()
                for row in due_rows:
                    reminder = dict(row)
                    scheduled_for = reminder["remind_at"]
                    cursor = conn.execute(
                        """
                        INSERT OR IGNORE INTO reminder_deliveries
                            (reminder_id, scheduled_for, delivered_at)
                        VALUES (?, ?, ?)
                        """,
                        (reminder["id"], scheduled_for, now_iso),
                    )
                    inserted = cursor.rowcount > 0
                    recurrence = reminder["recurrence"]
                    next_at = (
                        next_occurrence(reminder)
                        if recurrence != "none"
                        else None
                    )
                    if next_at is None:
                        conn.execute(
                            """
                            UPDATE reminders
                            SET status = 'delivered', delivered_at = ?,
                                last_fired_at = ?, updated_at = ?,
                                fire_count = fire_count + 1
                            WHERE id = ? AND status = 'pending'
                            """,
                            (now_iso, now_iso, now_iso, reminder["id"]),
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE reminders
                            SET remind_at = ?, last_fired_at = ?,
                                updated_at = ?, fire_count = fire_count + 1
                            WHERE id = ? AND status = 'pending'
                            """,
                            (next_at, now_iso, now_iso, reminder["id"]),
                        )
                    if inserted:
                        delivered.append(
                            {
                                "reminder_id": reminder["id"],
                                "title": reminder["title"],
                                "scheduled_for": scheduled_for,
                                "delivered_at": now_iso,
                                "recurrence": recurrence,
                                "next_remind_at": next_at,
                                "status": "delivered" if next_at is None else "pending",
                            }
                        )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return delivered
