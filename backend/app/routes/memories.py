"""Protected long-term memory CRUD, search, history, correction and export."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.memory import (
    MemoryNotFoundError,
    MemorySensitiveError,
    MemoryValidationError,
)
from backend.app.schemas import MemoryCreateRequest, MemoryUpdateRequest

router = APIRouter(prefix="/memories", tags=["memories"])


def _service(request: Request) -> Any:
    return request.app.state.memory_service


def _activity(request: Request) -> Any:
    return getattr(request.app.state, "activity", None)


def _not_found() -> APIError:
    return APIError(404, "memory_not_found", "Memory not found.")


def _translate_error(exc: Exception) -> APIError:
    if isinstance(exc, MemoryNotFoundError):
        return _not_found()
    if isinstance(exc, MemorySensitiveError):
        return APIError(422, "sensitive_memory_rejected", str(exc))
    if isinstance(exc, MemoryValidationError):
        return APIError(422, "invalid_memory", str(exc))
    return APIError(500, "internal_error", "Internal server error.")


@router.get("")
def list_memories(
    request: Request,
    query: str | None = Query(default=None, max_length=200),
    category: str | None = Query(default=None, max_length=64),
    source: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default="active", max_length=32),
    space_id: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    try:
        memories, total = service.list(
            query=query,
            category=category,
            source=source,
            status=status,
            space_id=space_id or None,
            limit=limit,
            offset=offset,
        )
    except (MemoryValidationError, MemorySensitiveError) as exc:
        raise _translate_error(exc) from exc
    return {
        "memories": memories,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/export")
def export_memories(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> Response:
    service = _service(request)
    payload = service.export()
    filename = service.export_filename()
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.get("/{memory_id}")
def get_memory(
    memory_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    try:
        memory = service.get(memory_id)
        history = service.history(memory_id)
    except (MemoryNotFoundError, MemoryValidationError) as exc:
        raise _translate_error(exc) from exc
    return {"memory": memory, "history": history}


@router.post("", status_code=201)
async def create_memory(
    payload: MemoryCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    conversation_id = payload.conversation_id
    space_id = payload.space_id
    if space_id is not None:
        space_id = space_id.strip() or None
    if space_id is not None:
        spaces = getattr(request.app.state, "spaces", None)
        if spaces is None or not spaces.exists(space_id):
            raise APIError(422, "invalid_memory", "Space not found.")
    if conversation_id is not None:
        conversation = await run_in_threadpool(
            request.app.state.conversations.get_conversation, conversation_id
        )
        if conversation is None:
            raise APIError(422, "invalid_memory", "Conversation not found.")
    existed = False
    try:
        existing = await run_in_threadpool(
            lambda: service.repository.find_exact_active(
                service._clean_category(payload.category),
                service._clean_content(payload.content),
                space_id=space_id,
            )
        )
        existed = existing is not None
    except Exception:
        existed = False
    try:
        memory = await run_in_threadpool(
            lambda: service.create(
                category=payload.category,
                content=payload.content,
                source=payload.source,
                source_ref=payload.source_ref,
                confidence=payload.confidence,
                subject=payload.subject,
                conversation_id=conversation_id,
                actor="user",
                space_id=space_id,
            )
        )
    except (MemoryValidationError, MemorySensitiveError) as exc:
        raise _translate_error(exc) from exc
    activity = _activity(request)
    if activity is not None and not existed:
        try:
            activity.record_memory_created(memory)
        except Exception:
            pass
    return {"memory": memory}


@router.put("/{memory_id}")
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    try:
        current = await run_in_threadpool(service.get, memory_id)
    except MemoryNotFoundError as exc:
        raise _translate_error(exc) from exc

    space_id_provided = "space_id" in payload.model_fields_set
    if space_id_provided and payload.space_id is not None:
        cleaned_space = payload.space_id.strip() or None
        if cleaned_space is not None:
            spaces = getattr(request.app.state, "spaces", None)
            if spaces is None or not spaces.exists(cleaned_space):
                raise APIError(422, "invalid_memory", "Space not found.")
        payload_space_id = cleaned_space
    else:
        payload_space_id = None
    content_changed = (
        payload.content is not None
        and payload.content.strip() != current["content"]
    )
    source = payload.source
    if content_changed and source is None:
        source = "memory_correction"
    action = "corrected" if content_changed else "updated"
    try:
        updated = await run_in_threadpool(
            lambda: service.update(
                memory_id,
                content=payload.content,
                category=payload.category,
                source=source,
                confidence=payload.confidence,
                subject=payload.subject,
                subject_provided="subject" in payload.model_fields_set,
                space_id=payload_space_id,
                space_id_provided=space_id_provided,
                actor="user",
                action=action,
            )
        )
    except (MemoryNotFoundError, MemoryValidationError, MemorySensitiveError) as exc:
        raise _translate_error(exc) from exc
    activity = _activity(request)
    if activity is not None:
        try:
            activity.record_memory_updated(current)
        except Exception:
            pass
    return {"memory": updated}


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _service(request)
    try:
        previous = await run_in_threadpool(service.get, memory_id)
    except MemoryNotFoundError:
        previous = None
    try:
        await run_in_threadpool(service.delete, memory_id)
    except MemoryNotFoundError as exc:
        raise _translate_error(exc) from exc
    activity = _activity(request)
    if activity is not None and previous is not None:
        try:
            activity.record_memory_deleted(previous)
        except Exception:
            pass
    return {"deleted": True, "id": memory_id}
