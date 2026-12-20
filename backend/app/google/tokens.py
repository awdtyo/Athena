"""Protected local storage for Google OAuth tokens.

Tokens live in a dedicated, gitignored JSON file with owner-only permissions.
They are never stored in SQLite, returned from HTTP endpoints or included in
log records. The in-memory token values are never included in the object repr.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")


class TokenStoreError(Exception):
    """Raised when the protected token file cannot be read or written."""

    def __init__(self, message: str = "The Google token store is unavailable.") -> None:
        self.public_message = message
        super().__init__(message)


def _parse_expiry(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def _clean_scopes(value: Any) -> list[str]:
    if isinstance(value, str):
        items = value.split()
    elif isinstance(value, (list, tuple)):
        items = [str(item) for item in value]
    else:
        return []
    result: list[str] = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


class GoogleTokenStore:
    """Read/write the gitignored Google token file with owner-only permissions."""

    VERSION = 1

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _prepare_parent(self) -> None:
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass

    def load(self) -> dict[str, Any] | None:
        """Load the stored token record, or None when absent or invalid."""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            logger.error(
                "google_token_store_unreadable",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            raise TokenStoreError() from exc
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            logger.error("google_token_store_invalid_json")
            return None
        if not isinstance(payload, dict) or payload.get("version") != self.VERSION:
            logger.error("google_token_store_invalid_shape")
            return None
        access_token = payload.get("access_token")
        refresh_token = payload.get("refresh_token")
        if not isinstance(access_token, str) or not access_token.strip():
            logger.error("google_token_store_missing_access_token")
            return None
        if refresh_token is not None and not isinstance(refresh_token, str):
            logger.error("google_token_store_invalid_refresh_token")
            return None
        return {
            "access_token": access_token.strip(),
            "refresh_token": refresh_token.strip() if isinstance(refresh_token, str) and refresh_token.strip() else None,
            "token_type": str(payload.get("token_type") or "Bearer"),
            "expiry": _parse_expiry(payload.get("expiry")),
            "scopes": _clean_scopes(payload.get("scopes")),
            "account_email": (
                str(payload["account_email"]).strip()
                if isinstance(payload.get("account_email"), str)
                and payload["account_email"].strip()
                else None
            ),
            "account_sub": (
                str(payload["account_sub"]).strip()
                if isinstance(payload.get("account_sub"), str)
                and payload["account_sub"].strip()
                else None
            ),
            "updated_at": (
                str(payload["updated_at"])
                if isinstance(payload.get("updated_at"), str)
                else None
            ),
        }

    def save(self, record: dict[str, Any]) -> None:
        """Atomically persist a token record with owner-only permissions."""
        self._prepare_parent()
        payload = {
            "version": self.VERSION,
            "access_token": record.get("access_token"),
            "refresh_token": record.get("refresh_token"),
            "token_type": record.get("token_type") or "Bearer",
            "expiry": record.get("expiry"),
            "scopes": _clean_scopes(record.get("scopes")),
            "account_email": record.get("account_email"),
            "account_sub": record.get("account_sub"),
            "updated_at": record.get("updated_at") or utc_now_iso(),
        }
        encoded = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        temp_path: str | None = None
        try:
            fd, temp_path = tempfile.mkstemp(
                prefix=".google-tokens-",
                suffix=".tmp",
                dir=str(self.path.parent),
            )
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            temp_path = None
            os.chmod(self.path, 0o600)
        except OSError as exc:
            logger.error(
                "google_token_store_write_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            raise TokenStoreError(
                "The Google token could not be stored securely."
            ) from exc
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass

    def delete(self) -> bool:
        """Delete the local token file. Returns True when a file was removed."""
        try:
            self.path.unlink()
            return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            logger.error(
                "google_token_store_delete_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            raise TokenStoreError(
                "The local Google token could not be removed."
            ) from exc

    @property
    def exists(self) -> bool:
        try:
            return self.path.is_file()
        except OSError:
            return False
