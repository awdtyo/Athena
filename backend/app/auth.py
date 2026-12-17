"""Single-user session authentication helpers."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Request

from backend.app.errors import APIError
from backend.app.repositories import SessionRepository


def hash_session_token(token: str) -> str:
    """Return the SHA-256 hex digest stored for a session token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(
    repository: SessionRepository, *, ttl_hours: int
) -> tuple[str, str]:
    """Create a new opaque session token and persist only its hash."""
    token = secrets.token_urlsafe(32)
    expires_at = (
        datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
    ).isoformat()
    repository.create_session(hash_session_token(token), expires_at)
    return token, expires_at


def get_current_session(request: Request) -> dict[str, Any]:
    """FastAPI dependency enforcing an authenticated session cookie."""
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise APIError(401, "unauthenticated", "Authentication required.")
    sessions: SessionRepository = request.app.state.sessions
    session = sessions.get_valid_session(hash_session_token(token))
    if session is None:
        raise APIError(401, "unauthenticated", "Authentication required.")
    return session
