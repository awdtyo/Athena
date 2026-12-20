"""Shared conversation turn preparation, routing and streaming helpers.

Text chat and voice turns use the same persistence, identity, memory and model
routing pipeline so the two interfaces cannot drift apart.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from starlette.concurrency import run_in_threadpool

from backend.app.errors import APIError
from backend.app.memory import summarize_messages
from backend.app.prompt import MEMORY_TOOL_INSTRUCTIONS, build_llm_messages
from backend.app.routing import (
    FailureInfo,
    RoutePlan,
    RouteTarget,
    classify_failure,
    provider_error_status,
)
from backend.app.schemas import MessageCreateRequest
from backend.app.tools import ToolError
from backend.llm.base import (
    ProviderNotConfiguredError,
    ProviderResponseError,
    TextDelta,
    ToolCall,
    ToolCallEvent,
)

logger = logging.getLogger("athena")

MAX_CHAT_TOOL_ROUNDS = 3
MAX_CHAT_TOOL_CALLS = 3


class TurnCancelled(Exception):
    """Internal signal used to stop a provider stream on request cancellation."""


@dataclass
class TurnContext:
    conversation_id: str
    plan: RoutePlan
    llm_messages: list[dict[str, Any]]
    user_message: dict[str, Any]
    assistant_placeholder: dict[str, Any]
    assistant_id: str


def load_system_prompt(settings: Any) -> str | None:
    path = settings.system_prompt_file
    if path is None:
        return None
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def attribution(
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


async def _next_or_cancel(
    iterator: Any, cancel_event: asyncio.Event | None
) -> Any:
    if cancel_event is None:
        return await iterator.__anext__()
    if cancel_event.is_set():
        raise TurnCancelled()
    next_task = asyncio.create_task(iterator.__anext__())
    cancel_task = asyncio.create_task(cancel_event.wait())
    try:
        done, _pending = await asyncio.wait(
            {next_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED
        )
        if cancel_task in done and cancel_event.is_set():
            next_task.cancel()
            with suppress(BaseException):
                await next_task
            raise TurnCancelled()
        cancel_task.cancel()
        with suppress(BaseException):
            await cancel_task
        return next_task.result()
    finally:
        for task in (next_task, cancel_task):
            if not task.done():
                task.cancel()
                with suppress(BaseException):
                    await task


class ConversationTurnService:
    """Prepare and execute conversation turns for any user interface."""

    def __init__(
        self,
        *,
        settings: Any,
        repository: Any,
        model_router: Any,
        memory_service: Any,
        identity_prompt: str,
        tool_service: Any = None,
    ) -> None:
        self.settings = settings
        self.repository = repository
        self.model_router = model_router
        self.memory_service = memory_service
        self.identity_prompt = identity_prompt
        self.tool_service = tool_service

    def _chat_tools_for_target(self, target: RouteTarget) -> list[dict[str, Any]]:
        tool_service = self.tool_service
        if tool_service is None:
            return []
        if "tool_calling" not in target.model.capabilities:
            return []
        try:
            return tool_service.registry.chat_model_tools()
        except Exception:
            return []

    @staticmethod
    def _messages_for_target(
        ctx: TurnContext, tools: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        messages = [dict(message) for message in ctx.llm_messages]
        if tools:
            insert_at = (
                len(messages) - 1
                if messages and messages[-1].get("role") == "user"
                else len(messages)
            )
            messages.insert(
                insert_at,
                {"role": "system", "content": MEMORY_TOOL_INSTRUCTIONS},
            )
        return messages

    async def _execute_chat_tool_call(
        self, call: ToolCall, ctx: TurnContext
    ) -> dict[str, Any]:
        tool_service = self.tool_service
        if tool_service is None:
            return {
                "error": {
                    "code": "tool_unavailable",
                    "message": "Tools are not available.",
                }
            }
        try:
            arguments = json.loads(call.arguments or "{}")
        except (TypeError, json.JSONDecodeError):
            return {
                "error": {
                    "code": "invalid_tool_arguments",
                    "message": "Tool arguments were not valid JSON.",
                }
            }
        if not isinstance(arguments, dict):
            return {
                "error": {
                    "code": "invalid_tool_arguments",
                    "message": "Tool arguments must be a JSON object.",
                }
            }
        safe_name = str(call.name)[:80]
        if not tool_service.registry.is_chat_tool_allowed(call.name):
            logger.warning(
                "chat_tool_not_allowed",
                extra={"fields": {"tool_name": safe_name}},
            )
            return {
                "error": {
                    "code": "tool_not_allowed",
                    "message": "That tool is not available in chat.",
                }
            }
        try:
            result = await tool_service.execute_chat_tool(
                call.name,
                arguments,
                conversation_id=ctx.conversation_id,
                message_id=ctx.user_message["id"],
            )
        except ToolError as exc:
            return {"error": {"code": exc.code, "message": exc.public_message}}
        except Exception as exc:
            logger.error(
                "chat_tool_execution_failed",
                extra={
                    "fields": {
                        "tool_name": safe_name,
                        "error_type": type(exc).__name__,
                    }
                },
            )
            return {
                "error": {
                    "code": "tool_execution_failed",
                    "message": "The tool failed.",
                }
            }
        if isinstance(result, dict) and "result" in result:
            return {"tool": call.name, "result": result["result"]}
        return {"tool": call.name, "result": result}

    async def _stream_target_text(
        self,
        *,
        ctx: TurnContext,
        target: RouteTarget,
        settings: Any,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        """Run bounded model/tool rounds for one target and yield text deltas."""
        tools = self._chat_tools_for_target(target)
        messages = self._messages_for_target(ctx, tools)
        tool_calls_used = 0
        memory_writes_used = 0
        max_memory_writes = max(
            1, int(getattr(settings, "memory_auto_write_max_per_turn", 2))
        )
        for round_index in range(MAX_CHAT_TOOL_ROUNDS + 1):
            round_tools = (
                tools
                if (
                    tools
                    and round_index < MAX_CHAT_TOOL_ROUNDS
                    and tool_calls_used < MAX_CHAT_TOOL_CALLS
                )
                else []
            )
            round_text: list[str] = []
            round_calls: list[ToolCall] = []
            async with asyncio.timeout(target.model.timeout_seconds):
                iterator = target.provider.stream_chat_events(
                    messages,
                    tools=round_tools or None,
                    max_output_tokens=settings.llm_max_output_tokens,
                    temperature=settings.llm_temperature,
                ).__aiter__()
                while True:
                    try:
                        event = await _next_or_cancel(iterator, cancel_event)
                    except StopAsyncIteration:
                        break
                    if isinstance(event, TextDelta):
                        if event.text:
                            round_text.append(event.text)
                            yield event.text
                    elif isinstance(event, ToolCallEvent):
                        round_calls.append(event.call)
            if not round_calls:
                return
            if not round_tools:
                raise ProviderResponseError()
            messages.append(
                {
                    "role": "assistant",
                    "content": "".join(round_text),
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": call.arguments,
                            },
                        }
                        for call in round_calls
                    ],
                }
            )
            for call in round_calls:
                if tool_calls_used >= MAX_CHAT_TOOL_CALLS:
                    result: dict[str, Any] = {
                        "error": {
                            "code": "tool_limit_reached",
                            "message": "Too many tool calls for this turn.",
                        }
                    }
                elif call.name == "save_memory" and memory_writes_used >= max_memory_writes:
                    tool_calls_used += 1
                    result = {
                        "error": {
                            "code": "memory_write_limit_reached",
                            "message": "Too many memory writes for this turn.",
                        }
                    }
                else:
                    if call.name == "save_memory":
                        memory_writes_used += 1
                    result = await self._execute_chat_tool_call(call, ctx)
                    tool_calls_used += 1
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "name": call.name,
                        "content": json.dumps(
                            result, ensure_ascii=False, default=str
                        ),
                    }
                )
        raise ProviderResponseError()

    async def prepare(
        self,
        conversation_id: str,
        content: str,
        *,
        task_category: str,
        temporary_model_key: str | None,
    ) -> TurnContext:
        settings = self.settings
        repository = self.repository
        model_router = self.model_router

        conversation = await run_in_threadpool(
            repository.get_conversation, conversation_id
        )
        if conversation is None:
            raise APIError(404, "conversation_not_found", "Conversation not found.")

        plan = await run_in_threadpool(
            model_router.plan_request,
            task_category=task_category,
            temporary_model_key=temporary_model_key,
            conversation_override_key=conversation.get("override_model_key"),
        )

        memory_service = self.memory_service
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
                    content,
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
            identity_prompt=self.identity_prompt,
            behavior_prompt=load_system_prompt(settings),
            history=recent_history,
            current_user_content=content,
            conversation_summary=conversation_summary,
            memory_context=memory_context,
        )

        user_message, assistant_placeholder = await run_in_threadpool(
            repository.start_user_and_assistant_turn,
            conversation_id,
            content,
        )
        assistant_id = assistant_placeholder["id"]
        try:
            await run_in_threadpool(
                memory_service.store_explicit_chat_memory,
                content,
                conversation_id=conversation_id,
                message_id=user_message["id"],
            )
        except Exception as exc:
            logger.error(
                "chat_memory_extraction_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
        return TurnContext(
            conversation_id=conversation_id,
            plan=plan,
            llm_messages=llm_messages,
            user_message=user_message,
            assistant_placeholder=assistant_placeholder,
            assistant_id=assistant_id,
        )

    async def complete_turn(self, ctx: TurnContext) -> dict[str, Any]:
        """Run a non-streaming turn while preserving bounded fallback semantics."""
        settings = self.settings
        repository = self.repository
        model_router = self.model_router
        plan = ctx.plan
        assistant_id = ctx.assistant_id
        user_message = ctx.user_message
        max_attempts = settings.routing_max_attempts

        chunks: list[str] = []
        attempts = 0
        attempt_index = 0
        skipped_providers: set[str] = set()
        last_failure: tuple[FailureInfo | None, RouteTarget | None] = (None, None)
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
                async for delta in self._stream_target_text(
                    ctx=ctx,
                    target=target,
                    settings=settings,
                ):
                    chunks.append(delta)
            except (asyncio.CancelledError, GeneratorExit):
                attr = attribution(plan, target, fallback_used=attempt_index > 1)
                await run_in_threadpool(
                    repository.update_message,
                    assistant_id,
                    content="".join(chunks),
                    status="cancelled",
                    **attr,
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
                attr = attribution(plan, target, fallback_used=attempt_index > 1)
                assistant = await run_in_threadpool(
                    repository.update_message,
                    assistant_id,
                    content="".join(chunks),
                    status="complete",
                    **attr,
                )
                return {
                    "conversation_id": ctx.conversation_id,
                    "user_message": user_message,
                    "assistant_message": assistant,
                }

        info, last_target = last_failure
        if info is None:
            info = classify_failure(ProviderNotConfiguredError())
        attr = attribution(plan, last_target, fallback_used=attempt_index > 1)
        await run_in_threadpool(
            repository.update_message,
            assistant_id,
            content="",
            status="error",
            **attr,
        )
        status_code = provider_error_status(info.code)
        raise APIError(status_code, info.code, info.message)

    async def stream_turn(
        self,
        ctx: TurnContext,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """Yield start/delta/done/error/cancelled events for one turn."""
        settings = self.settings
        repository = self.repository
        model_router = self.model_router
        plan = ctx.plan
        assistant_id = ctx.assistant_id
        user_message = ctx.user_message
        conversation_id = ctx.conversation_id
        max_attempts = settings.routing_max_attempts

        chunks: list[str] = []
        final_status = "streaming"
        finalized = False
        current_target: RouteTarget | None = None
        attempts = 0
        attempt_index = 0
        emitted = False
        skipped_providers: set[str] = set()
        last_failure: tuple[FailureInfo | None, RouteTarget | None] = (None, None)
        try:
            yield (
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
                    iterator = self._stream_target_text(
                        ctx=ctx,
                        target=target,
                        settings=settings,
                        cancel_event=cancel_event,
                    ).__aiter__()
                    while True:
                        try:
                            delta = await _next_or_cancel(iterator, cancel_event)
                        except StopAsyncIteration:
                            break
                        chunks.append(delta)
                        emitted = True
                        yield ("delta", {"text": delta})
                except TurnCancelled:
                    raise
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
                    latency_ms = round((time.perf_counter() - started) * 1000)
                    await run_in_threadpool(
                        model_router.record_target_success,
                        target,
                        latency_ms,
                    )
                    attr = attribution(plan, target, fallback_used=attempt_index > 1)
                    assistant = await run_in_threadpool(
                        repository.update_message,
                        assistant_id,
                        content="".join(chunks),
                        status="complete",
                        **attr,
                    )
                    finalized = True
                    final_status = "complete"
                    yield (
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
            attr = attribution(
                plan,
                current_target,
                fallback_used=attempt_index > 1,
            )
            assistant = await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="error",
                **attr,
            )
            finalized = True
            final_status = "error"
            yield (
                "error",
                {
                    "code": info.code,
                    "message": info.message,
                    "conversation_id": conversation_id,
                    "assistant_message_id": assistant_id,
                    "assistant_message": assistant,
                },
            )
        except TurnCancelled:
            final_status = "cancelled"
            attr = attribution(
                plan,
                current_target,
                fallback_used=attempt_index > 1,
            )
            assistant = await run_in_threadpool(
                repository.update_message,
                assistant_id,
                content="".join(chunks),
                status="cancelled",
                **attr,
            )
            finalized = True
            yield (
                "cancelled",
                {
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
                    attr = attribution(
                        plan,
                        current_target,
                        fallback_used=attempt_index > 1,
                    )
                    repository.update_message(
                        assistant_id,
                        content="".join(chunks),
                        status=status,
                        **attr,
                    )
                except Exception as exc:
                    logger.error(
                        "message_finalize_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )

    async def run_request(self, request: Any, conversation_id: str, payload: MessageCreateRequest) -> Any:
        """Execute a text chat request using the shared turn service."""
        settings = self.settings
        if not payload.content.strip():
            raise APIError(422, "invalid_message", "Message must not be empty.")
        if len(payload.content) > settings.chat_max_message_chars:
            raise APIError(422, "message_too_long", "Message is too long.")
        ctx = await self.prepare(
            conversation_id,
            payload.content,
            task_category=payload.task_category,
            temporary_model_key=payload.temporary_model_key,
        )
        if not payload.stream:
            return await self.complete_turn(ctx)
        return ctx
