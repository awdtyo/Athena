"""In-app notification center endpoints (Phase 5)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
def list_notifications(
    request: Request,
    status: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    if status is not None and status not in {"unread", "read", "dismissed"}:
        raise APIError(
            422, "invalid_notification_status", "Unknown notification status."
        )
    notifications, total, unread = request.app.state.notifications.list_notifications(
        status=status or None, limit=limit, offset=offset
    )
    return {
        "notifications": notifications,
        "total": total,
        "unread_count": unread,
        "limit": limit,
        "offset": offset,
    }


@router.post("/read-all")
def mark_all_notifications_read(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    updated = request.app.state.notifications.mark_all_read()
    return {"updated": updated}


@router.post("/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    notification = request.app.state.notifications.mark_read(notification_id)
    if notification is None:
        raise APIError(404, "notification_not_found", "Notification not found.")
    return {"notification": notification}


@router.post("/{notification_id}/dismiss")
def dismiss_notification(
    notification_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    notification = request.app.state.notifications.mark_dismissed(notification_id)
    if notification is None:
        raise APIError(404, "notification_not_found", "Notification not found.")
    return {"notification": notification}
