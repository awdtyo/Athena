"""Persistence for durable chat jobs, events, drafts and handoff state."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso


class ChatJobNotFoundError(LookupError):
    """Raised when a chat job does not exist."""


class ChatJobRepository:
    """SQLite repository for server-owned generation jobs and related state."""

    def __init__(self, database: Database) -> None:
        self.database = database

    # Jobs ---------------------------------------------------------------

    def create_job(
        self,
        *,
        conversation_id: str,
        user_message_id: str,
        assistant_message_id: str,
    ) -> dict[str, Any]:
        job_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO chat_jobs
                        (id, conversation_id, user_message_id,
                         assistant_message_id, status, last_seq,
                         created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'running', 0, ?, ?)
                    """,
                    (
                        job_id,
                        conversation_id,
                        user_message_id,
                        assistant_message_id,
                        now,
                        now,
                    ),
                )
        return self.get_job(job_id)  # type: ignore[return-value]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM chat_jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def get_job_by_assistant_message(
        self, assistant_message_id: str
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM chat_jobs
                WHERE assistant_message_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT 1
                """,
                (assistant_message_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def list_running_jobs(self) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chat_jobs WHERE status = 'running'"
            ).fetchall()
        return [dict(row) for row in rows]

    def set_job_status(
        self,
        job_id: str,
        status: str,
        *,
        error_code: str | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        completed_at = now if status in {"complete", "failed", "cancelled"} else None
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE chat_jobs
                    SET status = ?, error_code = ?, updated_at = ?,
                        completed_at = COALESCE(?, completed_at)
                    WHERE id = ?
                    """,
                    (status, error_code, now, completed_at, job_id),
                )
        return self.get_job(job_id)

    def append_event(
        self, job_id: str, event: str, data: dict[str, Any]
    ) -> int:
        now = utc_now_iso()
        encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT last_seq FROM chat_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None:
                    raise ChatJobNotFoundError(job_id)
                seq = int(row["last_seq"]) + 1
                conn.execute(
                    """
                    INSERT INTO chat_job_events
                        (job_id, seq, event, data_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (job_id, seq, event, encoded, now),
                )
                conn.execute(
                    """
                    UPDATE chat_jobs
                    SET last_seq = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (seq, now, job_id),
                )
        return seq

    def append_event_batch(
        self,
        job_id: str,
        events: list[tuple[int, str, dict[str, Any]]],
        *,
        progress: tuple[str, str] | None = None,
    ) -> None:
        """Persist a batch of sequenced events and optional message progress.

        All writes happen in one SQLite transaction so multiple streaming
        deltas share a single commit/fsync.
        """
        if not events and progress is None:
            return
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT last_seq FROM chat_jobs WHERE id = ?", (job_id,)
                ).fetchone()
                if row is None:
                    raise ChatJobNotFoundError(job_id)
                previous_seq = int(row["last_seq"])
                if events:
                    expected = previous_seq + 1
                    next_expected = expected + len(events)
                    first_seq = events[0][0]
                    if first_seq != expected:
                        raise ValueError(
                            f"event batch starts at {first_seq}, expected {expected}"
                        )
                    for seq, _, _ in events:
                        if seq != expected:
                            raise ValueError("event batch sequence is not contiguous")
                        expected += 1
                    conn.executemany(
                        """
                        INSERT INTO chat_job_events
                            (job_id, seq, event, data_json, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        [
                            (
                                job_id,
                                seq,
                                event,
                                json.dumps(
                                    data,
                                    ensure_ascii=False,
                                    separators=(",", ":"),
                                ),
                                now,
                            )
                            for seq, event, data in events
                        ],
                    )
                    conn.execute(
                        """
                        UPDATE chat_jobs
                        SET last_seq = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (next_expected - 1, now, job_id),
                    )
                if progress is not None:
                    assistant_message_id, content = progress
                    conn.execute(
                        """
                        UPDATE messages
                        SET content = ?, updated_at = ?
                        WHERE id = ? AND status = 'streaming'
                        """,
                        (content, now, assistant_message_id),
                    )

    def list_events(
        self, job_id: str, *, after_seq: int = 0
    ) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT seq, event, data_json, created_at
                FROM chat_job_events
                WHERE job_id = ? AND seq > ?
                ORDER BY seq ASC
                """,
                (job_id, after_seq),
            ).fetchall()
        events: list[dict[str, Any]] = []
        for row in rows:
            try:
                data = json.loads(row["data_json"])
            except (TypeError, ValueError):
                data = {}
            events.append(
                {
                    "seq": int(row["seq"]),
                    "event": row["event"],
                    "data": data,
                    "created_at": row["created_at"],
                }
            )
        return events

    def update_message_progress(
        self, assistant_message_id: str, content: str
    ) -> None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE messages
                    SET content = ?, updated_at = ?
                    WHERE id = ? AND status = 'streaming'
                    """,
                    (content, now, assistant_message_id),
                )

    def delete_messages(self, message_ids: list[str]) -> None:
        if not message_ids:
            return
        placeholders = ",".join("?" for _ in message_ids)
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    f"DELETE FROM messages WHERE id IN ({placeholders})",
                    tuple(message_ids),
                )

    # Idempotency --------------------------------------------------------

    def get_idempotency(
        self, conversation_id: str, idempotency_key: str
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT conversation_id, idempotency_key, user_message_id,
                       assistant_message_id, job_id, created_at
                FROM message_idempotency
                WHERE conversation_id = ? AND idempotency_key = ?
                """,
                (conversation_id, idempotency_key),
            ).fetchone()
        return dict(row) if row is not None else None

    def create_idempotency(
        self,
        *,
        conversation_id: str,
        idempotency_key: str,
        user_message_id: str,
        assistant_message_id: str,
        job_id: str | None,
    ) -> bool:
        now = utc_now_iso()
        try:
            with self.database.connect() as conn:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO message_idempotency
                            (conversation_id, idempotency_key,
                             user_message_id, assistant_message_id,
                             job_id, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            conversation_id,
                            idempotency_key,
                            user_message_id,
                            assistant_message_id,
                            job_id,
                            now,
                        ),
                    )
            return True
        except sqlite3.IntegrityError:
            return False

    # Drafts -------------------------------------------------------------

    def get_draft(self, conversation_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT conversation_id, content, updated_at
                FROM conversation_drafts WHERE conversation_id = ?
                """,
                (conversation_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def set_draft(self, conversation_id: str, content: str) -> dict[str, Any]:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO conversation_drafts
                        (conversation_id, content, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(conversation_id) DO UPDATE SET
                        content = excluded.content,
                        updated_at = excluded.updated_at
                    """,
                    (conversation_id, content, now),
                )
        return {
            "conversation_id": conversation_id,
            "content": content,
            "updated_at": now,
        }

    def delete_draft(self, conversation_id: str) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "DELETE FROM conversation_drafts WHERE conversation_id = ?",
                    (conversation_id,),
                )

    # UI handoff state ---------------------------------------------------

    def get_ui_state(self, key: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT value FROM ui_state WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        try:
            value = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    def set_ui_state(self, key: str, value: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO ui_state (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_at = excluded.updated_at
                    """,
                    (key, encoded, now),
                )
        return value
