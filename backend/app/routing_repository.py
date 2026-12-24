"""SQLite persistence for routing mode, task routes and model health."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso


class RoutingRepository:
    """Parameterized storage for routing state and health metadata."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get_mode(self) -> dict[str, Any]:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT mode, manual_model_key, updated_at
                FROM routing_state WHERE id = 1
                """
            ).fetchone()
        if row is None:
            return {
                "mode": "auto",
                "manual_model_key": None,
                "updated_at": None,
            }
        return dict(row)

    def set_mode(self, mode: str, manual_model_key: str | None) -> dict[str, Any]:
        if mode not in {"auto", "manual"}:
            raise ValueError("Unsupported routing mode.")
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO routing_state (id, mode, manual_model_key, updated_at)
                    VALUES (1, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        mode = excluded.mode,
                        manual_model_key = excluded.manual_model_key,
                        updated_at = excluded.updated_at
                    """,
                    (mode, manual_model_key, now),
                )
        return self.get_mode()

    def get_task_route(self, task_category: str) -> list[str] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT model_keys FROM task_routes WHERE task_category = ?",
                (task_category,),
            ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(row["model_keys"])
        except (TypeError, json.JSONDecodeError):
            return None
        if not isinstance(data, list) or not all(
            isinstance(item, str) for item in data
        ):
            return None
        return list(data)

    def set_task_route(self, task_category: str, model_keys: list[str]) -> None:
        with self.database.connect() as conn:
            with conn:
                if not model_keys:
                    conn.execute(
                        "DELETE FROM task_routes WHERE task_category = ?",
                        (task_category,),
                    )
                    return
                conn.execute(
                    """
                    INSERT INTO task_routes (task_category, model_keys, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(task_category) DO UPDATE SET
                        model_keys = excluded.model_keys,
                        updated_at = excluded.updated_at
                    """,
                    (task_category, json.dumps(model_keys), utc_now_iso()),
                )

    def clear_conversation_overrides(self, model_keys: list[str]) -> int:
        """Clear conversation overrides that reference removed model keys."""
        cleaned = sorted({key for key in model_keys if isinstance(key, str)})
        if not cleaned:
            return 0
        placeholders = ", ".join("?" for _ in cleaned)
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    f"""
                    UPDATE conversations
                    SET override_model_key = NULL, updated_at = ?
                    WHERE override_model_key IN ({placeholders})
                    """,
                    (now, *cleaned),
                )
                return int(cursor.rowcount or 0)

    def get_health(self, model_key: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT model_key, last_result, last_latency_ms, last_success_at,
                       last_failure_at, last_error_code, consecutive_failures,
                       cooldown_until
                FROM model_health WHERE model_key = ?
                """,
                (model_key,),
            ).fetchone()
        return dict(row) if row is not None else None

    def record_failure(
        self,
        model_key: str,
        error_code: str,
        cooldown_seconds: int | None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        cooldown_until = None
        if cooldown_seconds is not None and cooldown_seconds > 0:
            cooldown_until = (
                datetime.now(timezone.utc) + timedelta(seconds=cooldown_seconds)
            ).isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO model_health (
                        model_key, last_result, last_latency_ms, last_success_at,
                        last_failure_at, last_error_code, consecutive_failures,
                        cooldown_until
                    )
                    VALUES (?, 'error', NULL, NULL, ?, ?, 1, ?)
                    ON CONFLICT(model_key) DO UPDATE SET
                        last_result = 'error',
                        last_failure_at = excluded.last_failure_at,
                        last_error_code = excluded.last_error_code,
                        consecutive_failures =
                            model_health.consecutive_failures + 1,
                        cooldown_until = excluded.cooldown_until
                    """,
                    (model_key, now, error_code, cooldown_until),
                )
        health = self.get_health(model_key)
        assert health is not None
        return health

    def record_success(self, model_key: str, latency_ms: int) -> dict[str, Any]:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO model_health (
                        model_key, last_result, last_latency_ms, last_success_at,
                        last_failure_at, last_error_code, consecutive_failures,
                        cooldown_until
                    )
                    VALUES (?, 'success', ?, ?, NULL, NULL, 0, NULL)
                    ON CONFLICT(model_key) DO UPDATE SET
                        last_result = 'success',
                        last_latency_ms = excluded.last_latency_ms,
                        last_success_at = excluded.last_success_at,
                        last_error_code = NULL,
                        consecutive_failures = 0,
                        cooldown_until = NULL
                    """,
                    (model_key, int(latency_ms), now),
                )
        health = self.get_health(model_key)
        assert health is not None
        return health
