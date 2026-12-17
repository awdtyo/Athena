"""Public liveness and readiness endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from backend import __version__

router = APIRouter(tags=["health"])


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    return {"status": "ok", "service": settings.app_name, "version": __version__}


@router.get("/ready")
def ready(request: Request, response: Response) -> dict[str, Any]:
    settings = request.app.state.settings
    database = request.app.state.db
    provider = getattr(request.app.state, "provider", None)

    database_ok = bool(database and database.ping())
    auth_ok = bool(settings.auth_configured)
    provider_ok = bool(provider is not None and provider.is_configured)

    reasons: list[str] = []
    if not database_ok:
        reasons.append("database_unavailable")
    if not auth_ok:
        reasons.append("auth_not_configured")
    if not provider_ok:
        reasons.append("llm_provider_not_configured")

    status = "ready" if not reasons else "not_ready"
    if reasons:
        response.status_code = 503

    return {
        "status": status,
        "checks": {
            "database": {"ok": database_ok},
            "auth": {
                "configured": auth_ok,
                "reason": None if auth_ok else "missing_password_hash",
            },
            "llm_provider": {
                "configured": provider_ok,
                "provider": settings.llm_provider,
                "model": settings.llm_model,
                "reason": (
                    None if provider_ok else "missing_provider_credentials"
                ),
            },
        },
    }
