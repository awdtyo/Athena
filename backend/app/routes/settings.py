"""In-app settings overview, preferences, checklist and safe maintenance."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import PreferencesUpdateRequest, ProviderTestRequest
from backend.app.style_notes import load_style_notes
from backend.app.user_settings import (
    ProviderTestLimiter,
    build_checklist,
    load_preferences,
    mark_onboarding_complete,
    save_preferences,
    set_checklist_dismissed,
    set_provider_tested,
    set_timezone_confirmed,
)

router = APIRouter(prefix="/settings", tags=["settings"])


def _safe_cache_stats(request: Request) -> dict[str, int]:
    search_repo = getattr(request.app.state, "search_repo", None)
    if search_repo is None:
        return {"entries": 0, "size_chars": 0, "hits": 0}
    try:
        stats = search_repo.cache_stats()
    except Exception:
        return {"entries": 0, "size_chars": 0, "hits": 0}
    if not isinstance(stats, dict):
        return {"entries": 0, "size_chars": 0, "hits": 0}
    return {
        "entries": int(stats.get("entries", 0) or 0),
        "size_chars": int(stats.get("size_chars", 0) or 0),
        "hits": int(stats.get("hits", 0) or 0),
    }


def _limiter(request: Request) -> ProviderTestLimiter:
    limiter = getattr(request.app.state, "provider_test_limiter", None)
    if limiter is None:
        limiter = ProviderTestLimiter()
        request.app.state.provider_test_limiter = limiter
    return limiter


@router.get("/overview")
def get_settings_overview(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    app_settings = request.app.state.app_settings
    return {
        "preferences": load_preferences(app_settings),
        "style_notes": load_style_notes(app_settings),
        "checklist": build_checklist(request.app),
        "search_cache": _safe_cache_stats(request),
    }


@router.put("/preferences")
def update_preferences(
    payload: PreferencesUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    preferences = save_preferences(
        request.app.state.app_settings,
        payload.default_view,
        payload.compact_mode,
    )
    return {"preferences": preferences}


@router.post("/checklist/dismiss")
def dismiss_checklist(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    set_checklist_dismissed(request.app.state.app_settings, True)
    return {"checklist": build_checklist(request.app)}


@router.post("/checklist/restore")
def restore_checklist(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    set_checklist_dismissed(request.app.state.app_settings, False)
    return {"checklist": build_checklist(request.app)}


@router.post("/checklist/complete")
def complete_checklist(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    mark_onboarding_complete(request.app.state.app_settings)
    return {"checklist": build_checklist(request.app)}


@router.post("/timezone/confirm")
def confirm_timezone(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    set_timezone_confirmed(request.app.state.app_settings, True)
    return {
        "timezone_confirmed": True,
        "checklist": build_checklist(request.app),
    }


@router.post("/search-cache/clear")
def clear_search_cache(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    search_repo = getattr(request.app.state, "search_repo", None)
    if search_repo is None:
        raise APIError(
            409,
            "search_cache_unavailable",
            "Search cache is unavailable.",
        )
    cleared = int(search_repo.clear_cache() or 0)
    return {"cleared": cleared, "cache": _safe_cache_stats(request)}


@router.post("/provider-test")
async def test_provider_from_settings(
    payload: ProviderTestRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    model_key = payload.model_key.strip()
    if not model_key:
        raise APIError(422, "validation_error", "Model key is required.")
    retry_after = _limiter(request).acquire(model_key)
    if retry_after is not None:
        raise APIError(
            429,
            "rate_limited",
            "Provider test is rate limited. Try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )
    model_router = request.app.state.model_router
    result = await model_router.test_model(model_key)
    if not isinstance(result, dict):
        raise APIError(500, "internal_error", "Internal server error.")
    if bool(result.get("ok")):
        set_provider_tested(request.app.state.app_settings, True)
    return {
        "model_key": str(result.get("model_key") or model_key),
        "ok": bool(result.get("ok")),
        "code": result.get("code"),
        "message": str(result.get("message") or ""),
        "latency_ms": int(result.get("latency_ms") or 0),
        "quota": str(result.get("quota") or "unknown"),
        "health": result.get("health"),
    }
