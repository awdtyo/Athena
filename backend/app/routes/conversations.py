"""Conversation CRUD and streaming/non-streaming text chat endpoints."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import (
    ConversationCreateRequest,
    ConversationOverrideRequest,
    MessageCreateRequest,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])
logger = logging.getLogger("athena")


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("")
def list_conversations(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversations = request.app.state.conversations.list_conversations(
        limit=limit, offset=offset
    )
    return {"conversations": conversations}


@router.post("", status_code=201)
def create_conversation(
    payload: ConversationCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    conversation = request.app.state.conversations.create_conversation(payload.title)
    return {"conversation": conversation}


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
    result = await service.run_request(request, conversation_id, payload)
    if not payload.stream:
        return result
    ctx = result

    async def event_stream() -> AsyncIterator[str]:
        async for event_name, data in service.stream_turn(ctx):
            yield _sse(event_name, data)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
