"""SQLite persistence for search quotas, cache entries and circuit state."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


class SearchRepository:
    """Usage counters, cache entries and provider circuit breaker state."""

    def __init__(self, database: Database) -> None:
        self.database = database

    # -- usage ---------------------------------------------------------
    def increment_usage(
        self, provider: str, *, now: datetime | None = None
    ) -> dict[str, int]:
        current = now or _now()
        day_key = current.strftime("%Y-%m-%d")
        month_key = current.strftime("%Y-%m")
        stamp = current.isoformat()
        with self.database.connect() as conn:
            with conn:
                for period, key in (("day", day_key), ("month", month_key)):
                    conn.execute(
                        """
                        INSERT INTO search_usage
                            (provider, period, period_key, used, updated_at)
                        VALUES (?, ?, ?, 1, ?)
                        ON CONFLICT(provider, period, period_key) DO UPDATE SET
                            used = used + 1,
                            updated_at = excluded.updated_at
                        """,
                        (provider, period, key, stamp),
                    )
        return self.usage_counts(provider, now=current)

    def usage_counts(
        self, provider: str, *, now: datetime | None = None
    ) -> dict[str, int]:
        current = now or _now()
        day_key = current.strftime("%Y-%m-%d")
        month_key = current.strftime("%Y-%m")
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT period, period_key, used
                FROM search_usage
                WHERE provider = ? AND period_key IN (?, ?)
                """,
                (provider, day_key, month_key),
            ).fetchall()
        result = {"day": 0, "month": 0}
        for row in rows:
            if row["period"] in result:
                result[row["period"]] = int(row["used"])
        return result

    # -- cache ---------------------------------------------------------
    def get_cache(self, cache_key: str) -> Any | None:
        now = _now()
        with self.database.connect() as conn:
            with conn:
                row = conn.execute(
                    "SELECT * FROM search_cache WHERE cache_key = ?",
                    (cache_key,),
                ).fetchone()
                if row is None:
                    return None
                expires = _parse_time(row["expires_at"])
                if expires is not None and expires <= now:
                    conn.execute(
                        "DELETE FROM search_cache WHERE cache_key = ?",
                        (cache_key,),
                    )
                    return None
                conn.execute(
                    """
                    UPDATE search_cache
                    SET hit_count = hit_count + 1
                    WHERE cache_key = ?
                    """,
                    (cache_key,),
                )
        try:
            return json.loads(row["value_json"])
        except (TypeError, ValueError):
            return None

    def set_cache(
        self,
        cache_key: str,
        kind: str,
        value: Any,
        *,
        ttl_seconds: int,
        max_entries: int,
        max_value_chars: int,
    ) -> bool:
        if ttl_seconds <= 0:
            return False
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            return False
        if len(encoded) > max_value_chars:
            return False
        now = _now()
        created = now.isoformat()
        expires = datetime.fromtimestamp(
            now.timestamp() + ttl_seconds, tz=timezone.utc
        ).isoformat()
        with self.database.connect() as conn:
            with conn:
                conn.execute("DELETE FROM search_cache WHERE expires_at <= ?", (created,))
                conn.execute(
                    """
                    INSERT INTO search_cache
                        (cache_key, kind, value_json, size_chars, created_at,
                         expires_at, hit_count)
                    VALUES (?, ?, ?, ?, ?, ?, 0)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        kind = excluded.kind,
                        value_json = excluded.value_json,
                        size_chars = excluded.size_chars,
                        created_at = excluded.created_at,
                        expires_at = excluded.expires_at,
                        hit_count = 0
                    """,
                    (
                        cache_key,
                        kind,
                        encoded,
                        len(encoded),
                        created,
                        expires,
                    ),
                )
                count_row = conn.execute(
                    "SELECT COUNT(*) AS total FROM search_cache"
                ).fetchone()
                total = int(count_row["total"]) if count_row else 0
                if total > max_entries:
                    excess = total - max_entries
                    conn.execute(
                        """
                        DELETE FROM search_cache
                        WHERE cache_key IN (
                            SELECT cache_key FROM search_cache
                            ORDER BY created_at ASC, cache_key ASC
                            LIMIT ?
                        )
                        """,
                        (excess,),
                    )
        return True

    def cache_stats(self) -> dict[str, int]:
        now = _now().isoformat()
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS entries,
                       COALESCE(SUM(size_chars), 0) AS size_chars,
                       COALESCE(SUM(hit_count), 0) AS hits
                FROM search_cache
                WHERE expires_at > ?
                """,
                (now,),
            ).fetchone()
        return {
            "entries": int(row["entries"]) if row else 0,
            "size_chars": int(row["size_chars"]) if row else 0,
            "hits": int(row["hits"]) if row else 0,
        }

    def clear_cache(self, kind: str | None = None) -> int:
        with self.database.connect() as conn:
            with conn:
                if kind is None:
                    cursor = conn.execute("DELETE FROM search_cache")
                else:
                    cursor = conn.execute(
                        "DELETE FROM search_cache WHERE kind = ?", (kind,)
                    )
                return int(cursor.rowcount or 0)

    # -- provider circuit state ---------------------------------------
    def get_provider_state(self, provider: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM search_provider_state WHERE provider = ?",
                (provider,),
            ).fetchone()
        return _row(row)

    def record_provider_success(self, provider: str) -> None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO search_provider_state
                        (provider, failure_count, open_until,
                         last_error_code, last_error_at, updated_at)
                    VALUES (?, 0, NULL, NULL, NULL, ?)
                    ON CONFLICT(provider) DO UPDATE SET
                        failure_count = 0,
                        open_until = NULL,
                        last_error_code = NULL,
                        last_error_at = NULL,
                        updated_at = excluded.updated_at
                    """,
                    (provider, now),
                )

    def record_provider_failure(
        self,
        provider: str,
        error_code: str,
        *,
        failure_threshold: int,
        cooldown_seconds: int,
    ) -> dict[str, Any]:
        now = _now()
        stamp = now.isoformat()
        with self.database.connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT * FROM search_provider_state WHERE provider = ?",
                    (provider,),
                ).fetchone()
                failures = (
                    int(existing["failure_count"] or 0) + 1
                    if existing is not None
                    else 1
                )
                open_until = existing["open_until"] if existing else None
                if failures >= max(1, failure_threshold):
                    open_until = datetime.fromtimestamp(
                        now.timestamp() + max(1, cooldown_seconds),
                        tz=timezone.utc,
                    ).isoformat()
                conn.execute(
                    """
                    INSERT INTO search_provider_state
                        (provider, failure_count, open_until,
                         last_error_code, last_error_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(provider) DO UPDATE SET
                        failure_count = excluded.failure_count,
                        open_until = excluded.open_until,
                        last_error_code = excluded.last_error_code,
                        last_error_at = excluded.last_error_at,
                        updated_at = excluded.updated_at
                    """,
                    (
                        provider,
                        failures,
                        open_until,
                        error_code,
                        stamp,
                        stamp,
                    ),
                )
        return self.circuit_status(provider)

    def circuit_status(self, provider: str, *, now: datetime | None = None) -> dict[str, Any]:
        current = now or _now()
        state = self.get_provider_state(provider)
        if state is None:
            return {
                "provider": provider,
                "open": False,
                "failure_count": 0,
                "open_until": None,
                "last_error_code": None,
                "last_error_at": None,
            }
        open_until = _parse_time(state.get("open_until"))
        return {
            "provider": provider,
            "open": bool(open_until is not None and open_until > current),
            "failure_count": int(state.get("failure_count") or 0),
            "open_until": state.get("open_until") if open_until and open_until > current else None,
            "last_error_code": state.get("last_error_code"),
            "last_error_at": state.get("last_error_at"),
        }
