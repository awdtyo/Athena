"""Single-user login, logout and session status routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from backend.app.auth import (
    create_session,
    get_current_session,
    hash_session_token,
)
from backend.app.errors import APIError
from backend.app.passwords import verify_password
from backend.app.schemas import LoginRequest

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("athena")


@router.post("/login")
def login(
    payload: LoginRequest, request: Request, response: Response
) -> dict[str, Any]:
    settings = request.app.state.settings
    if not settings.auth_configured or settings.auth_password_hash is None:
        raise APIError(
            503,
            "auth_not_configured",
            "Authentication is not configured on the server.",
        )
    expected_hash = settings.auth_password_hash.get_secret_value()
    if not verify_password(payload.password, expected_hash):
        logger.warning("login_failed")
        raise APIError(401, "invalid_credentials", "Invalid credentials.")

    token, expires_at = create_session(
        request.app.state.sessions,
        ttl_hours=settings.session_ttl_hours,
    )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="strict",
        path="/",
    )
    logger.info("login_succeeded")
    return {"authenticated": True, "expires_at": expires_at}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, Any]:
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        request.app.state.sessions.delete_session(hash_session_token(token))
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="strict",
    )
    return {"authenticated": False}


@router.get("/session")
def session_info(
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return {"authenticated": True, "expires_at": session["expires_at"]}
