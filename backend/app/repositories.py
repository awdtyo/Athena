"""Parameterized repository classes for conversations, sessions and settings."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso


class ConversationNotFoundError(LookupError):
    """Raised when a conversation does not exist."""


class MessageNotFoundError(LookupError):
    """Raised when a message does not exist."""


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _row_to_message(row: sqlite3.Row) -> dict[str, Any]:
    message = dict(row)
    message["fallback_used"] = bool(message.get("fallback_used"))
    raw_context = message.pop("context_json", None)
    parsed_context: Any = None
    if isinstance(raw_context, str) and raw_context:
        try:
            parsed_context = json.loads(raw_context)
        except (TypeError, ValueError):
            parsed_context = None
    message["context"] = parsed_context if isinstance(parsed_context, dict) else None
    return message


def _derive_title(content: str) -> str:
    compact = " ".join(content.split())
    if not compact:
        return "New conversation"
    if len(compact) <= 60:
        return compact
    return compact[:60].rstrip() + "..."


class ConversationRepository:
    """Read/write conversations and messages with parameterized SQL."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_conversation(
        self, title: str | None = None, *, space_id: str | None = None
    ) -> dict[str, Any]:
        conversation_id = str(uuid4())
        now = utc_now_iso()
        clean_title = (title or "").strip()[:200] or "New conversation"
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO conversations
                        (id, title, created_at, updated_at, space_id)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (conversation_id, clean_title, now, now, space_id),
                )
        return {
            "id": conversation_id,
            "title": clean_title,
            "override_model_key": None,
            "space_id": space_id,
            "created_at": now,
            "updated_at": now,
        }

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT id, title, override_model_key, space_id, created_at,
                       updated_at
                FROM conversations WHERE id = ?
                """,
                (conversation_id,),
            ).fetchone()
        return _row_to_dict(row)

    def list_conversations(
        self, *, limit: int = 50, offset: int = 0, space_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            if space_id is None:
                rows = conn.execute(
                    """
                    SELECT id, title, override_model_key, space_id, created_at,
                           updated_at
                    FROM conversations
                    ORDER BY updated_at DESC, rowid DESC
                    LIMIT ? OFFSET ?
                    """,
                    (limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, title, override_model_key, space_id, created_at,
                           updated_at
                    FROM conversations
                    WHERE space_id = ?
                    ORDER BY updated_at DESC, rowid DESC
                    LIMIT ? OFFSET ?
                    """,
                    (space_id, limit, offset),
                ).fetchall()
        return [dict(row) for row in rows]

    def set_conversation_space(
        self, conversation_id: str, space_id: str | None
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE conversations
                    SET space_id = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (space_id, now, conversation_id),
                )
                if cursor.rowcount == 0:
                    return None
        return self.get_conversation(conversation_id)

    def set_conversation_override(
        self, conversation_id: str, model_key: str | None
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE conversations
                    SET override_model_key = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (model_key, now, conversation_id),
                )
                if cursor.rowcount == 0:
                    return None
        return self.get_conversation(conversation_id)

    def get_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, status, model_key,
                       provider_id, model_id, route_mode, task_category,
                       route_reason, fallback_used, context_json, created_at,
                       updated_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (conversation_id,),
            ).fetchall()
        return [_row_to_message(row) for row in rows]

    def get_message(self, message_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT id, conversation_id, role, content, status, model_key,
                       provider_id, model_id, route_mode, task_category,
                       route_reason, fallback_used, context_json, created_at,
                       updated_at
                FROM messages WHERE id = ?
                """,
                (message_id,),
            ).fetchone()
        return _row_to_message(row) if row is not None else None

    def start_assistant_message(
        self, conversation_id: str
    ) -> dict[str, Any]:
        """Persist a follow-up assistant placeholder without a new user message."""
        message_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                exists = conn.execute(
                    "SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)
                ).fetchone()
                if exists is None:
                    raise ConversationNotFoundError(conversation_id)
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status, created_at, updated_at)
                    VALUES (?, ?, 'assistant', '', 'streaming', ?, ?)
                    """,
                    (message_id, conversation_id, now, now),
                )
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conversation_id),
                )
        return {
            "id": message_id,
            "conversation_id": conversation_id,
            "role": "assistant",
            "content": "",
            "status": "streaming",
            "model_key": None,
            "provider_id": None,
            "model_id": None,
            "route_mode": None,
            "task_category": None,
            "route_reason": None,
            "fallback_used": False,
            "context": None,
            "created_at": now,
            "updated_at": now,
        }

    def get_completed_messages(
        self, conversation_id: str, *, limit: int
    ) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, status, model_key,
                       provider_id, model_id, route_mode, task_category,
                       route_reason, fallback_used, context_json, created_at,
                       updated_at
                FROM (
                    SELECT rowid AS _rowid, id, conversation_id, role, content,
                           status, model_key, provider_id, model_id, route_mode,
                           task_category, route_reason, fallback_used,
                           context_json, created_at, updated_at
                    FROM messages
                    WHERE conversation_id = ?
                      AND status = 'complete'
                      AND role IN ('user', 'assistant')
                      AND content <> ''
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                )
                ORDER BY created_at ASC, _rowid ASC
                """,
                (conversation_id, limit),
            ).fetchall()
        return [_row_to_message(row) for row in rows]

    def get_completed_history_window(
        self,
        conversation_id: str,
        *,
        recent_limit: int,
        older_limit: int = 40,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
        """Return recent messages, older messages for summarisation and older count."""
        with self.database.connect() as conn:
            recent_rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, status, model_key,
                       provider_id, model_id, route_mode, task_category,
                       route_reason, fallback_used, context_json, created_at,
                       updated_at
                FROM (
                    SELECT rowid AS _rowid, id, conversation_id, role, content,
                           status, model_key, provider_id, model_id, route_mode,
                           task_category, route_reason, fallback_used,
                           context_json, created_at, updated_at
                    FROM messages
                    WHERE conversation_id = ?
                      AND status = 'complete'
                      AND role IN ('user', 'assistant')
                      AND content <> ''
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                )
                ORDER BY created_at ASC, _rowid ASC
                """,
                (conversation_id, recent_limit),
            ).fetchall()
            count_row = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM messages
                WHERE conversation_id = ?
                  AND status = 'complete'
                  AND role IN ('user', 'assistant')
                  AND content <> ''
                """,
                (conversation_id,),
            ).fetchone()
            total = int(count_row["total"]) if count_row else 0
            older_count = max(0, total - len(recent_rows))
            older_rows: list[sqlite3.Row] = []
            if older_count > 0:
                older_rows = conn.execute(
                    """
                    SELECT id, conversation_id, role, content, status, model_key,
                           provider_id, model_id, route_mode, task_category,
                           route_reason, fallback_used, context_json, created_at,
                           updated_at
                    FROM (
                        SELECT rowid AS _rowid, id, conversation_id, role,
                               content, status, model_key, provider_id, model_id,
                               route_mode, task_category, route_reason,
                               fallback_used, context_json, created_at, updated_at
                        FROM messages
                        WHERE conversation_id = ?
                          AND status = 'complete'
                          AND role IN ('user', 'assistant')
                          AND content <> ''
                        ORDER BY created_at DESC, rowid DESC
                        LIMIT ? OFFSET ?
                    )
                    ORDER BY created_at ASC, _rowid ASC
                    """,
                    (conversation_id, older_limit, len(recent_rows)),
                ).fetchall()
        return (
            [_row_to_message(row) for row in recent_rows],
            [_row_to_message(row) for row in older_rows],
            older_count,
        )

    def add_message(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
        status: str = "complete",
        model_key: str | None = None,
        provider_id: str | None = None,
        model_id: str | None = None,
        route_mode: str | None = None,
        task_category: str | None = None,
        route_reason: str | None = None,
        fallback_used: bool = False,
    ) -> dict[str, Any]:
        message_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                exists = conn.execute(
                    "SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)
                ).fetchone()
                if exists is None:
                    raise ConversationNotFoundError(conversation_id)
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status, model_key,
                         provider_id, model_id, route_mode, task_category,
                         route_reason, fallback_used, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        message_id,
                        conversation_id,
                        role,
                        content,
                        status,
                        model_key,
                        provider_id,
                        model_id,
                        route_mode,
                        task_category,
                        route_reason,
                        int(fallback_used),
                        now,
                        now,
                    ),
                )
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conversation_id),
                )
        return {
            "id": message_id,
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "status": status,
            "model_key": model_key,
            "provider_id": provider_id,
            "model_id": model_id,
            "route_mode": route_mode,
            "task_category": task_category,
            "route_reason": route_reason,
            "fallback_used": bool(fallback_used),
            "context": None,
            "created_at": now,
            "updated_at": now,
        }

    def start_user_and_assistant_turn(
        self, conversation_id: str, content: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Persist a user message and an assistant streaming placeholder atomically."""
        now = utc_now_iso()
        user_id = str(uuid4())
        assistant_id = str(uuid4())
        with self.database.connect() as conn:
            with conn:
                conversation = conn.execute(
                    "SELECT title FROM conversations WHERE id = ?", (conversation_id,)
                ).fetchone()
                if conversation is None:
                    raise ConversationNotFoundError(conversation_id)
                title = conversation["title"]
                if title == "New conversation":
                    title = _derive_title(content)
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status, created_at, updated_at)
                    VALUES (?, ?, 'user', ?, 'complete', ?, ?)
                    """,
                    (user_id, conversation_id, content, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status, created_at, updated_at)
                    VALUES (?, ?, 'assistant', '', 'streaming', ?, ?)
                    """,
                    (assistant_id, conversation_id, now, now),
                )
                conn.execute(
                    "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (title, now, conversation_id),
                )
        base = {
            "model_key": None,
            "provider_id": None,
            "model_id": None,
            "route_mode": None,
            "task_category": None,
            "route_reason": None,
            "fallback_used": False,
            "context": None,
        }
        return (
            {
                "id": user_id,
                "conversation_id": conversation_id,
                "role": "user",
                "content": content,
                "status": "complete",
                **base,
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": assistant_id,
                "conversation_id": conversation_id,
                "role": "assistant",
                "content": "",
                "status": "streaming",
                **base,
                "created_at": now,
                "updated_at": now,
            },
        )

    def update_message(
        self,
        message_id: str,
        *,
        content: str,
        status: str,
        model_key: str | None = None,
        provider_id: str | None = None,
        model_id: str | None = None,
        route_mode: str | None = None,
        task_category: str | None = None,
        route_reason: str | None = None,
        fallback_used: bool = False,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        context_json = (
            json.dumps(context, ensure_ascii=False, default=str)
            if context is not None
            else None
        )
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE messages
                    SET content = ?, status = ?, model_key = ?, provider_id = ?,
                        model_id = ?, route_mode = ?, task_category = ?,
                        route_reason = ?, fallback_used = ?,
                        context_json = COALESCE(?, context_json), updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        content,
                        status,
                        model_key,
                        provider_id,
                        model_id,
                        route_mode,
                        task_category,
                        route_reason,
                        int(fallback_used),
                        context_json,
                        now,
                        message_id,
                    ),
                )
                if cursor.rowcount == 0:
                    raise MessageNotFoundError(message_id)
                row = conn.execute(
                    """
                    SELECT id, conversation_id, role, content, status, model_key,
                           provider_id, model_id, route_mode, task_category,
                           route_reason, fallback_used, context_json, created_at,
                           updated_at
                    FROM messages WHERE id = ?
                    """,
                    (message_id,),
                ).fetchone()
                if row is not None:
                    conn.execute(
                        "UPDATE conversations SET updated_at = ? WHERE id = ?",
                        (now, row["conversation_id"]),
                    )
        assert row is not None
        return _row_to_message(row)

    def recover_interrupted_messages(self) -> int:
        """Mark stale in-progress streaming messages from a previous run as error."""
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE messages
                    SET status = 'error', updated_at = ?
                    WHERE status = 'streaming'
                    """,
                    (now,),
                )
        return int(cursor.rowcount)


class SessionRepository:
    """Server-side opaque session storage (SHA-256 hashes only)."""

    _COLUMNS = (
        "token_hash, created_at, expires_at, device_id, device_name, "
        "user_agent, ip_prefix, last_seen_at"
    )

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_session(
        self,
        token_hash: str,
        expires_at: str,
        *,
        device_id: str | None = None,
        device_name: str | None = None,
        user_agent: str | None = None,
        ip_prefix: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO sessions (
                        token_hash, created_at, expires_at, device_id,
                        device_name, user_agent, ip_prefix, last_seen_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        token_hash,
                        now,
                        expires_at,
                        device_id,
                        device_name,
                        user_agent,
                        ip_prefix,
                        now,
                    ),
                )
        return {
            "token_hash": token_hash,
            "created_at": now,
            "expires_at": expires_at,
            "device_id": device_id,
            "device_name": device_name,
            "user_agent": user_agent,
            "ip_prefix": ip_prefix,
            "last_seen_at": now,
        }

    def get_valid_session(self, token_hash: str) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "DELETE FROM sessions WHERE expires_at <= ?", (now,)
                )
                row = conn.execute(
                    f"""
                    SELECT {self._COLUMNS}
                    FROM sessions
                    WHERE token_hash = ? AND expires_at > ?
                    """,
                    (token_hash, now),
                ).fetchone()
        return _row_to_dict(row)

    def list_valid_sessions(self) -> list[dict[str, Any]]:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "DELETE FROM sessions WHERE expires_at <= ?", (now,)
                )
                rows = conn.execute(
                    f"""
                    SELECT {self._COLUMNS}
                    FROM sessions
                    WHERE expires_at > ?
                    ORDER BY COALESCE(last_seen_at, created_at) DESC
                    """,
                    (now,),
                ).fetchall()
        return [dict(row) for row in rows]

    def touch_session(
        self, token_hash: str, expires_at: str, *, last_seen_at: str | None = None
    ) -> None:
        seen = last_seen_at or utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE sessions
                    SET expires_at = ?, last_seen_at = ?
                    WHERE token_hash = ?
                    """,
                    (expires_at, seen, token_hash),
                )

    def update_device_metadata(
        self,
        token_hash: str,
        *,
        device_id: str,
        device_name: str | None = None,
        ip_prefix: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE sessions
                    SET device_id = ?,
                        device_name = COALESCE(?, device_name),
                        ip_prefix = COALESCE(?, ip_prefix),
                        user_agent = COALESCE(?, user_agent)
                    WHERE token_hash = ?
                    """,
                    (device_id, device_name, ip_prefix, user_agent, token_hash),
                )

    def set_device_name(self, token_hash: str, device_name: str) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "UPDATE sessions SET device_name = ? WHERE token_hash = ?",
                    (device_name, token_hash),
                )

    def delete_session(self, token_hash: str) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "DELETE FROM sessions WHERE token_hash = ?", (token_hash,)
                )

    def delete_session_if_exists(self, token_hash: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM sessions WHERE token_hash = ?", (token_hash,)
                )
        return bool(cursor.rowcount)

    def delete_sessions_except(self, token_hash: str) -> int:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM sessions WHERE token_hash != ?", (token_hash,)
                )
        return int(cursor.rowcount)

    def delete_expired_sessions(self) -> int:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM sessions WHERE expires_at <= ?", (now,)
                )
        return int(cursor.rowcount)


class AppSettingsRepository:
    """Simple key/value store for small application-level settings."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get(self, key: str) -> str | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?", (key,)
            ).fetchone()
        return str(row["value"]) if row is not None else None

    def set(self, key: str, value: str) -> None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_at = excluded.updated_at
                    """,
                    (key, value, now),
                )
