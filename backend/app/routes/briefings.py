"""Proactive briefing list, manual refresh and dismiss endpoints (Phase 4)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.auth import get_current_session
from backend.app.briefings import BriefingRateLimitError
from backend.app.errors import APIError

router = APIRouter(prefix="/briefings", tags=["briefings"])


@router.get("")
def list_briefings(
    request: Request,
    status: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    if status is not None and status not in {"pending", "delivered", "dismissed"}:
        raise APIError(422, "invalid_briefing_status", "Unknown briefing status.")
    items, total = request.app.state.briefings.list_briefings(
        status=status or None, limit=limit, offset=offset
    )
    return {"briefings": items, "total": total, "limit": limit, "offset": offset}


@router.post("/refresh")
def refresh_briefings(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return request.app.state.briefings.refresh()
    except BriefingRateLimitError as exc:
        raise APIError(
            429,
            "briefing_rate_limited",
            "Briefings were just refreshed. Try again shortly.",
            headers={"Retry-After": "30"},
        ) from exc


@router.post("/{briefing_id}/dismiss")
def dismiss_briefing(
    briefing_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    briefing = request.app.state.briefings.dismiss(briefing_id)
    if briefing is None:
        raise APIError(404, "briefing_not_found", "Briefing not found.")
    return {"briefing": briefing}
