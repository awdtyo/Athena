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
    voice_info = _voice_check(request, settings)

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
            "voice": voice_info,
        },
    }


def _voice_check(request: Request, settings: Any) -> dict[str, Any]:
    stt = getattr(request.app.state, "voice_stt", None)
    tts = getattr(request.app.state, "voice_tts", None)
    enabled = bool(settings.voice_enabled)
    stt_configured = bool(stt is not None and stt.is_configured)
    tts_configured = bool(tts is not None and tts.is_configured)
    if not enabled:
        stt_reason = "voice_disabled"
        tts_reason = "voice_disabled"
    else:
        stt_reason = None if stt_configured else "missing_provider_credentials"
        tts_reason = None if tts_configured else "missing_provider_credentials"
    return {
        "enabled": enabled,
        "ready": enabled and stt_configured and tts_configured,
        "stt": {
            "configured": stt_configured,
            "provider": settings.voice_stt_provider,
            "model": getattr(stt, "model", settings.voice_stt_model),
            "reason": stt_reason,
        },
        "tts": {
            "configured": tts_configured,
            "provider": settings.voice_tts_provider,
            "mode": getattr(tts, "output_mode", settings.voice_tts_provider),
            "model": getattr(tts, "model", settings.voice_tts_model),
            "voice": getattr(tts, "voice", settings.voice_tts_voice),
            "reason": tts_reason,
        },
    }
