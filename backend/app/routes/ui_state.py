"""Server-side handoff state for the dashboard (last conversation and scroll)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import UiStateUpdateRequest

router = APIRouter(prefix="/ui", tags=["ui-state"])
_STATE_KEY = "handoff"


def _load_state(request: Request) -> dict[str, Any]:
    stored = request.app.state.chat_jobs_repo.get_ui_state(_STATE_KEY) or {}
    last_id = stored.get("last_conversation_id")
    offsets = stored.get("scroll_offsets")
    active_space_id = stored.get("active_space_id")
    if isinstance(active_space_id, str):
        spaces = getattr(request.app.state, "spaces", None)
        if spaces is None or not spaces.exists(active_space_id):
            active_space_id = None
    else:
        active_space_id = None
    return {
        "last_conversation_id": last_id if isinstance(last_id, str) else None,
        "scroll_offsets": offsets if isinstance(offsets, dict) else {},
        "active_space_id": active_space_id,
    }


@router.get("/state")
def get_ui_state(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return _load_state(request)


@router.put("/state")
def put_ui_state(
    payload: UiStateUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    state = _load_state(request)
    last_id = payload.last_conversation_id
    if last_id is not None:
        last_id = last_id.strip() or None
        if last_id is not None:
            if request.app.state.conversations.get_conversation(last_id) is None:
                raise APIError(
                    404, "conversation_not_found", "Conversation not found."
                )
    state["last_conversation_id"] = last_id
    if "active_space_id" in payload.model_fields_set:
        active_space_id = payload.active_space_id
        if active_space_id is not None:
            active_space_id = active_space_id.strip() or None
            if active_space_id is not None:
                spaces = getattr(request.app.state, "spaces", None)
                if spaces is None or not spaces.exists(active_space_id):
                    raise APIError(404, "space_not_found", "Space not found.")
        state["active_space_id"] = active_space_id
    offsets: dict[str, int] = {}
    for count, (key, value) in enumerate(payload.scroll_offsets.items()):
        if count >= 100:
            break
        clean_key = str(key)[:128]
        if not clean_key:
            continue
        try:
            clean_value = max(0, min(int(value), 5_000_000))
        except (TypeError, ValueError):
            continue
        offsets[clean_key] = clean_value
    state["scroll_offsets"] = offsets
    saved = request.app.state.chat_jobs_repo.set_ui_state(_STATE_KEY, state)
    return saved
