"""In-app notification center endpoints (Phase 5)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import PushSubscriptionRequest
from backend.app.web_push import PushSubscriptionLimitError, PushValidationError

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _device_id(session: dict[str, Any]) -> str:
    device_id = session.get("device_id")
    if not device_id:
        raise APIError(401, "unauthenticated", "Authentication required.")
    return str(device_id)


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


@router.get("/push")
def get_push_notification_status(
    request: Request,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    device_id = _device_id(session)
    return request.app.state.web_push.status(device_id)


@router.post("/push/subscriptions", status_code=201)
def register_push_subscription(
    payload: PushSubscriptionRequest,
    request: Request,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    device_id = _device_id(session)
    try:
        subscription = request.app.state.web_push.register(
            device_id,
            endpoint=payload.endpoint,
            p256dh=payload.keys.p256dh,
            auth=payload.keys.auth,
            expiration_time=payload.expiration_time,
            label=payload.label,
        )
    except PushSubscriptionLimitError as exc:
        raise APIError(409, "push_subscription_limit", str(exc)) from exc
    except PushValidationError as exc:
        raise APIError(422, "invalid_push_subscription", str(exc)) from exc
    return {"subscription": subscription}


@router.delete("/push/subscriptions/{subscription_id}")
def remove_push_subscription(
    subscription_id: str,
    request: Request,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    device_id = _device_id(session)
    removed = request.app.state.web_push.unregister(device_id, subscription_id)
    if not removed:
        raise APIError(
            404, "push_subscription_not_found", "Push subscription not found."
        )
    return {"removed": True, "subscription_id": subscription_id}


@router.post("/push/test")
def send_push_test_notification(
    request: Request,
    session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    device_id = _device_id(session)
    channel = request.app.state.web_push
    if not channel.enabled:
        raise APIError(
            503,
            "web_push_not_configured",
            "Phone notifications are not configured on the server.",
        )
    result = channel.send_test(device_id)
    if result.get("rate_limited"):
        retry_after = max(1, int(result.get("retry_after") or 1))
        raise APIError(
            429,
            "push_test_rate_limited",
            "Please wait before sending another test notification.",
            headers={"Retry-After": str(retry_after)},
        )
    if result.get("subscriptions", 0) == 0:
        raise APIError(
            409,
            "push_not_subscribed",
            "Enable phone notifications on this device first.",
        )
    if result.get("delivered", 0) == 0:
        raise APIError(
            502,
            "push_test_failed",
            "The test notification could not be delivered.",
        )
    return {
        "delivered": result["delivered"],
        "failed": result["failed"],
        "removed": result["removed"],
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
