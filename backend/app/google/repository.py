"""SQLite persistence for Google OAuth states, audit events and consent.

Only hashed OAuth state values are stored. Audit metadata is restricted to
safe scalar/list fields and sensitive keys are dropped defensively.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from backend.app.db import Database
from backend.app.google.errors import GoogleValidationError
from backend.app.time_utils import utc_now_iso

SERVICES = ("gmail", "calendar", "classroom", "drive", "tasks")
AUDIT_STATUSES = ("success", "failure", "denied", "pending")

_SENSITIVE_KEY_PARTS = (
    "token",
    "secret",
    "password",
    "authorization",
    "verifier",
    "body",
    "content",
    "query",
    "email",
    "subject",
    "description",
    "note",
    "text",
    "prompt",
    "message",
    "url",
    "code",
)


def _safe_metadata(value: Any, *, depth: int = 0) -> Any:
    """Drop sensitive keys and bound safe metadata to small JSON values."""
    if depth > 4:
        return None
    if value is None or isinstance(value, (bool, int, float)):
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            return None
        return value
    if isinstance(value, str):
        return value[:200]
    if isinstance(value, (list, tuple)):
        cleaned = [
            _safe_metadata(item, depth=depth + 1)
            for item in list(value)[:50]
        ]
        return [item for item in cleaned if item is not None]
    if isinstance(value, dict):
        cleaned_dict: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str) or not key.isidentifier():
                continue
            lowered = key.lower()
            if any(part in lowered for part in _SENSITIVE_KEY_PARTS):
                continue
            cleaned = _safe_metadata(item, depth=depth + 1)
            if cleaned is not None:
                cleaned_dict[key] = cleaned
        return cleaned_dict
    return None


def _serialize_metadata(metadata: dict[str, Any] | None) -> str:
    cleaned = _safe_metadata(metadata or {}, depth=0)
    if not isinstance(cleaned, dict):
        cleaned = {}
    encoded = json.dumps(cleaned, ensure_ascii=False)
    if len(encoded) > 4000:
        encoded = json.dumps({"truncated": True})
    return encoded


def _parse_metadata(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str):
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


class GoogleRepository:
    """Parameterized persistence for Google OAuth states and audit actions."""

    CONSENT_KEY_PREFIX = "google_consent_"

    def __init__(self, database: Database) -> None:
        self.database = database

    # ------------------------------------------------------------------
    # OAuth state (single-use, hashed, short lived)
    # ------------------------------------------------------------------

    def create_oauth_state(
        self,
        *,
        state_hash: str,
        code_verifier: str,
        scopes: list[str],
        redirect_uri: str,
        expires_at: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO google_oauth_states (
                        state_hash, code_verifier, scopes, redirect_uri,
                        created_at, expires_at, used_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, NULL)
                    """,
                    (
                        state_hash,
                        code_verifier,
                        " ".join(scopes),
                        redirect_uri,
                        now,
                        expires_at,
                    ),
                )
        return {
            "state_hash": state_hash,
            "scopes": list(scopes),
            "redirect_uri": redirect_uri,
            "created_at": now,
            "expires_at": expires_at,
        }

    def claim_oauth_state(
        self, state_hash: str, *, now: str | None = None
    ) -> dict[str, Any] | None:
        """Atomically consume a valid, unexpired OAuth state exactly once."""
        current = now or utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                row = conn.execute(
                    """
                    SELECT state_hash, code_verifier, scopes, redirect_uri,
                           created_at, expires_at, used_at
                    FROM google_oauth_states
                    WHERE state_hash = ?
                      AND used_at IS NULL
                      AND expires_at > ?
                    """,
                    (state_hash, current),
                ).fetchone()
                if row is None:
                    return None
                cursor = conn.execute(
                    """
                    UPDATE google_oauth_states
                    SET used_at = ?
                    WHERE state_hash = ? AND used_at IS NULL
                    """,
                    (current, state_hash),
                )
                if cursor.rowcount != 1:
                    return None
        record = dict(row)
        record["scopes"] = [
            item for item in str(record.get("scopes") or "").split() if item
        ]
        return record

    def delete_expired_oauth_states(self, *, now: str | None = None) -> int:
        current = now or utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    DELETE FROM google_oauth_states
                    WHERE expires_at <= ? OR used_at IS NOT NULL
                    """,
                    (current,),
                )
        return int(cursor.rowcount)

    # ------------------------------------------------------------------
    # Consent flags stored in app_settings
    # ------------------------------------------------------------------

    def _consent_key(self, service: str) -> str:
        if service not in SERVICES:
            raise GoogleValidationError("Unknown Google service.")
        return f"{self.CONSENT_KEY_PREFIX}{service}"

    def get_consent(self, service: str) -> bool:
        key = self._consent_key(service)
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?", (key,)
            ).fetchone()
        return bool(row is not None and str(row["value"]).lower() == "true")

    def set_consent(self, service: str, granted: bool) -> bool:
        key = self._consent_key(service)
        now = utc_now_iso()
        value = "true" if granted else "false"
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
        return granted

    def consent_map(self) -> dict[str, bool]:
        return {service: self.get_consent(service) for service in SERVICES}

    # ------------------------------------------------------------------
    # Audit log
    # ------------------------------------------------------------------

    def add_audit(
        self,
        *,
        action: str,
        service: str,
        status: str,
        error_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(action, str) or not action.strip() or len(action) > 100:
            raise ValueError("audit action must be a short non-empty string")
        clean_service = service if service in SERVICES else "account"
        clean_status = status if status in AUDIT_STATUSES else "failure"
        clean_error = (
            error_code[:80]
            if isinstance(error_code, str) and error_code.strip()
            else None
        )
        now = utc_now_iso()
        encoded = _serialize_metadata(metadata)
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO google_audit_log (
                        action, service, status, error_code, metadata_json,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        action.strip()[:100],
                        clean_service,
                        clean_status,
                        clean_error,
                        encoded,
                        now,
                    ),
                )
                audit_id = int(cursor.lastrowid)
        return {
            "id": audit_id,
            "action": action.strip()[:100],
            "service": clean_service,
            "status": clean_status,
            "error_code": clean_error,
            "metadata": _parse_metadata(encoded),
            "created_at": now,
        }

    def list_audit(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        service: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        clean_service: str | None = None
        if service is not None:
            if service not in SERVICES:
                raise GoogleValidationError("Unknown Google service.")
            clean_service = service
        where = ""
        params: list[Any] = []
        if clean_service is not None:
            where = "WHERE service = ?"
            params.append(clean_service)
        with self.database.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM google_audit_log {where}",
                tuple(params),
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT id, action, service, status, error_code,
                       metadata_json, created_at
                FROM google_audit_log
                {where}
                ORDER BY created_at DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                tuple([*params, limit, offset]),
            ).fetchall()
        total = int(total_row["total"]) if total_row is not None else 0
        records: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["id"] = int(item["id"])
            item["metadata"] = _parse_metadata(item.pop("metadata_json", None))
            records.append(item)
        return records, total
