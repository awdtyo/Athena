"""Single-user login, logout, session and device management routes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from backend.app.auth import (
    create_session,
    get_current_session,
    hash_session_token,
)
from backend.app.device_utils import (
    clean_device_name,
    derive_device_id,
    ip_network_prefix,
    summarize_user_agent,
)
from backend.app.errors import APIError
from backend.app.passwords import verify_password
from backend.app.schemas import DeviceRenameRequest, LoginRequest

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("athena")

_ACCOUNT_KEY = "owner"


def _safe_device(
    row: dict[str, Any], *, current_token_hash: str
) -> dict[str, Any]:
    token_hash = str(row.get("token_hash", ""))
    device_id = row.get("device_id") or derive_device_id(token_hash)
    return {
        "id": device_id,
        "name": clean_device_name(row.get("device_name"))
        or "Unknown device",
        "user_agent_summary": summarize_user_agent(row.get("user_agent")),
        "ip_prefix": row.get("ip_prefix"),
        "created_at": row.get("created_at"),
        "last_seen_at": row.get("last_seen_at") or row.get("created_at"),
        "expires_at": row.get("expires_at"),
        "current": token_hash == current_token_hash,
    }


def _client_ip_prefix(request: Request) -> str:
    host = request.client.host if request.client else None
    return ip_network_prefix(host)


def _session_token_hash(request: Request) -> str:
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise APIError(401, "unauthenticated", "Authentication required.")
    return hash_session_token(token)


def _delete_push_subscriptions(request: Request, device_ids: list[str]) -> None:
    channel = getattr(request.app.state, "web_push", None)
    if channel is None or not device_ids:
        return
    try:
        channel.delete_for_devices(device_ids)
    except Exception as exc:
        logger.error(
            "push_subscription_cleanup_failed",
            extra={"fields": {"error_type": type(exc).__name__}},
        )


def _delete_cookie(response: Response, settings: Any) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="strict",
    )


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
    throttle = request.app.state.login_throttle
    ip_prefix = _client_ip_prefix(request)
    delay = throttle.delay_for(ip_prefix, _ACCOUNT_KEY)
    throttle.apply_delay(delay)

    expected_hash = settings.auth_password_hash.get_secret_value()
    if not verify_password(payload.password, expected_hash):
        throttle.record_failure(ip_prefix, _ACCOUNT_KEY)
        logger.warning("login_failed")
        raise APIError(401, "invalid_credentials", "Invalid credentials.")

    throttle.reset(ip_prefix, _ACCOUNT_KEY)
    ttl_hours = settings.effective_session_ttl_hours
    user_agent = request.headers.get("user-agent")
    token, expires_at = create_session(
        request.app.state.sessions,
        ttl_hours=ttl_hours,
        device_name=payload.device_name,
        user_agent=user_agent,
        ip_prefix=ip_prefix,
    )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.effective_session_ttl_seconds,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="strict",
        path="/",
    )
    device_id = derive_device_id(hash_session_token(token))
    logger.info("login_succeeded")
    return {
        "authenticated": True,
        "expires_at": expires_at,
        "device_id": device_id,
    }


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, Any]:
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        token_hash = hash_session_token(token)
        request.app.state.sessions.delete_session(token_hash)
        _delete_push_subscriptions(
            request, [derive_device_id(token_hash)]
        )
    _delete_cookie(response, settings)
    return {"authenticated": False}


@router.get("/session")
def session_info(
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return {
        "authenticated": True,
        "expires_at": session["expires_at"],
        "device_id": session.get("device_id"),
    }


@router.get("/devices")
def list_devices(
    request: Request,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    current_hash = _session_token_hash(request)
    rows = request.app.state.sessions.list_valid_sessions()
    return {
        "devices": [
            _safe_device(row, current_token_hash=current_hash) for row in rows
        ],
        "current_device_id": session.get("device_id")
        or derive_device_id(current_hash),
    }


@router.patch("/devices/{device_id}")
def rename_device(
    device_id: str,
    payload: DeviceRenameRequest,
    request: Request,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    clean_name = clean_device_name(payload.device_name)
    if not clean_name:
        raise APIError(
            422, "validation_error", "Device name is required."
        )
    current_hash = _session_token_hash(request)
    rows = request.app.state.sessions.list_valid_sessions()
    matched = False
    for row in rows:
        row_device_id = row.get("device_id") or derive_device_id(
            str(row.get("token_hash", ""))
        )
        if row_device_id == device_id:
            request.app.state.sessions.set_device_name(
                str(row["token_hash"]), clean_name
            )
            matched = True
    if not matched:
        raise APIError(404, "device_not_found", "Device not found.")
    updated = next(
        (
            row
            for row in request.app.state.sessions.list_valid_sessions()
            if (row.get("device_id") or derive_device_id(str(row.get("token_hash", ""))))
            == device_id
        ),
        None,
    )
    if updated is None:
        raise APIError(404, "device_not_found", "Device not found.")
    return {
        "device": _safe_device(updated, current_token_hash=current_hash)
    }


@router.delete("/devices/{device_id}")
def revoke_device(
    device_id: str,
    request: Request,
    response: Response,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    current_hash = _session_token_hash(request)
    current_device_id = session.get("device_id") or derive_device_id(current_hash)
    rows = request.app.state.sessions.list_valid_sessions()
    matched_rows = [
        row
        for row in rows
        if (row.get("device_id") or derive_device_id(str(row.get("token_hash", ""))))
        == device_id
    ]
    if not matched_rows:
        raise APIError(404, "device_not_found", "Device not found.")
    matched_hashes = [str(row["token_hash"]) for row in matched_rows]
    for token_hash in matched_hashes:
        request.app.state.sessions.delete_session(token_hash)
    _delete_push_subscriptions(
        request,
        [
            str(
                row.get("device_id")
                or derive_device_id(str(row.get("token_hash", "")))
            )
            for row in matched_rows
        ],
    )
    is_current = device_id == current_device_id or current_hash in matched_hashes
    if is_current:
        _delete_cookie(response, request.app.state.settings)
    return {"revoked": True, "current": is_current, "device_id": device_id}


@router.post("/devices/revoke-others")
def revoke_other_devices(
    request: Request,
    response: Response,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    current_hash = _session_token_hash(request)
    other_device_ids = [
        str(
            row.get("device_id")
            or derive_device_id(str(row.get("token_hash", "")))
        )
        for row in request.app.state.sessions.list_valid_sessions()
        if str(row.get("token_hash")) != current_hash
    ]
    revoked = request.app.state.sessions.delete_sessions_except(current_hash)
    _delete_push_subscriptions(request, other_device_ids)
    current_device_id = session.get("device_id") or derive_device_id(current_hash)
    return {
        "revoked_count": revoked,
        "current_device_id": current_device_id,
    }
