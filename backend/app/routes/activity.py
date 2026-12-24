"""Recent activity feed and bounded undo endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.activity import (
    ActivityNotFoundError,
    ActivityUndoError,
)
from backend.app.auth import get_current_session
from backend.app.errors import APIError

router = APIRouter(prefix="/activity", tags=["activity"])


def _service(request: Request) -> Any:
    return request.app.state.activity


@router.get("")
def list_activity(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    entries, total = _service(request).list(limit=limit, offset=offset)
    return {"activity": entries, "total": total}


@router.post("/{activity_id}/undo")
def undo_activity(
    activity_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        entry = _service(request).undo(activity_id)
    except ActivityNotFoundError as exc:
        raise APIError(404, "activity_not_found", "Activity entry not found.") from exc
    except ActivityUndoError as exc:
        raise APIError(
            exc.status_code, exc.code, exc.message, headers=exc.headers
        ) from exc
    return {"activity": entry}
