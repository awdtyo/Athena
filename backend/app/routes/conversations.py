"""Conversation CRUD and streaming/non-streaming text chat endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.memory import summarize_messages
from backend.app.prompt import build_llm_messages
from backend.app.routing import (
    RoutePlan,
    RouteTarget,
    classify_failure,
    provider_error_status,
)
from backend.app.schemas import (
    ConversationCreateRequest,
    ConversationOverrideRequest,
    MessageCreateRequest,
)
from backend.llm.base import ProviderNotConfiguredError

router = APIRouter(prefix="/conversations", tags=["conversations"])
logger = logging.getLogger("athena")


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _load_system_prompt(settings: Any) -> str | None:
    path = settings.system_prompt_file
    if path is None:
        return None
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def _attribution(
    plan: RoutePlan,
    target: RouteTarget | None,
    *,
    fallback_used: bool,
) -> dict[str, Any]:
    if target is None:
        return {
            "model_key": None,
            "provider_id": None,
            "model_id": None,
            "route_mode": plan.mode,
            "task_category": plan.task_category,
            "fallback_used": fallback_used,
        }
    return {
        "model_key": target.model_key,
        "provider_id": target.provider_def.id,
        "model_id": target.model.model_id,
        "route_mode": plan.mode,
        "task_category": plan.task_category,
        "fallback_used": fallback_used,
    }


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
        "messages": repository.get_messages(conversation_id),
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
    settings = request.app.state.settings
    repository = request.app.state.conversations
    model_router = request.app.state.model_router

    if not payload.content.strip():
        raise APIError(422, "invalid_message", "Message must not be empty.")
    if len(payload.content) > settings.chat_max_message_chars:
        raise APIError(422, "message_too_long", "Message is too long.")

    conversation = await run_in_threadpool(
        repository.get_conversation, conversation_id
    )
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")

    plan = await run_in_threadpool(
        model_router.plan_request,
        task_category=payload.task_category,
        temporary_model_key=payload.temporary_model_key,
        conversation_override_key=conversation.get("override_model_key"),
    )

    memory_service = request.app.state.memory_service
    recent_history, older_history, older_count = await run_in_threadpool(
        repository.get_completed_history_window,
        conversation_id,
        recent_limit=settings.chat_max_history_messages,
        older_limit=40,
    )

    conversation_summary: str | None = None
    if older_count > 0 and older_history:
        summary_text = summarize_messages(
            older_history,
            total_older_count=older_count,
            max_chars=min(1400, settings.memory_max_prompt_chars),
        )
        if summary_text:
            conversation_summary = summary_text
            try:
                await run_in_threadpool(
                    memory_service.upsert_conversation_summary,
                    conversation_id,
                    summary_text,
                )
            except Exception as exc:
                logger.error(
                    "conversation_summary_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )

    memory_context: str | None = None
    try:
        relevant = await run_in_threadpool(
            lambda: memory_service.retrieve_for_prompt(
                payload.content,
                exclude_subjects={f"conversation_summary:{conversation_id}"},
            )
        )
        memory_context = memory_service.build_memory_context(relevant)
    except Exception as exc:
        logger.error(
            "memory_retrieval_failed",
            extra={"fields": {"error_type": type(exc).__name__}},
        )

    llm_messages = build_llm_messages(
        identity_prompt=request.app.state.identity_prompt,
        behavior_prompt=_load_system_prompt(settings),
        history=recent_history,
        current_user_content=payload.content,
        conversation_summary=conversation_summary,
        memory_context=memory_context,
    )

    user_message, assistant_placeholder = await run_in_threadpool(
        repository.start_user_and_assistant_turn,
        conversation_id,
        payload.content,
    )
    assistant_id = assistant_placeholder["id"]
    try:
        await run_in_threadpool(
            memory_service.store_explicit_chat_memory,
            payload.content,
            conversation_id=conversation_id,
            message_id=user_message["id"],
        )
    except Exception as exc:
        logger.error(
            "chat_memory_extraction_failed",
            extra={"fields": {"error_type": type(exc).__name__}},
        )
    max_attempts = settings.routing_max_attempts

    if not payload.stream:
        chunks: list[str] = []
        attempts = 0
        attempt_index = 0
        skipped_providers: set[str] = set()
        last_failure: tuple[Any, RouteTarget | None] = (None, None)
        for target in plan.targets:
            if attempts >= max_attempts:
                break
            if target.provider_def.id in skipped_providers:
                continue
            attempts += 1
            attempt_index += 1
            chunks = []
            started = time.perf_counter()
            try:
                async with asyncio.timeout(target.model.timeout_seconds):
                    async for delta in target.provider.stream_chat(
                        llm_messages,
                        max_output_tokens=settings.llm_max_output_tokens,
                        temperature=settings.llm_temperature,
                    ):
                        chunks.append(delta)
            except asyncio.CancelledError:
                attribution = _attribution(
                    plan, target, fallback_used=attempt_index > 1
                )
                await run_in_threadpool(
                    repository.update_message,
                    assistant_id,
                    content="".join(chunks),
                    status="cancelled",
                    **attribution,
                )
                raise
            except Exception as exc:
                info = classify_failure(exc)
                await run_in_threadpool(
                    model_router.record_target_failure,
                    target,
                    info,
                    stream=False,
                )
                last_failure = (info, target)
                if info.internal:
                    break
                if not info.retryable:
                    skipped_providers.add(target.provider_def.id)
                continue
            else:
                latency_ms = round((time.perf_counter() - started) * 1000)
                await run_in_threadpool(
                    model_router.record_target_success, target, latency_ms
                )
                attribution = _attribution(
                    plan, target, fallback_used=attempt_index > 1
                )
                assistant = await run_in_threadpool(
                    repository.update_message,
                    assistant_id,
                    content="".join(chunks),
                    status="complete",
                    **attribution,
                )
                return {
                    "conversation_id": conversation_id,
                    "user_message": user_message,
                    "assistant_message": assistant,
                }

        info, last_target = last_failure
        if info is None:
            info = classify_failure(
                ProviderNotConfiguredError()
            )
        attribution = _attribution(
            plan,
            last_target,
            fallback_used=attempt_index > 1,
        )
        await run_in_threadpool(
            repository.update_message,
            assistant_id,
            content="",
            status="error",
            **attribution,
        )
        status_code = provider_error_status(info.code)
        raise APIError(status_code, info.code, info.message)

    async def event_stream() -> AsyncIterator[str]:
        chunks: list[str] = []
        final_status = "streaming"
        finalized = False
        current_target: RouteTarget | None = None
        attempts = 0
        attempt_index = 0
        emitted = False
        skipped_providers: set[str] = set()
        last_failure: tuple[Any, RouteTarget | None] = (None, None)
        try:
            yield _sse(
                "start",
                {
                    "conversation_id": conversation_id,
                    "user_message_id": user_message["id"],
                    "assistant_message_id": assistant_id,
                },
            )
            for target in plan.targets:
                if attempts >= max_attempts:
                    break
                if target.provider_def.id in skipped_providers:
                    continue
                attempts += 1
                attempt_index += 1
                current_target = target
                started = time.perf_counter()
                try:
                    async with asyncio.timeout(target.model.timeout_seconds):
                        async for delta in target.provider.stream_chat(
                            llm_messages,
                            max_output_tokens=settings.llm_max_output_tokens,
                            temperature=settings.llm_temperature,
                        ):
                            chunks.append(delta)
                            emitted = True
                            yield _sse("delta", {"text": delta})
                except (asyncio.CancelledError, GeneratorExit):
                    raise
                except Exception as exc:
                    info = classify_failure(exc)
                    await run_in_threadpool(
                        model_router.record_target_failure,
                        target,
                        info,
                        stream=True,
                    )
                    last_failure = (info, target)
                    if info.internal:
                        break
                    if not info.retryable:
                        skipped_providers.add(target.provider_def.id)
                    if emitted:
                        break
                    chunks = []
                    continue
                else:
                    latency_ms = round(
                        (time.perf_counter() - started) * 1000
                    )
                    await run_in_threadpool(
                        model_router.record_target_success,
                        target,
                        latency_ms,
                    )
                    attribution = _attribution(
                        plan, target, fallback_used=attempt_index > 1
                    )
                    assistant = await run_in_threadpool(
                        repository.update_message,
                        assistant_id,
                        content="".join(chunks),
                        status="complete",
                        **attribution,
                    )
                    finalized = True
                    final_status = "complete"
                    yield _sse(
                        "done",
                        {
                            "conversation_id": conversation_id,
                            "user_message_id": user_message["id"],
                            "assistant_message": assistant,
                        },
                    )
                    return

            info, last_target = last_failure
            if info is None:
                info = classify_failure(ProviderNotConfiguredError())
            current_target = last_target or current_target
            attribution = _attribution(
                plan,
                current_target,
                fallback_used=attempt_index > 1,
            )
            assistant = await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="error",
                **attribution,
            )
            finalized = True
            final_status = "error"
            yield _sse(
                "error",
                {
                    "code": info.code,
                    "message": info.message,
                    "conversation_id": conversation_id,
                    "assistant_message_id": assistant_id,
                    "assistant_message": assistant,
                },
            )
        except (asyncio.CancelledError, GeneratorExit):
            final_status = "cancelled"
            raise
        finally:
            if not finalized:
                try:
                    status = (
                        "cancelled"
                        if final_status in {"streaming", "cancelled"}
                        else "error"
                    )
                    attribution = _attribution(
                        plan,
                        current_target,
                        fallback_used=attempt_index > 1,
                    )
                    repository.update_message(
                        assistant_id,
                        content="".join(chunks),
                        status=status,
                        **attribution,
                    )
                except Exception as exc:
                    logger.error(
                        "message_finalize_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
