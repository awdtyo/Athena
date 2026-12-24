"""Authenticated search usage/budget diagnostics endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session

router = APIRouter(prefix="/search", tags=["search"])


@router.get("/usage")
def search_usage(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    research = getattr(request.app.state, "research", None)
    provider = getattr(research, "provider", None) if research is not None else None
    usage_method = getattr(provider, "usage_payload", None)
    if callable(usage_method):
        return usage_method()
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
            }
        ],
        "cache": {"entries": 0, "size_chars": 0, "hits": 0},
        "last_error": None,
    }
