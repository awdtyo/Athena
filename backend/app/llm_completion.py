"""Shared non-streaming completion helper with bounded router fallback."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from starlette.concurrency import run_in_threadpool

from backend.app.errors import APIError
from backend.app.routing import (
    FailureInfo,
    RoutePlan,
    RouteTarget,
    classify_failure,
    provider_error_status,
)
from backend.app.token_budget import (
    estimate_messages_tokens,
    shrink_messages_to_budget,
)
from backend.llm.base import (
    ProviderNotConfiguredError,
    ProviderRequestTooLargeError,
)


def _attribution(
    plan: RoutePlan, target: RouteTarget | None, *, fallback_used: bool
) -> dict[str, Any]:
    if target is None:
        return {
            "model_key": None,
            "provider_id": None,
            "model_id": None,
            "route_mode": plan.mode,
            "task_category": plan.task_category,
            "route_reason": plan.route_reason,
            "fallback_used": fallback_used,
        }
    return {
        "model_key": target.model_key,
        "provider_id": target.provider_def.id,
        "model_id": target.model.model_id,
        "route_mode": plan.mode,
        "task_category": plan.task_category,
        "route_reason": plan.route_reason,
        "fallback_used": fallback_used,
    }


def _output_budget(settings: Any, task_category: str, override: int | None) -> int:
    if override is not None:
        return max(1, min(int(override), 32768))
    if task_category == "research_analysis":
        return int(getattr(settings, "llm_max_output_tokens_research", 2048))
    if task_category == "research_planning":
        planner = int(getattr(settings, "research_planner_output_tokens", 384))
        return max(64, min(planner, int(settings.llm_max_output_tokens)))
    return int(settings.llm_max_output_tokens)


def _target_output_budget(
    settings: Any,
    target: RouteTarget,
    task_category: str,
    override: int | None,
) -> int:
    if override is not None:
        return _output_budget(settings, task_category, override)
    if task_category == "research_analysis":
        model_budget = getattr(target.model, "max_output_tokens_research", None)
        if isinstance(model_budget, int) and model_budget > 0:
            return min(
                model_budget,
                int(getattr(settings, "llm_max_output_tokens_research", 2048)),
            )
    if task_category == "research_planning":
        model_budget = getattr(target.model, "max_output_tokens_research", None)
        if isinstance(model_budget, int) and model_budget > 0:
            return min(
                model_budget,
                int(getattr(settings, "research_planner_output_tokens", 384)),
            )
    return _output_budget(settings, task_category, None)


def _input_budget(settings: Any, target: RouteTarget, override: int | None) -> int:
    if override is not None:
        return max(256, int(override))
    model_budget = getattr(target.model, "max_input_tokens", None)
    if isinstance(model_budget, int) and model_budget >= 256:
        return model_budget
    return int(getattr(settings, "research_max_input_tokens", 24000))


async def complete_messages(
    *,
    settings: Any,
    model_router: Any,
    task_category: str,
    messages: list[dict[str, str]],
    max_output_tokens: int | None = None,
    input_token_budget: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """Run a non-streaming completion through the configured model router.

    Applies bounded retry/fallback, safe context shrinking on request-too-large
    errors and health attribution. Never silently falls back to an
    unconfigured or paid provider outside the configured registry.
    """
    plan = await run_in_threadpool(
        model_router.plan_request,
        task_category=task_category,
        temporary_model_key=None,
        conversation_override_key=None,
    )
    max_attempts = settings.routing_max_attempts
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
        output_budget = _target_output_budget(
            settings, target, task_category, max_output_tokens
        )
        token_budget = _input_budget(settings, target, input_token_budget)
        working_messages = shrink_messages_to_budget(messages, token_budget)
        shrink_attempted = False
        started = time.perf_counter()
        while True:
            chunks: list[str] = []
            try:
                async with asyncio.timeout(target.model.timeout_seconds):
                    async for delta in target.provider.stream_chat(
                        working_messages,
                        max_output_tokens=output_budget,
                        temperature=settings.llm_temperature,
                    ):
                        chunks.append(delta)
            except ProviderRequestTooLargeError as exc:
                if not shrink_attempted:
                    shrink_attempted = True
                    shrunk_budget = max(256, token_budget // 2)
                    shrunk = shrink_messages_to_budget(messages, shrunk_budget)
                    if shrunk != working_messages or estimate_messages_tokens(
                        messages
                    ) > shrunk_budget:
                        working_messages = shrunk
                        token_budget = shrunk_budget
                        continue
                info = classify_failure(exc)
                await run_in_threadpool(
                    model_router.record_target_failure,
                    target,
                    info,
                    stream=False,
                )
                last_failure = (info, target)
                if not info.retryable:
                    skipped_providers.add(target.provider_def.id)
                break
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
                    attempts = max_attempts
                    break
                if not info.retryable:
                    skipped_providers.add(target.provider_def.id)
                break
            else:
                latency_ms = round((time.perf_counter() - started) * 1000)
                await run_in_threadpool(
                    model_router.record_target_success, target, latency_ms
                )
                return "".join(chunks), _attribution(
                    plan, target, fallback_used=attempt_index > 1
                )
        if attempts >= max_attempts:
            break

    info, last_target = last_failure
    if info is None:
        info = classify_failure(ProviderNotConfiguredError())
    raise APIError(
        provider_error_status(info.code), info.code, info.message
    )
