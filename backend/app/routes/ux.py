"""Smart-input endpoints: deterministic intent parsing and style notes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.intent_parser import parse_intent
from backend.app.style_notes import (
    StyleNoteError,
    load_style_notes,
    save_style_notes,
)

router = APIRouter(tags=["ux"])


class IntentParseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000)


class StyleNotesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: list[str] = Field(default_factory=list, max_length=50)


@router.post("/intent/parse")
def parse_intent_route(
    payload: IntentParseRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    settings = request.app.state.settings
    return parse_intent(payload.text, timezone_name=settings.timezone)


@router.get("/style-notes")
def get_style_notes(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return {"notes": load_style_notes(request.app.state.app_settings)}


@router.put("/style-notes")
def put_style_notes(
    payload: StyleNotesUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    previous = load_style_notes(request.app.state.app_settings)
    try:
        notes = save_style_notes(request.app.state.app_settings, payload.notes)
    except StyleNoteError as exc:
        raise APIError(422, "invalid_style_note", exc.message) from exc
    activity = getattr(request.app.state, "activity", None)
    if activity is not None and previous != notes:
        try:
            activity.record_style_notes_updated(previous)
        except Exception:
            pass
    return {"notes": notes}
