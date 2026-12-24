"""Single-user session authentication helpers."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Request, Response

from backend.app.device_utils import (
    clean_device_name,
    derive_device_id,
    ip_network_prefix,
    summarize_user_agent,
)
from backend.app.errors import APIError
from backend.app.repositories import SessionRepository


def hash_session_token(token: str) -> str:
    """Return the SHA-256 hex digest stored for a session token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(
    repository: SessionRepository,
    *,
    ttl_hours: int,
    device_name: str | None = None,
    user_agent: str | None = None,
    ip_prefix: str | None = None,
) -> tuple[str, str]:
    """Create a new opaque session token and persist only its hash."""
    token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(token)
    expires_at = (
        datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
    ).isoformat()
    clean_name = clean_device_name(device_name) or summarize_user_agent(user_agent)
    repository.create_session(
        token_hash,
        expires_at,
        device_id=derive_device_id(token_hash),
        device_name=clean_name,
        user_agent=summarize_user_agent(user_agent),
        ip_prefix=ip_network_prefix(ip_prefix) if ip_prefix else None,
    )
    return token, expires_at


def _set_session_cookie(
    response: Response, settings: Any, token: str
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.effective_session_ttl_seconds,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="strict",
        path="/",
    )


def get_current_session(
    request: Request, response: Response
) -> dict[str, Any]:
    """FastAPI dependency enforcing an authenticated session cookie."""
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise APIError(401, "unauthenticated", "Authentication required.")
    sessions: SessionRepository = request.app.state.sessions
    token_hash = hash_session_token(token)
    session = sessions.get_valid_session(token_hash)
    if session is None:
        raise APIError(401, "unauthenticated", "Authentication required.")

    now = datetime.now(timezone.utc)
    last_seen_raw = session.get("last_seen_at") or session.get("created_at")
    renew_cookie = last_seen_raw is None
    if last_seen_raw:
        try:
            last_seen = datetime.fromisoformat(str(last_seen_raw))
            if last_seen.tzinfo is None:
                last_seen = last_seen.replace(tzinfo=timezone.utc)
            renew_cookie = (now - last_seen) >= timedelta(hours=1)
        except ValueError:
            renew_cookie = True

    expires_at = (
        now + timedelta(hours=settings.effective_session_ttl_hours)
    ).isoformat()
    sessions.touch_session(
        token_hash, expires_at, last_seen_at=now.isoformat()
    )
    session["expires_at"] = expires_at
    session["last_seen_at"] = now.isoformat()

    if session.get("device_id") is None:
        device_id = derive_device_id(token_hash)
        device_name = clean_device_name(
            session.get("device_name")
        ) or summarize_user_agent(
            request.headers.get("user-agent")
            or session.get("user_agent")
        )
        ip_prefix = ip_network_prefix(
            request.client.host if request.client else None
        )
        sessions.update_device_metadata(
            token_hash,
            device_id=device_id,
            device_name=device_name,
            ip_prefix=ip_prefix,
            user_agent=summarize_user_agent(request.headers.get("user-agent")),
        )
        session["device_id"] = device_id
        session["device_name"] = device_name
        session["ip_prefix"] = ip_prefix

    if renew_cookie:
        _set_session_cookie(response, settings, token)

    return session
