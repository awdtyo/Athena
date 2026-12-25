"""Conversation CRUD and streaming/non-streaming text chat endpoints."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from backend.app.auth import get_current_session
from backend.app.conversation_search import ConversationSearchError
from backend.app.errors import APIError
from backend.app.schemas import (
    ConversationCreateRequest,
    ConversationOverrideRequest,
    ConversationSpaceRequest,
    DraftUpdateRequest,
    MessageCreateRequest,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])
logger = logging.getLogger("athena")


def _sse(
    event: str, data: dict[str, Any], *, seq: int | None = None
) -> str:
    prefix = f"id: {seq}\n" if seq is not None else ""
    return (
        f"{prefix}event: {event}\n"
        f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
    )


def _stream_job(request: Request, job_id: str, *, after_seq: int = 0) -> StreamingResponse:
    manager = request.app.state.chat_jobs

    async def event_stream() -> AsyncIterator[str]:
        async for seq, event_name, data in manager.stream_events(
            job_id, after_seq=after_seq
        ):
            yield _sse(event_name, data, seq=seq)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _existing_response(
    request: Request, mapping: dict[str, Any]
) -> dict[str, Any]:
    repository = request.app.state.conversations
    service = request.app.state.conversation_turns
    user = repository.get_message(mapping["user_message_id"])
    assistant = repository.get_message(mapping["assistant_message_id"])
    if assistant is not None:
        assistant = service.enrich_message(assistant)
    return {
        "conversation_id": mapping["conversation_id"],
        "user_message": user,
        "assistant_message": assistant,
    }


@router.get("")
def list_conversations(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    space_id: str | None = Query(default=None, max_length=128),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversations = request.app.state.conversations.list_conversations(
        limit=limit, offset=offset, space_id=space_id
    )
    return {"conversations": conversations}


@router.post("", status_code=201)
def create_conversation(
    payload: ConversationCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    space_id = payload.space_id
    if "space_id" in payload.model_fields_set:
        if space_id is not None:
            space_id = space_id.strip() or None
            if space_id is not None:
                spaces = getattr(request.app.state, "spaces", None)
                if spaces is None or not spaces.exists(space_id):
                    raise APIError(404, "space_not_found", "Space not found.")
    else:
        stored = request.app.state.chat_jobs_repo.get_ui_state("handoff") or {}
        candidate = stored.get("active_space_id")
        spaces = getattr(request.app.state, "spaces", None)
        if (
            isinstance(candidate, str)
            and spaces is not None
            and spaces.exists(candidate)
        ):
            space_id = candidate
        else:
            space_id = None
    conversation = request.app.state.conversations.create_conversation(
        payload.title, space_id=space_id
    )
    return {"conversation": conversation}


@router.get("/search")
def search_conversations(
    request: Request,
    query: str = Query(min_length=1, max_length=200),
    limit: int | None = Query(default=None, ge=1, le=10),
    space_id: str | None = Query(default=None, max_length=128),
    date_from: str | None = Query(default=None, max_length=32),
    date_to: str | None = Query(default=None, max_length=32),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = getattr(request.app.state, "conversation_search", None)
    if service is None:
        return {
            "query": query.strip(),
            "results": [],
            "total": 0,
            "returned": 0,
            "has_more": False,
            "search_mode": "keyword",
        }
    try:
        return service.search(
            query,
            limit=limit,
            space_id=space_id,
            date_from=date_from,
            date_to=date_to,
        )
    except ConversationSearchError as exc:
        raise APIError(422, "invalid_conversation_search", str(exc)) from exc


@router.put("/{conversation_id}/space")
def set_conversation_space(
    conversation_id: str,
    payload: ConversationSpaceRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    if repository.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    space_id = payload.space_id
    if space_id is not None:
        space_id = space_id.strip() or None
        if space_id is not None:
            spaces = getattr(request.app.state, "spaces", None)
            if spaces is None or not spaces.exists(space_id):
                raise APIError(404, "space_not_found", "Space not found.")
    updated = repository.set_conversation_space(conversation_id, space_id)
    if updated is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    indexer = getattr(request.app.state, "conversation_indexer", None)
    if indexer is not None:
        indexer.index_conversation_safe(conversation_id)
    return {"conversation": updated}


@router.get("/{conversation_id}")
def get_conversation(
    conversation_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversation = request.app.state.conversations.get_conversation(conversation_id)
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    return {"conversation": conversation}


@router.get("/{conversation_id}/messages")
def get_messages(
    conversation_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    conversation = repository.get_conversation(conversation_id)
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    return {
        "conversation": conversation,
        "messages": request.app.state.conversation_turns.enrich_messages(
            repository.get_messages(conversation_id)
        ),
    }


@router.get("/{conversation_id}/messages/{message_id}/context")
def get_message_context(
    conversation_id: str,
    message_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    if repository.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    message = repository.get_message(message_id)
    if message is None or message.get("conversation_id") != conversation_id:
        raise APIError(404, "message_not_found", "Message not found.")
    context = message.get("context")
    return {"context": context if isinstance(context, dict) else {}}


@router.put("/{conversation_id}/override")
def set_conversation_override(
    conversation_id: str,
    payload: ConversationOverrideRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    repository = request.app.state.conversations
    conversation = repository.get_conversation(conversation_id)
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    model_router = request.app.state.model_router
    model_key = payload.model_key
    if model_key is not None:
        model = model_router._validate_explicit_model(model_key)
        model_key = model.key
    updated = repository.set_conversation_override(conversation_id, model_key)
    if updated is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    return {"conversation": updated}


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    payload: MessageCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> Any:
    service = request.app.state.conversation_turns
    jobs_repo = request.app.state.chat_jobs_repo
    manager = request.app.state.chat_jobs
    key = (payload.idempotency_key or "").strip() or None
    if key:
        existing = jobs_repo.get_idempotency(conversation_id, key)
        if existing is not None:
            if payload.stream and existing.get("job_id"):
                return _stream_job(request, existing["job_id"])
            return _existing_response(request, existing)
    if payload.stream:
        if not manager.has_capacity():
            raise APIError(
                429,
                "generation_limit_reached",
                "Too many responses are being generated at once. Try again shortly.",
            )
        ctx = await service.run_request(request, conversation_id, payload)
        job, started = manager.start_job(ctx, idempotency_key=key)
        return _stream_job(request, job["id"])
    result = await service.run_request(request, conversation_id, payload)
    try:
        jobs_repo.delete_draft(conversation_id)
    except Exception:
        pass
    if key:
        jobs_repo.create_idempotency(
            conversation_id=conversation_id,
            idempotency_key=key,
            user_message_id=result["user_message"]["id"],
            assistant_message_id=result["assistant_message"]["id"],
            job_id=None,
        )
    return result


@router.get("/{conversation_id}/messages/{message_id}/events")
async def reattach_message_events(
    conversation_id: str,
    message_id: str,
    request: Request,
    after_seq: int = Query(default=0, ge=0),
    _session: dict[str, Any] = Depends(get_current_session),
) -> StreamingResponse:
    conversations = request.app.state.conversations
    if conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    message = conversations.get_message(message_id)
    if message is None or message.get("conversation_id") != conversation_id:
        raise APIError(404, "message_not_found", "Message not found.")
    job = request.app.state.chat_jobs_repo.get_job_by_assistant_message(message_id)
    if job is None:
        raise APIError(404, "job_not_found", "No generation job found for this message.")
    header = request.headers.get("last-event-id")
    if header:
        try:
            after_seq = max(after_seq, int(header))
        except ValueError:
            pass
    return _stream_job(request, job["id"], after_seq=after_seq)


@router.post("/{conversation_id}/messages/{message_id}/cancel")
async def cancel_message_generation(
    conversation_id: str,
    message_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversations = request.app.state.conversations
    if conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    message = conversations.get_message(message_id)
    if message is None or message.get("conversation_id") != conversation_id:
        raise APIError(404, "message_not_found", "Message not found.")
    jobs_repo = request.app.state.chat_jobs_repo
    job = jobs_repo.get_job_by_assistant_message(message_id)
    if job is None:
        raise APIError(404, "job_not_found", "No generation job found for this message.")
    updated = await request.app.state.chat_jobs.cancel_job(job["id"])
    return {
        "job": updated or job,
        "cancelled": bool(updated and updated["status"] == "cancelled"),
    }


@router.get("/{conversation_id}/draft")
def get_draft(
    conversation_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    if request.app.state.conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    draft = request.app.state.chat_jobs_repo.get_draft(conversation_id)
    return {"draft": draft}


@router.put("/{conversation_id}/draft")
def put_draft(
    conversation_id: str,
    payload: DraftUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    if request.app.state.conversations.get_conversation(conversation_id) is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")
    jobs_repo = request.app.state.chat_jobs_repo
    if not payload.content:
        jobs_repo.delete_draft(conversation_id)
        return {"draft": None}
    draft = jobs_repo.set_draft(conversation_id, payload.content)
    return {"draft": draft}
