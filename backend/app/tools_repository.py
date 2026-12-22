"""SQLite persistence for exact-argument tool approvals."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso

APPROVAL_STATUSES: tuple[str, ...] = (
    "pending",
    "approved",
    "rejected",
    "executed",
    "failed",
    "expired",
)


def canonical_arguments(arguments: dict[str, Any]) -> str:
    return json.dumps(
        arguments,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


class ToolApprovalsRepository:
    """Parameterized approval request storage and single-claim updates."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_approval(
        self,
        *,
        tool_name: str,
        tier: str,
        arguments: dict[str, Any],
        summary: str,
        expires_at: str,
        tainted: bool = False,
        timezone: str | None = None,
    ) -> dict[str, Any]:
        approval_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO tool_approvals
                        (id, tool_name, tier, arguments_json, summary, status,
                         created_at, expires_at, decided_at, executed_at,
                         error_code, tainted, timezone)
                    VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, NULL, NULL, NULL,
                            ?, ?)
                    """,
                    (
                        approval_id,
                        tool_name,
                        tier,
                        canonical_arguments(arguments),
                        summary,
                        now,
                        expires_at,
                        1 if tainted else 0,
                        timezone,
                    ),
                )
        record = self.get_approval(approval_id)
        if record is None:  # pragma: no cover - defensive
            raise RuntimeError("tool approval was not persisted")
        return record

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM tool_approvals WHERE id = ?", (approval_id,)
            ).fetchone()
        return _row(row)

    def list_approvals(
        self,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM tool_approvals {where}",
                params,
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT * FROM tool_approvals
                {where}
                ORDER BY
                    CASE status
                        WHEN 'pending' THEN 0
                        WHEN 'approved' THEN 1
                        ELSE 2
                    END,
                    created_at DESC,
                    rowid DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return (
            [dict(row) for row in rows],
            int(total_row["total"]) if total_row else 0,
        )

    def expire_stale(self, now_iso: str) -> int:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE tool_approvals
                    SET status = 'expired'
                    WHERE status IN ('pending', 'approved')
                      AND expires_at <= ?
                    """,
                    (now_iso,),
                )
                return int(cursor.rowcount)

    def decide(self, approval_id: str, status: str, decided_at: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE tool_approvals
                    SET status = ?, decided_at = ?
                    WHERE id = ? AND status = 'pending'
                    """,
                    (status, decided_at, approval_id),
                )
                return cursor.rowcount > 0

    def claim_execution(self, approval_id: str, executed_at: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE tool_approvals
                    SET executed_at = ?
                    WHERE id = ? AND status = 'approved'
                      AND executed_at IS NULL
                    """,
                    (executed_at, approval_id),
                )
                return cursor.rowcount > 0

    def finish_execution(
        self,
        approval_id: str,
        status: str,
        *,
        error_code: str | None = None,
    ) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE tool_approvals
                    SET status = ?, error_code = ?
                    WHERE id = ? AND status = 'approved'
                      AND executed_at IS NOT NULL
                    """,
                    (status, error_code, approval_id),
                )
                return cursor.rowcount > 0
