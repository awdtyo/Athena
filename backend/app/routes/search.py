"""Authenticated search usage/budget diagnostics endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session
from backend.app.search import provider_capabilities

router = APIRouter(prefix="/search", tags=["search"])


def _chat_tools_diagnostics(request: Request) -> dict[str, Any]:
    state = request.app.state
    settings = getattr(state, "settings", None)
    enabled = bool(getattr(settings, "chat_tools_enabled", False))
    tools = getattr(state, "tools", None)
    registry = getattr(tools, "registry", None)
    raw_definition = getattr(registry, "raw_definition", None)
    web_tools_available = False
    if callable(raw_definition):
        try:
            web_tools_available = all(
                raw_definition(name) is not None
                for name in ("web_search", "read_webpage", "web_research")
            )
        except Exception:
            web_tools_available = False
    model_router = getattr(state, "model_router", None)
    registry_obj = getattr(model_router, "registry", None)
    models = list(getattr(registry_obj, "models", []) or [])
    model_key = getattr(settings, "llm_model", None)
    selected_model = None
    if model_key:
        try:
            selected_model = registry_obj.get_model(model_key)
        except Exception:
            selected_model = None
    if selected_model is None and models:
        selected_model = models[0]
    tool_calling_available = bool(
        getattr(selected_model, "supports_tool_calling", False)
        or "tool_calling" in (getattr(selected_model, "capabilities", ()) or ())
    )
    notice = None
    if not enabled:
        notice = (
            "Chat web tools are disabled in settings. Enable chat tools to let "
            "the assistant search and read the web directly in chat."
        )
    elif not web_tools_available:
        notice = "Web tools are not registered in this server instance."
    elif not tool_calling_available:
        notice = (
            "The selected chat model does not advertise tool calling; web "
            "tools may be unavailable in chat."
        )
    return {
        "enabled": enabled,
        "web_tools_available": web_tools_available,
        "tool_calling_available": tool_calling_available,
        "notice": notice,
    }


@router.get("/usage")
def search_usage(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    research = getattr(request.app.state, "research", None)
    provider = getattr(research, "provider", None) if research is not None else None
    usage_method = getattr(provider, "usage_payload", None)
    diagnostics = _chat_tools_diagnostics(request)
    if callable(usage_method):
        payload = usage_method()
        payload["chat_tools_enabled"] = diagnostics["enabled"]
        payload["chat_tools"] = diagnostics
        return payload
    name = getattr(provider, "name", "none") if provider is not None else "none"
    return {
        "order": [name],
        "configured": bool(getattr(provider, "is_configured", False)),
        "providers": [
            {
                "name": name,
                "configured": bool(getattr(provider, "is_configured", False)),
                "privacy_note": getattr(provider, "privacy_note", ""),
                "budget_monthly": None,
                "used_day": 0,
                "used_month": 0,
                "remaining_month": None,
                "soft_limit_reached": False,
                "circuit": {
                    "provider": name,
                    "open": False,
                    "failure_count": 0,
                    "open_until": None,
                    "last_error_code": None,
                    "last_error_at": None,
                },
                "capabilities": provider_capabilities(provider)
                if provider is not None
                else {
                    "site": False,
                    "freshness": False,
                    "date_range": False,
                    "topic": False,
                    "language": False,
                    "region": False,
                },
            }
        ],
        "cache": {"entries": 0, "size_chars": 0, "hits": 0},
        "last_error": None,
        "chat_tools_enabled": diagnostics["enabled"],
        "chat_tools": diagnostics,
    }
