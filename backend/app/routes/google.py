"""Google integration routes: connection status, OAuth, consent and audit."""

from __future__ import annotations

import html
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.google.errors import GoogleError
from backend.app.schemas import GoogleCheckRequest, GoogleConsentRequest

router = APIRouter(prefix="/google", tags=["google"])


def _service(request: Request) -> Any:
    return request.app.state.google


def _translate(exc: GoogleError) -> APIError:
    return APIError(exc.status_code, exc.code, exc.public_message)


def _callback_page(
    *,
    ok: bool,
    title: str,
    message: str,
    ui_url: str | None,
) -> HTMLResponse:
    safe_title = html.escape(title, quote=True)
    safe_message = html.escape(message, quote=True)
    link = ""
    if isinstance(ui_url, str) and ui_url.startswith(("http://", "https://")):
        safe_url = html.escape(ui_url, quote=True)
        link = (
            '<p class="link"><a href="'
            + safe_url
            + '">Return to ATHENA</a></p>'
        )
    body = (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{safe_title} · ATHENA</title>"
        "<style>"
        "body{margin:0;min-height:100vh;display:grid;place-items:center;"
        "background:#0f1216;color:#e8edf3;font:16px/1.55 system-ui,sans-serif}"
        "main{max-width:34rem;margin:1.5rem;padding:1.75rem 2rem;border-radius:16px;"
        "background:#171c24;border:1px solid #2a3340}"
        "h1{margin:0 0 .6rem;font-size:1.3rem}"
        "p{margin:.4rem 0;color:#b8c3d1}"
        ".badge{display:inline-block;margin-bottom:.75rem;padding:.15rem .55rem;"
        "border-radius:999px;font-size:.75rem;letter-spacing:.04em}"
        + (
            ".badge{background:#153524;color:#86e0ab}"
            if ok
            else ".badge{background:#3a1b1b;color:#ffb3b3}"
        )
        + "a{color:#8fc7ff}</style></head><body><main>"
        f'<div class="badge">{"CONNECTED" if ok else "NOT CONNECTED"}</div>'
        f"<h1>{safe_title}</h1><p>{safe_message}</p>{link}"
        "</main></body></html>"
    )
    return HTMLResponse(
        content=body,
        status_code=200 if ok else 400,
        headers={
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
                "form-action 'none'; frame-ancestors 'none'"
            )
        },
    )


@router.get("/status")
def google_status(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return _service(request).status()


@router.post("/oauth/start")
def google_oauth_start(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).start_oauth()
    except GoogleError as exc:
        raise _translate(exc) from exc


@router.get("/oauth/callback")
def google_oauth_callback(
    request: Request,
    state: str | None = Query(default=None, max_length=300),
    code: str | None = Query(default=None, max_length=4096),
    error: str | None = Query(default=None, max_length=200),
) -> HTMLResponse:
    """Handle Google's browser redirect without relying on the session cookie."""
    service = _service(request)
    ui_url = getattr(service.settings, "google_ui_url", None)
    try:
        result = service.handle_callback(state=state, code=code, error=error)
    except GoogleError as exc:
        response = _callback_page(
            ok=False,
            title="Google connection failed",
            message=exc.public_message,
            ui_url=ui_url,
        )
        response.status_code = exc.status_code if exc.status_code >= 400 else 400
        return response
    email = result.get("account_email")
    message = "Authorization completed. ATHENA stored the tokens locally."
    if isinstance(email, str) and email:
        message = (
            f"Authorization completed for {email}. ATHENA stored the tokens locally."
        )
    return _callback_page(
        ok=True,
        title="Google account connected",
        message=message,
        ui_url=ui_url,
    )


@router.post("/disconnect")
def google_disconnect(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).disconnect()
    except GoogleError as exc:
        raise _translate(exc) from exc


@router.put("/consent")
def google_consent(
    payload: GoogleConsentRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).set_consent(
            service=payload.service, granted=payload.granted
        )
    except GoogleError as exc:
        raise _translate(exc) from exc


@router.get("/audit")
def google_audit(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    service: str | None = Query(default=None, max_length=20),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).list_audit(
            limit=limit, offset=offset, service=service or None
        )
    except GoogleError as exc:
        raise _translate(exc) from exc


@router.post("/check")
def google_check(
    payload: GoogleCheckRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).check_service(service=payload.service)
    except GoogleError as exc:
        raise _translate(exc) from exc
