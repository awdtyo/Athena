"""Conversation CRUD and streaming/non-streaming text chat endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import ConversationCreateRequest, MessageCreateRequest
from backend.llm.base import (
    ProviderError,
    ProviderNotConfiguredError,
    ProviderTimeoutError,
)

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


def _provider_error_details(exc: ProviderError) -> tuple[int, str, str]:
    code = getattr(exc, "code", "provider_error")
    message = getattr(exc, "public_message", "The provider request failed.")
    if isinstance(exc, ProviderNotConfiguredError):
        return 503, code, message
    if isinstance(exc, ProviderTimeoutError):
        return 504, code, message
    if code == "provider_rate_limited":
        return 503, code, message
    return 502, code, message


def _log_provider_failure(provider: Any, code: str, *, stream: bool) -> None:
    logger.warning(
        "provider_request_failed",
        extra={
            "fields": {
                "provider": getattr(provider, "name", "unknown"),
                "model": getattr(provider, "model", "unknown"),
                "error_code": code,
                "stream": stream,
            }
        },
    )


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


@router.post("/{conversation_id}/messages")
async def send_message(
    conversation_id: str,
    payload: MessageCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> Any:
    settings = request.app.state.settings
    repository = request.app.state.conversations
    provider = request.app.state.provider

    if not payload.content.strip():
        raise APIError(422, "invalid_message", "Message must not be empty.")
    if len(payload.content) > settings.chat_max_message_chars:
        raise APIError(422, "message_too_long", "Message is too long.")
    if provider is None or not provider.is_configured:
        raise APIError(
            503, "provider_not_configured", "No LLM provider is configured."
        )

    conversation = await run_in_threadpool(
        repository.get_conversation, conversation_id
    )
    if conversation is None:
        raise APIError(404, "conversation_not_found", "Conversation not found.")

    history = await run_in_threadpool(
        repository.get_completed_messages,
        conversation_id,
        limit=settings.chat_max_history_messages,
    )
    llm_messages: list[dict[str, str]] = []
    system_prompt = _load_system_prompt(settings)
    if system_prompt:
        llm_messages.append({"role": "system", "content": system_prompt})
    for message in history:
        if message["role"] in {"user", "assistant"} and message["content"]:
            llm_messages.append(
                {"role": message["role"], "content": message["content"]}
            )
    llm_messages.append({"role": "user", "content": payload.content})

    user_message, assistant_placeholder = await run_in_threadpool(
        repository.start_user_and_assistant_turn,
        conversation_id,
        payload.content,
    )
    assistant_id = assistant_placeholder["id"]

    if not payload.stream:
        chunks: list[str] = []
        try:
            async with asyncio.timeout(settings.llm_timeout_seconds):
                async for delta in provider.stream_chat(
                    llm_messages,
                    max_output_tokens=settings.llm_max_output_tokens,
                    temperature=settings.llm_temperature,
                ):
                    chunks.append(delta)
        except asyncio.CancelledError:
            await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="cancelled",
            )
            raise
        except TimeoutError:
            await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="error",
            )
            _log_provider_failure(provider, "provider_timeout", stream=False)
            raise APIError(
                504, "provider_timeout", ProviderTimeoutError.public_message
            ) from None
        except ProviderError as exc:
            status_code, code, message = _provider_error_details(exc)
            await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="error",
            )
            _log_provider_failure(provider, code, stream=False)
            raise APIError(status_code, code, message) from None
        except Exception as exc:
            await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="error",
            )
            logger.error(
                "provider_unexpected_error",
                extra={
                    "fields": {
                        "provider": getattr(provider, "name", "unknown"),
                        "model": getattr(provider, "model", "unknown"),
                        "error_type": type(exc).__name__,
                    }
                },
            )
            raise APIError(500, "internal_error", "Internal server error.") from None

        assistant = await run_in_threadpool(
            repository.update_message,
            assistant_id,
            content="".join(chunks),
            status="complete",
        )
        return {
            "conversation_id": conversation_id,
            "user_message": user_message,
            "assistant_message": assistant,
        }

    async def event_stream() -> AsyncIterator[str]:
        chunks: list[str] = []
        final_status = "streaming"
        finalized = False
        try:
            yield _sse(
                "start",
                {
                    "conversation_id": conversation_id,
                    "user_message_id": user_message["id"],
                    "assistant_message_id": assistant_id,
                },
            )
            try:
                async with asyncio.timeout(settings.llm_timeout_seconds):
                    async for delta in provider.stream_chat(
                        llm_messages,
                        max_output_tokens=settings.llm_max_output_tokens,
                        temperature=settings.llm_temperature,
                    ):
                        chunks.append(delta)
                        yield _sse("delta", {"text": delta})
            except TimeoutError:
                final_status = "error"
                code = "provider_timeout"
                message = ProviderTimeoutError.public_message
                _log_provider_failure(provider, code, stream=True)
            except ProviderError as exc:
                final_status = "error"
                code, message = (
                    getattr(exc, "code", "provider_error"),
                    getattr(exc, "public_message", "The provider request failed."),
                )
                _log_provider_failure(provider, code, stream=True)
            except Exception as exc:
                final_status = "error"
                code = "internal_error"
                message = "Internal server error."
                logger.error(
                    "provider_unexpected_error",
                    extra={
                        "fields": {
                            "provider": getattr(provider, "name", "unknown"),
                            "model": getattr(provider, "model", "unknown"),
                            "error_type": type(exc).__name__,
                        }
                    },
                )
            else:
                assistant = run_in_threadpool(
                    repository.update_message,
                    assistant_id,
                    content="".join(chunks),
                    status="complete",
                )
                assistant = await assistant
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

            assistant = await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="error",
            )
            finalized = True
            yield _sse(
                "error",
                {
                    "code": code,
                    "message": message,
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
                    repository.update_message(
                        assistant_id,
                        content="".join(chunks),
                        status=status,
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
