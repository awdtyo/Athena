"""SQLite persistence for chat tool calls and their approval/result metadata."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso

_UPDATE_COLUMNS = frozenset(
    {
        "status",
        "result_json",
        "result_summary",
        "error_code",
        "approval_id",
        "sources_json",
        "updated_at",
    }
)


def _json_or_none(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(value: Any, default: Any) -> Any:
    if not isinstance(value, str) or not value:
        return default
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed is not None else default


def serialize_call(row: dict[str, Any]) -> dict[str, Any]:
    """Return a safe public representation of a persisted tool call."""
    sources = _loads(row.get("sources_json"), [])
    if not isinstance(sources, list):
        sources = []
    result = _loads(row.get("result_json"), None)
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "user_message_id": row["user_message_id"],
        "assistant_message_id": row["assistant_message_id"],
        "tool_call_id": row["provider_call_id"],
        "round_index": int(row["round_index"]),
        "tool_name": row["tool_name"],
        "tier": row["tier"],
        "arguments": _loads(row.get("arguments_json"), {}),
        "status": row["status"],
        "result": result,
        "summary": row.get("result_summary") or "",
        "error_code": row.get("error_code"),
        "approval_id": row.get("approval_id"),
        "sources": [item for item in sources if isinstance(item, dict)],
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


class ChatToolCallsRepository:
    """Parameterized storage for chat tool call lifecycle and source metadata."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_call(
        self,
        *,
        conversation_id: str,
        user_message_id: str,
        assistant_message_id: str,
        provider_call_id: str,
        round_index: int,
        tool_name: str,
        tier: str,
        arguments: dict[str, Any],
        status: str = "running",
        approval_id: str | None = None,
        sources: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        call_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO chat_tool_calls
                        (id, conversation_id, user_message_id,
                         assistant_message_id, provider_call_id, round_index,
                         tool_name, tier, arguments_json, status,
                         result_json, result_summary, error_code, approval_id,
                         sources_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '', NULL,
                            ?, ?, ?, ?)
                    """,
                    (
                        call_id,
                        conversation_id,
                        user_message_id,
                        assistant_message_id,
                        provider_call_id,
                        round_index,
                        tool_name,
                        tier,
                        json.dumps(arguments, ensure_ascii=False, sort_keys=True),
                        status,
                        approval_id,
                        json.dumps(sources or [], ensure_ascii=False),
                        now,
                        now,
                    ),
                )
        record = self.get_call(call_id)
        if record is None:  # pragma: no cover - defensive
            raise RuntimeError("chat tool call was not persisted")
        return record

    def get_call(self, call_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM chat_tool_calls WHERE id = ?", (call_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def get_by_approval_id(self, approval_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM chat_tool_calls WHERE approval_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (approval_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def list_for_conversation(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM chat_tool_calls
                WHERE conversation_id = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (conversation_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_call(self, call_id: str, **fields: Any) -> dict[str, Any] | None:
        unknown = set(fields) - _UPDATE_COLUMNS
        if unknown:
            raise ValueError("Unsupported chat tool call field update.")
        updates = dict(fields)
        if "result_json" in updates:
            updates["result_json"] = _json_or_none(updates["result_json"])
        if "sources_json" in updates:
            updates["sources_json"] = _json_or_none(updates["sources_json"]) or "[]"
        updates["updated_at"] = utc_now_iso()
        assignments = ", ".join(f"{column} = ?" for column in updates)
        params = [*updates.values(), call_id]
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    f"UPDATE chat_tool_calls SET {assignments} WHERE id = ?",
                    params,
                )
                if cursor.rowcount == 0:
                    return None
        return self.get_call(call_id)

    def link_approval(self, approval_id: str, call_id: str) -> dict[str, Any] | None:
        return self.update_call(
            call_id,
            approval_id=approval_id,
            status="pending_approval",
        )

    def count_web_searches_between(self, start_iso: str, end_iso: str) -> int:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM chat_tool_calls
                WHERE tool_name = 'web_search'
                  AND status IN ('completed', 'failed')
                  AND created_at >= ? AND created_at < ?
                """,
                (start_iso, end_iso),
            ).fetchone()
        return int(row["total"]) if row is not None else 0

    def recover_interrupted_calls(self) -> int:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE chat_tool_calls
                    SET status = 'failed', error_code = 'interrupted',
                        updated_at = ?
                    WHERE status = 'running'
                    """,
                    (now,),
                )
                return int(cursor.rowcount)
