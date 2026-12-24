"""Safe permissions and integrations summary (booleans and names only)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session

router = APIRouter(tags=["permissions"])


def _safe_attr(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    try:
        value = getattr(obj, name, default)
    except Exception:
        return default
    return value


@router.get("/permissions")
def get_permissions(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    settings = request.app.state.settings
    provider = getattr(request.app.state, "provider", None)

    search = getattr(request.app.state, "research", None)
    search_provider = getattr(search, "provider", None)
    search_provider_name = _safe_attr(search_provider, "name", None)
    search_configured = bool(_safe_attr(search_provider, "is_configured", False))

    google_payload: dict[str, Any] = {
        "enabled": bool(settings.google_enabled),
        "configured": bool(settings.google_configured),
        "connected": False,
        "needs_reauth": False,
        "read_services": [],
        "write_features": [],
    }
    google = getattr(request.app.state, "google", None)
    if google is not None:
        try:
            status = google.status()
        except Exception:
            status = None
        if isinstance(status, dict):
            google_payload["connected"] = bool(status.get("connected"))
            google_payload["needs_reauth"] = bool(status.get("needs_reauth"))
            google_payload["read_services"] = [
                {
                    "id": str(item.get("id")),
                    "enabled": bool(item.get("enabled")),
                    "available": bool(item.get("read_available")),
                }
                for item in status.get("services", [])
                if isinstance(item, dict) and item.get("id")
            ]
            google_payload["write_features"] = [
                {
                    "id": str(item.get("id")),
                    "service": str(item.get("service") or ""),
                    "enabled": bool(item.get("enabled")),
                    "available": bool(item.get("available")),
                }
                for item in status.get("write_features", [])
                if isinstance(item, dict) and item.get("id")
            ]

    telegram_token = settings.telegram_bot_token
    telegram_has_token = bool(
        telegram_token is not None
        and telegram_token.get_secret_value().strip()
    )
    telegram_configured = bool(
        telegram_has_token and (settings.telegram_chat_id or "").strip()
    )

    voice_stt = getattr(request.app.state, "voice_stt", None)
    voice_tts = getattr(request.app.state, "voice_tts", None)

    return {
        "auth_configured": bool(settings.auth_configured),
        "provider": {
            "name": str(_safe_attr(provider, "name", "unknown")),
            "configured": bool(_safe_attr(provider, "is_configured", False)),
        },
        "search": {
            "provider": str(search_provider_name or "none"),
            "configured": search_configured,
            "order": list(settings.effective_search_provider_order),
            "providers": {
                "tavily": settings.tavily_search_api_key is not None,
                "exa": settings.exa_search_api_key is not None,
                "searxng": bool(settings.searxng_base_url),
                "brave": settings.brave_search_api_key_value is not None,
            },
        },
        "google": google_payload,
        "telegram": {"configured": telegram_configured},
        "voice": {
            "enabled": bool(settings.voice_enabled),
            "stt_configured": bool(_safe_attr(voice_stt, "is_configured", False)),
            "tts_configured": bool(_safe_attr(voice_tts, "is_configured", False)),
        },
        "capture": {
            "gmail_enabled": bool(settings.capture_gmail_enabled),
            "drive_enabled": bool(settings.capture_drive_enabled),
        },
        "drive_delete_enabled": bool(settings.google_allow_drive_delete),
        "notifications": {
            "telegram_configured": telegram_configured,
        },
    }
