"""Opt-in capture inbox endpoints (Phase 4)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.auth import get_current_session
from backend.app.capture import CaptureError
from backend.app.errors import APIError
from backend.app.schemas import (
    CapturePollRequest,
    CaptureSettingsRequest,
    InboxItemUpdateRequest,
)

router = APIRouter(prefix="/capture", tags=["capture"])


def _service(request: Request) -> Any:
    return request.app.state.capture


def _translate(exc: CaptureError) -> APIError:
    return APIError(
        exc.status_code, exc.code, exc.message, headers=exc.headers
    )


@router.get("/status")
def capture_status(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return _service(request).status()


@router.put("/settings")
def update_capture_settings(
    payload: CaptureSettingsRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    service.set_flags(
        gmail_enabled=payload.gmail_enabled,
        drive_enabled=payload.drive_enabled,
    )
    return service.status()


@router.post("/poll")
async def poll_capture(
    payload: CapturePollRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return await _service(request).poll(payload.source)
    except CaptureError as exc:
        raise _translate(exc) from exc


@router.get("/inbox")
def list_inbox(
    request: Request,
    status: str | None = Query(default=None, max_length=20),
    source: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    if status is not None and status not in {"new", "accepted", "dismissed"}:
        raise APIError(422, "invalid_inbox_status", "Unknown inbox status.")
    if source is not None and source not in {"gmail", "drive"}:
        raise APIError(422, "invalid_capture_source", "Unknown capture source.")
    items, total = _service(request).repository.list_items(
        status=status or None,
        source=source or None,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.patch("/inbox/{item_id}")
def update_inbox_item(
    item_id: str,
    payload: InboxItemUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        item = _service(request).update_item(item_id, payload.status)
    except CaptureError as exc:
        raise _translate(exc) from exc
    return {"item": item}
