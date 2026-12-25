"""SQLite persistence for explicit background chat tasks.

Background jobs are separate from durable streaming ``chat_jobs``. Every
state transition that also writes a conversation message or notification does
so in one SQLite transaction so restarts cannot lose user-visible state.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.notifications import insert_notification_row
from backend.app.repositories import ConversationNotFoundError
from backend.app.time_utils import utc_now_iso

ACTIVE_STATUSES: tuple[str, ...] = (
    "queued",
    "running",
    "waiting_approval",
    "waiting_user",
)
TERMINAL_STATUSES: tuple[str, ...] = (
    "completed",
    "failed",
    "cancelled",
    "needs_attention",
)
RETRYABLE_STATUSES: tuple[str, ...] = ("failed", "needs_attention", "cancelled")
WRITE_PHASES: tuple[str, ...] = ("tool_write", "approval_execute")
SAFE_PHASES: tuple[str, ...] = ("model", "tool_read")

_UNSET = object()


class BackgroundJobExistsError(LookupError):
    """Raised when a conversation already has an active background job."""


class BackgroundJobNotFoundError(LookupError):
    """Raised when a background job does not exist."""


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load(value: Any, default: Any) -> Any:
    if not isinstance(value, str) or not value:
        return default
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed is not None else default


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _elapsed_with_running(row: dict[str, Any], now_dt: datetime) -> float:
    elapsed = float(row.get("elapsed_seconds") or 0.0)
    started = _parse_iso(row.get("run_started_at"))
    if row.get("status") == "running" and started is not None:
        elapsed = max(elapsed, 0.0) + max(
            0.0, (now_dt - started).total_seconds()
        )
    return round(max(0.0, elapsed), 3)


def _derive_title(content: str) -> str:
    compact = " ".join(content.split())
    if not compact:
        return "New conversation"
    if len(compact) <= 60:
        return compact
    return compact[:60].rstrip() + "..."


def _clip(value: Any, limit: int) -> Any:
    if not isinstance(value, str):
        return value
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 3)] + "..."


def serialize_job(row: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded public representation without internal agent state."""
    progress_detail = _load(row.get("progress_json"), {})
    if not isinstance(progress_detail, dict):
        progress_detail = {}
    return {
        "id": row.get("id"),
        "conversation_id": row.get("conversation_id"),
        "user_message_id": row.get("user_message_id"),
        "assistant_message_id": row.get("assistant_message_id"),
        "goal": _clip(row.get("goal"), 2000),
        "status": row.get("status"),
        "phase": row.get("phase"),
        "progress": _clip(row.get("progress") or "", 500),
        "progress_detail": progress_detail,
        "approval_id": row.get("approval_id"),
        "question": _clip(row.get("question"), 2000),
        "result": _clip(row.get("result"), 8000),
        "error_code": row.get("error_code"),
        "error_message": _clip(row.get("error_message"), 1000),
        "steps_used": int(row.get("steps_used") or 0),
        "tool_calls_used": int(row.get("tool_calls_used") or 0),
        "retries_used": int(row.get("retries_used") or 0),
        "max_steps": int(row.get("max_steps") or 0),
        "max_runtime_seconds": float(row.get("max_runtime_seconds") or 0.0),
        "max_retries": int(row.get("max_retries") or 0),
        "elapsed_seconds": round(float(row.get("elapsed_seconds") or 0.0), 3),
        "run_started_at": row.get("run_started_at"),
        "deadline_at": row.get("deadline_at"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "completed_at": row.get("completed_at"),
    }


class BackgroundJobsRepository:
    """Parameterized background job persistence and atomic transitions."""

    def __init__(self, database: Database) -> None:
        self.database = database

    # Lookups ------------------------------------------------------------

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def get_for_conversation(
        self, job_id: str, conversation_id: str
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM background_jobs
                WHERE id = ? AND conversation_id = ?
                """,
                (job_id, conversation_id),
            ).fetchone()
        return dict(row) if row is not None else None

    def get_active(self, conversation_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM background_jobs
                WHERE conversation_id = ? AND status IN (
                    'queued', 'running', 'waiting_approval', 'waiting_user'
                )
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (conversation_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def get_latest(self, conversation_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM background_jobs
                WHERE conversation_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (conversation_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def get_waiting_user(self, conversation_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM background_jobs
                WHERE conversation_id = ? AND status = 'waiting_user'
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (conversation_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def list_for_conversation(
        self, conversation_id: str, *, limit: int = 10
    ) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM background_jobs
                WHERE conversation_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (conversation_id, max(1, min(int(limit), 100))),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_by_status(self, statuses: tuple[str, ...]) -> list[dict[str, Any]]:
        if not statuses:
            return []
        placeholders = ",".join("?" for _ in statuses)
        with self.database.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM background_jobs
                WHERE status IN ({placeholders})
                ORDER BY created_at ASC, rowid ASC
                """,
                tuple(statuses),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_queued(self) -> list[dict[str, Any]]:
        return self.list_by_status(("queued",))

    def list_running(self) -> list[dict[str, Any]]:
        return self.list_by_status(("running",))

    def list_waiting_approval(self) -> list[dict[str, Any]]:
        return self.list_by_status(("waiting_approval",))

    def find_by_approval(self, approval_id: str) -> dict[str, Any] | None:
        if not approval_id:
            return None
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT j.* FROM background_job_approvals mapping
                JOIN background_jobs j ON j.id = mapping.job_id
                WHERE mapping.approval_id = ?
                """,
                (approval_id,),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    """
                    SELECT * FROM background_jobs
                    WHERE approval_id = ?
                    ORDER BY updated_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (approval_id,),
                ).fetchone()
        return dict(row) if row is not None else None

    # Creation -----------------------------------------------------------

    def create_job(
        self,
        *,
        conversation_id: str,
        goal: str,
        user_content: str,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        max_steps: int,
        max_runtime_seconds: float,
        max_retries: int,
        placeholder_content: str,
        start_notification: dict[str, Any] | None,
        model_route: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        job_id = str(uuid4())
        user_message_id = str(uuid4())
        assistant_message_id = str(uuid4())
        now = utc_now_iso()
        try:
            with self.database.connect() as conn:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    conversation = conn.execute(
                        "SELECT title FROM conversations WHERE id = ?",
                        (conversation_id,),
                    ).fetchone()
                    if conversation is None:
                        raise ConversationNotFoundError(conversation_id)
                    active = conn.execute(
                        """
                        SELECT 1 FROM background_jobs
                        WHERE conversation_id = ? AND status IN (
                            'queued', 'running', 'waiting_approval',
                            'waiting_user'
                        )
                        """,
                        (conversation_id,),
                    ).fetchone()
                    if active is not None:
                        raise BackgroundJobExistsError(conversation_id)
                    title = conversation["title"]
                    if title == "New conversation":
                        title = _derive_title(goal)
                    conn.execute(
                        """
                        INSERT INTO messages
                            (id, conversation_id, role, content, status,
                             created_at, updated_at)
                        VALUES (?, ?, 'user', ?, 'complete', ?, ?)
                        """,
                        (user_message_id, conversation_id, user_content, now, now),
                    )
                    route = model_route if isinstance(model_route, dict) else {}
                    conn.execute(
                        """
                        INSERT INTO messages
                            (id, conversation_id, role, content, status,
                             model_key, provider_id, model_id, route_mode,
                             task_category, route_reason, fallback_used,
                             created_at, updated_at)
                        VALUES (?, ?, 'assistant', ?, 'complete', ?, ?, ?, ?,
                                ?, ?, ?, ?, ?)
                        """,
                        (
                            assistant_message_id,
                            conversation_id,
                            placeholder_content,
                            route.get("model_key"),
                            route.get("provider_id"),
                            route.get("model_id"),
                            route.get("route_mode"),
                            route.get("task_category"),
                            route.get("route_reason"),
                            int(bool(route.get("fallback_used"))),
                            now,
                            now,
                        ),
                    )
                    conn.execute(
                        """
                        UPDATE conversations
                        SET title = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (title, now, conversation_id),
                    )
                    conn.execute(
                        """
                        INSERT INTO background_jobs (
                            id, conversation_id, user_message_id,
                            assistant_message_id, goal, status, phase,
                            progress, progress_json, messages_json,
                            state_json, pending_json, approval_id, question,
                            result, error_code, error_message, steps_used,
                            tool_calls_used, retries_used, max_steps,
                            max_runtime_seconds, max_retries, elapsed_seconds,
                            run_started_at, deadline_at, created_at,
                            updated_at, completed_at
                        )
                        VALUES (?, ?, ?, ?, ?, 'queued', 'model', ?, '{}',
                                ?, ?, NULL, NULL, NULL, NULL, NULL, NULL,
                                0, 0, 0, ?, ?, ?, 0.0, NULL, NULL, ?, ?, NULL)
                        """,
                        (
                            job_id,
                            conversation_id,
                            user_message_id,
                            assistant_message_id,
                            goal,
                            "Background task queued.",
                            _dump(messages),
                            _dump(state),
                            int(max_steps),
                            float(max_runtime_seconds),
                            int(max_retries),
                            now,
                            now,
                        ),
                    )
                    if start_notification:
                        insert_notification_row(conn, **start_notification)
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        except sqlite3.IntegrityError as exc:
            raise BackgroundJobExistsError(conversation_id) from exc
        return dict(row) if row is not None else {}

    # Running / checkpoints ---------------------------------------------

    def start_attempt(
        self, job_id: str, *, placeholder_content: str = "Background task running."
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None or row["status"] != "queued":
                    return None
                job = dict(row)
                remaining = float(job["max_runtime_seconds"]) - float(
                    job.get("elapsed_seconds") or 0.0
                )
                deadline = datetime.fromtimestamp(
                    now_dt.timestamp() + max(0.0, remaining), tz=timezone.utc
                ).isoformat()
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'running', run_started_at = ?,
                        deadline_at = ?, updated_at = ?,
                        progress = ?, progress_json = '{}'
                    WHERE id = ? AND status = 'queued'
                    """,
                    (
                        now,
                        deadline,
                        now,
                        "Background task started.",
                        job_id,
                    ),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def save_checkpoint(
        self,
        job_id: str,
        *,
        phase: Any = _UNSET,
        progress: Any = _UNSET,
        progress_info: Any = _UNSET,
        messages: Any = _UNSET,
        state: Any = _UNSET,
        pending: Any = _UNSET,
        approval_id: Any = _UNSET,
        question: Any = _UNSET,
        steps_used: Any = _UNSET,
        tool_calls_used: Any = _UNSET,
        retries_used: Any = _UNSET,
        placeholder_content: Any = _UNSET,
        expected_phase: str | None = None,
    ) -> bool:
        """Persist a durable checkpoint while the job is running."""
        now = utc_now_iso()
        sets: list[str] = ["updated_at = ?"]
        params: list[Any] = [now]
        if phase is not _UNSET:
            sets.append("phase = ?")
            params.append(phase)
        if progress is not _UNSET:
            sets.append("progress = ?")
            params.append(_clip(progress, 500))
        if progress_info is not _UNSET:
            sets.append("progress_json = ?")
            params.append(_dump(progress_info if isinstance(progress_info, dict) else {}))
        if messages is not _UNSET:
            sets.append("messages_json = ?")
            params.append(_dump(messages))
        if state is not _UNSET:
            sets.append("state_json = ?")
            params.append(_dump(state))
        if pending is not _UNSET:
            sets.append("pending_json = ?")
            params.append(None if pending is None else _dump(pending))
        if approval_id is not _UNSET:
            sets.append("approval_id = ?")
            params.append(approval_id)
        if question is not _UNSET:
            sets.append("question = ?")
            params.append(question)
        if steps_used is not _UNSET:
            sets.append("steps_used = ?")
            params.append(int(steps_used))
        if tool_calls_used is not _UNSET:
            sets.append("tool_calls_used = ?")
            params.append(int(tool_calls_used))
        if retries_used is not _UNSET:
            sets.append("retries_used = ?")
            params.append(int(retries_used))
        where = "WHERE id = ? AND status = 'running'"
        params.append(job_id)
        if expected_phase is not None:
            where += " AND phase = ?"
            params.append(expected_phase)
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT conversation_id, assistant_message_id "
                    "FROM background_jobs WHERE id = ?",
                    (job_id,),
                ).fetchone()
                if row is None:
                    return False
                cursor = conn.execute(
                    f"UPDATE background_jobs SET {', '.join(sets)} {where}",
                    tuple(params),
                )
                if cursor.rowcount == 0:
                    return False
                if placeholder_content is not _UNSET:
                    self._update_placeholder(
                        conn,
                        conversation_id=row["conversation_id"],
                        message_id=row["assistant_message_id"],
                        content=placeholder_content,
                        now=now,
                    )
        return True

    # Pause / resume transitions ----------------------------------------

    def pause_for_approval(
        self,
        job_id: str,
        *,
        approval_id: str,
        pending: dict[str, Any],
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        steps_used: int,
        tool_calls_used: int,
        progress: str,
        placeholder_content: str,
        notification: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None or row["status"] != "running":
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'waiting_approval', phase = 'tool_write',
                        progress = ?, progress_json = ?, messages_json = ?,
                        state_json = ?, pending_json = ?, approval_id = ?,
                        question = NULL, steps_used = ?, tool_calls_used = ?,
                        elapsed_seconds = ?, run_started_at = NULL,
                        deadline_at = NULL, updated_at = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (
                        _clip(progress, 500),
                        _dump({"kind": "approval", "tool": pending.get("tool_name")}),
                        _dump(messages),
                        _dump(state),
                        _dump(pending),
                        approval_id,
                        int(steps_used),
                        int(tool_calls_used),
                        elapsed,
                        now,
                        job_id,
                    ),
                )
                if cursor.rowcount == 0:
                    return None
                conn.execute(
                    """
                    INSERT INTO background_job_approvals
                        (approval_id, job_id, created_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(approval_id) DO UPDATE SET job_id = excluded.job_id
                    """,
                    (approval_id, job_id, now),
                )
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                if notification:
                    insert_notification_row(conn, **notification)
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def pause_for_question(
        self,
        job_id: str,
        *,
        question: str,
        pending: dict[str, Any],
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        steps_used: int,
        tool_calls_used: int,
        progress: str,
        placeholder_content: str,
        question_message_content: str,
        notification: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        question_message_id = str(uuid4())
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None or row["status"] != "running":
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'waiting_user', phase = 'model',
                        progress = ?, progress_json = ?, messages_json = ?,
                        state_json = ?, pending_json = ?, question = ?,
                        approval_id = NULL, steps_used = ?, tool_calls_used = ?,
                        elapsed_seconds = ?, run_started_at = NULL,
                        deadline_at = NULL, updated_at = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (
                        _clip(progress, 500),
                        _dump({"kind": "question"}),
                        _dump(messages),
                        _dump(state),
                        _dump(pending),
                        question,
                        int(steps_used),
                        int(tool_calls_used),
                        elapsed,
                        now,
                        job_id,
                    ),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status,
                         created_at, updated_at)
                    VALUES (?, ?, 'assistant', ?, 'complete', ?, ?)
                    """,
                    (
                        question_message_id,
                        job["conversation_id"],
                        question_message_content,
                        now,
                        now,
                    ),
                )
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, job["conversation_id"]),
                )
                if notification:
                    insert_notification_row(conn, **notification)
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def answer_question(
        self,
        job_id: str,
        *,
        answer: str,
        ack_content: str,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        placeholder_content: str = "Background task running.",
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        answer_message_id = str(uuid4())
        ack_message_id = str(uuid4())
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None or row["status"] != "waiting_user":
                    return None
                job = dict(row)
                now_dt = datetime.now(timezone.utc)
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'queued', phase = 'model', pending_json = NULL,
                        question = NULL, messages_json = ?, state_json = ?,
                        progress = ?, progress_json = '{}', elapsed_seconds = ?,
                        run_started_at = NULL, deadline_at = NULL,
                        updated_at = ?
                    WHERE id = ? AND status = 'waiting_user'
                    """,
                    (
                        _dump(messages),
                        _dump(state),
                        "Background task queued.",
                        elapsed,
                        now,
                        job_id,
                    ),
                )
                if cursor.rowcount == 0:
                    return None
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status,
                         created_at, updated_at)
                    VALUES (?, ?, 'user', ?, 'complete', ?, ?)
                    """,
                    (
                        answer_message_id,
                        job["conversation_id"],
                        answer,
                        now,
                        now,
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status,
                         created_at, updated_at)
                    VALUES (?, ?, 'assistant', ?, 'complete', ?, ?)
                    """,
                    (
                        ack_message_id,
                        job["conversation_id"],
                        ack_content,
                        now,
                        now,
                    ),
                )
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, job["conversation_id"]),
                )
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def resume_from_approval(
        self, job_id: str, approval_id: str
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if (
                    row is None
                    or row["status"] != "waiting_approval"
                    or row["approval_id"] != approval_id
                ):
                    return None
                job = dict(row)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'queued', phase = 'approval_execute',
                        progress = ?, progress_json = '{}',
                        run_started_at = NULL, deadline_at = NULL,
                        updated_at = ?
                    WHERE id = ? AND status = 'waiting_approval'
                      AND approval_id = ?
                    """,
                    ("Background task queued.", now, job_id, approval_id),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content="Background task running.",
                    now=now,
                )
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def requeue_safe(
        self, job_id: str, *, allowed_phases: tuple[str, ...] = SAFE_PHASES
    ) -> dict[str, Any] | None:
        """Return a running safe-phase job to the queue with elapsed saved."""
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if (
                    row is None
                    or row["status"] != "running"
                    or row["phase"] not in allowed_phases
                ):
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'queued', elapsed_seconds = ?,
                        progress = ?, run_started_at = NULL,
                        deadline_at = NULL, updated_at = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (
                        elapsed,
                        "Background task queued.",
                        now,
                        job_id,
                    ),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content="Background task queued.",
                    now=now,
                )
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    # Terminal transitions ----------------------------------------------

    def complete_job(
        self,
        job_id: str,
        *,
        result: str,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        placeholder_content: str,
        notification: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None or row["status"] != "running":
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'completed', phase = 'idle', progress = '',
                        progress_json = '{}', messages_json = ?,
                        state_json = ?, pending_json = NULL, question = NULL,
                        result = ?, error_code = NULL, error_message = NULL,
                        elapsed_seconds = ?, run_started_at = NULL,
                        deadline_at = NULL, completed_at = ?, updated_at = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (
                        _dump(messages),
                        _dump(state),
                        result,
                        elapsed,
                        now,
                        now,
                        job_id,
                    ),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                if notification:
                    insert_notification_row(conn, **notification)
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def fail_job(
        self,
        job_id: str,
        *,
        error_code: str,
        error_message: str,
        placeholder_content: str,
        notification: dict[str, Any] | None,
        expected_statuses: tuple[str, ...] = ("running",),
        phase: str | None = None,
        preserve_pending: bool = False,
        clear_question: bool = True,
        messages: Any = _UNSET,
        state: Any = _UNSET,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        placeholders = ",".join("?" for _ in expected_statuses)
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None or row["status"] not in expected_statuses:
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                sets = [
                    "status = 'failed'",
                    "progress = ''",
                    "progress_json = '{}'",
                    "error_code = ?",
                    "error_message = ?",
                    "elapsed_seconds = ?",
                    "run_started_at = NULL",
                    "deadline_at = NULL",
                    "completed_at = ?",
                    "updated_at = ?",
                ]
                params: list[Any] = [
                    error_code,
                    error_message,
                    elapsed,
                    now,
                    now,
                ]
                if phase is not None:
                    sets.append("phase = ?")
                    params.append(phase)
                if not preserve_pending:
                    sets.append("pending_json = NULL")
                if clear_question:
                    sets.append("question = NULL")
                if messages is not _UNSET:
                    sets.append("messages_json = ?")
                    params.append(_dump(messages))
                if state is not _UNSET:
                    sets.append("state_json = ?")
                    params.append(_dump(state))
                params.extend([job_id, *expected_statuses])
                cursor = conn.execute(
                    f"""
                    UPDATE background_jobs SET {', '.join(sets)}
                    WHERE id = ? AND status IN ({placeholders})
                    """,
                    tuple(params),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                if notification:
                    insert_notification_row(conn, **notification)
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def needs_attention(
        self,
        job_id: str,
        *,
        error_code: str,
        error_message: str,
        placeholder_content: str,
        notification: dict[str, Any] | None,
        expected_statuses: tuple[str, ...] = ("running",),
        messages: Any = _UNSET,
        state: Any = _UNSET,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        placeholders = ",".join("?" for _ in expected_statuses)
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None or row["status"] not in expected_statuses:
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                sets = [
                    "status = 'needs_attention'",
                    "progress = ?",
                    "progress_json = ?",
                    "error_code = ?",
                    "error_message = ?",
                    "elapsed_seconds = ?",
                    "run_started_at = NULL",
                    "deadline_at = NULL",
                    "completed_at = ?",
                    "updated_at = ?",
                ]
                params: list[Any] = [
                    "Background task needs attention.",
                    _dump({"kind": "needs_attention"}),
                    error_code,
                    error_message,
                    elapsed,
                    now,
                    now,
                ]
                if messages is not _UNSET:
                    sets.append("messages_json = ?")
                    params.append(_dump(messages))
                if state is not _UNSET:
                    sets.append("state_json = ?")
                    params.append(_dump(state))
                params.extend([job_id, *expected_statuses])
                cursor = conn.execute(
                    f"""
                    UPDATE background_jobs SET {', '.join(sets)}
                    WHERE id = ? AND status IN ({placeholders})
                    """,
                    tuple(params),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                if notification:
                    insert_notification_row(conn, **notification)
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def cancel_job(
        self,
        job_id: str,
        *,
        placeholder_content: str = "Background task cancelled.",
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None:
                    return None
                job = dict(row)
                if job["status"] not in ACTIVE_STATUSES:
                    return None
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'cancelled', phase = 'idle', progress = '',
                        progress_json = '{}', pending_json = NULL,
                        question = NULL, error_code = 'cancelled_by_user',
                        error_message = 'Cancelled by user.',
                        elapsed_seconds = ?, run_started_at = NULL,
                        deadline_at = NULL, completed_at = ?, updated_at = ?
                    WHERE id = ? AND status IN (
                        'queued', 'running', 'waiting_approval', 'waiting_user'
                    )
                    """,
                    (elapsed, now, now, job_id),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def approval_rejected(
        self,
        job_id: str,
        approval_id: str,
        *,
        placeholder_content: str,
        notification: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if (
                    row is None
                    or row["status"] != "waiting_approval"
                    or row["approval_id"] != approval_id
                ):
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'cancelled', phase = 'idle', progress = '',
                        progress_json = '{}', pending_json = NULL,
                        question = NULL, error_code = 'approval_rejected',
                        error_message = 'The approval request was rejected.',
                        elapsed_seconds = ?, run_started_at = NULL,
                        deadline_at = NULL, completed_at = ?, updated_at = ?
                    WHERE id = ? AND status = 'waiting_approval'
                      AND approval_id = ?
                    """,
                    (elapsed, now, now, job_id, approval_id),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                if notification:
                    insert_notification_row(conn, **notification)
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def approval_expired(
        self,
        job_id: str,
        approval_id: str,
        *,
        placeholder_content: str,
        notification: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if (
                    row is None
                    or row["status"] != "waiting_approval"
                    or row["approval_id"] != approval_id
                ):
                    return None
                job = dict(row)
                elapsed = _elapsed_with_running(job, now_dt)
                cursor = conn.execute(
                    """
                    UPDATE background_jobs
                    SET status = 'failed', phase = 'idle', progress = '',
                        progress_json = '{}', pending_json = NULL,
                        question = NULL, error_code = 'approval_expired',
                        error_message = 'The approval request expired.',
                        elapsed_seconds = ?, run_started_at = NULL,
                        deadline_at = NULL, completed_at = ?, updated_at = ?
                    WHERE id = ? AND status = 'waiting_approval'
                      AND approval_id = ?
                    """,
                    (elapsed, now, now, job_id, approval_id),
                )
                if cursor.rowcount == 0:
                    return None
                self._update_placeholder(
                    conn,
                    conversation_id=job["conversation_id"],
                    message_id=job["assistant_message_id"],
                    content=placeholder_content,
                    now=now,
                )
                if notification:
                    insert_notification_row(conn, **notification)
                updated = conn.execute(
                    "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                ).fetchone()
        return dict(updated) if updated is not None else None

    def retry_job(
        self,
        job_id: str,
        *,
        preserve_pending: bool,
        placeholder_content: str = "Background task queued for retry.",
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        try:
            with self.database.connect() as conn:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    row = conn.execute(
                        "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                    ).fetchone()
                    if row is None:
                        raise BackgroundJobNotFoundError(job_id)
                    job = dict(row)
                    if job["status"] not in RETRYABLE_STATUSES:
                        return None
                    active = conn.execute(
                        """
                        SELECT id FROM background_jobs
                        WHERE conversation_id = ? AND id != ? AND status IN (
                            'queued', 'running', 'waiting_approval',
                            'waiting_user'
                        )
                        """,
                        (job["conversation_id"], job_id),
                    ).fetchone()
                    if active is not None:
                        raise BackgroundJobExistsError(job["conversation_id"])
                    keep_pending = bool(
                        preserve_pending
                        and job["status"] == "needs_attention"
                        and job["phase"] in WRITE_PHASES
                    )
                    sets = [
                        "status = 'queued'",
                        "progress = ?",
                        "progress_json = '{}'",
                        "result = NULL",
                        "error_code = NULL",
                        "error_message = NULL",
                        "steps_used = 0",
                        "tool_calls_used = 0",
                        "retries_used = 0",
                        "elapsed_seconds = 0.0",
                        "run_started_at = NULL",
                        "deadline_at = NULL",
                        "completed_at = NULL",
                        "updated_at = ?",
                    ]
                    params: list[Any] = ["Background task queued.", now]
                    if not keep_pending:
                        sets.extend(
                            [
                                "phase = 'model'",
                                "pending_json = NULL",
                                "question = NULL",
                                "approval_id = NULL",
                            ]
                        )
                    params.append(job_id)
                    cursor = conn.execute(
                        f"""
                        UPDATE background_jobs SET {', '.join(sets)}
                        WHERE id = ? AND status IN (
                            'failed', 'needs_attention', 'cancelled'
                        )
                        """,
                        tuple(params),
                    )
                    if cursor.rowcount == 0:
                        return None
                    self._update_placeholder(
                        conn,
                        conversation_id=job["conversation_id"],
                        message_id=job["assistant_message_id"],
                        content=placeholder_content,
                        now=now,
                    )
                    updated = conn.execute(
                        "SELECT * FROM background_jobs WHERE id = ?", (job_id,)
                    ).fetchone()
            return dict(updated) if updated is not None else None
        except sqlite3.IntegrityError as exc:
            raise BackgroundJobExistsError(job_id) from exc

    # Internal helpers ---------------------------------------------------

    @staticmethod
    def _update_placeholder(
        conn: sqlite3.Connection,
        *,
        conversation_id: str,
        message_id: str,
        content: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE messages
            SET content = ?, updated_at = ?
            WHERE id = ? AND conversation_id = ?
            """,
            (content, now, message_id, conversation_id),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
