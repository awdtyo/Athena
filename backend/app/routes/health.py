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
    model_router = getattr(request.app.state, "model_router", None)

    database_ok = bool(database and database.ping())
    auth_ok = bool(settings.auth_configured)
    if model_router is not None:
        info = model_router.ready_status()
    else:
        info = {
            "configured": False,
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "reason": "invalid_model_registry",
        }
    provider_ok = bool(info["configured"])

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
                "provider": info["provider"],
                "model": info["model"],
                "reason": info["reason"],
            },
        },
    }
