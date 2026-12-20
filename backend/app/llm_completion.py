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
from backend.llm.base import ProviderNotConfiguredError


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


async def complete_messages(
    *,
    settings: Any,
    model_router: Any,
    task_category: str,
    messages: list[dict[str, str]],
) -> tuple[str, dict[str, Any]]:
    """Run a non-streaming completion through the configured model router.

    Applies the same bounded retry/fallback and health attribution semantics
    as conversation turns. Never silently falls back to an unconfigured or
    paid provider outside the configured registry.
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
        chunks: list[str] = []
        started = time.perf_counter()
        try:
            async with asyncio.timeout(target.model.timeout_seconds):
                async for delta in target.provider.stream_chat(
                    messages,
                    max_output_tokens=settings.llm_max_output_tokens,
                    temperature=settings.llm_temperature,
                ):
                    chunks.append(delta)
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
        latency_ms = round((time.perf_counter() - started) * 1000)
        await run_in_threadpool(model_router.record_target_success, target, latency_ms)
        return "".join(chunks), _attribution(
            plan, target, fallback_used=attempt_index > 1
        )

    info, last_target = last_failure
    if info is None:
        info = classify_failure(ProviderNotConfiguredError())
    raise APIError(
        provider_error_status(info.code), info.code, info.message
    )
