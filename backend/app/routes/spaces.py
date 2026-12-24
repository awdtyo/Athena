"""Workspace spaces CRUD endpoints (Phase 4)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import SpaceCreateRequest, SpaceUpdateRequest
from backend.app.spaces import (
    SpaceNotFoundError,
    SpaceValidationError,
)

router = APIRouter(prefix="/spaces", tags=["spaces"])


def _service(request: Request) -> Any:
    return request.app.state.spaces


def _translate(exc: Exception) -> APIError:
    if isinstance(exc, SpaceNotFoundError):
        return APIError(404, "space_not_found", "Space not found.")
    if isinstance(exc, SpaceValidationError):
        return APIError(422, "invalid_space", str(exc))
    return APIError(500, "internal_error", "Internal server error.")


@router.get("")
def list_spaces(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return {"spaces": _service(request).list()}


@router.post("", status_code=201)
def create_space(
    payload: SpaceCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        space = _service(request).create(
            name=payload.name, instructions=payload.instructions
        )
    except SpaceValidationError as exc:
        raise _translate(exc) from exc
    return {"space": space}


@router.get("/{space_id}")
def get_space(
    space_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        space = _service(request).get(space_id)
    except SpaceNotFoundError as exc:
        raise _translate(exc) from exc
    return {"space": space}


@router.patch("/{space_id}")
def update_space(
    space_id: str,
    payload: SpaceUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    fields = payload.model_fields_set
    try:
        space = _service(request).update(
            space_id,
            name=payload.name if "name" in fields else None,
            instructions=(
                payload.instructions if "instructions" in fields else None
            ),
        )
    except (SpaceNotFoundError, SpaceValidationError) as exc:
        raise _translate(exc) from exc
    return {"space": space}


@router.delete("/{space_id}")
def delete_space(
    space_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        _service(request).delete(space_id)
    except SpaceNotFoundError as exc:
        raise _translate(exc) from exc
    return {"deleted": True, "id": space_id}
