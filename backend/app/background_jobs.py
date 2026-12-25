"""Bounded, durable, approval-gated background chat task manager.

A background job is explicitly created with ``/background <task>`` and runs
independently of the HTTP request. It reuses the normal chat tool pipeline
(shortlisting, tiers, taint tracking, untrusted wrappers and approvals) while
checkpointing each model/tool step in SQLite so restarts are safe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import suppress
from datetime import datetime, timezone
from typing import Any

from starlette.concurrency import run_in_threadpool

from backend.app.background_jobs_repository import (
    BackgroundJobExistsError,
    BackgroundJobNotFoundError,
    BackgroundJobsRepository,
    SAFE_PHASES,
    WRITE_PHASES,
    serialize_job,
)
from backend.app.conversation_turns import (
    TurnContext,
    _google_audit_result,
    _google_safe_error,
    _google_service_from_name,
    _safe_tool_summary,
    _sanitize_value,
    _sources_from_result,
    _tool_is_google,
    _tool_result_limit,
    _urls_from_text,
    _wrap_tool_result,
)
from backend.app.notifications import NotificationService
from backend.app.prompt import (
    GOOGLE_TOOL_INSTRUCTIONS,
    MEMORY_TOOL_INSTRUCTIONS,
    TOOL_USE_INSTRUCTIONS,
    build_current_time_context,
    build_llm_messages,
)
from backend.app.routing import classify_failure
from backend.app.style_notes import load_style_notes
from backend.app.tools import (
    ToolError,
    ToolExecutionError,
)
from backend.llm.base import (
    ProviderRateLimitError,
    TextDelta,
    ToolCall,
    ToolCallEvent,
)

logger = logging.getLogger("athena")

READ_ONLY_APPROVAL_TOOLS = frozenset(
    {
        "web_search",
        "read_webpage",
        "web_research",
        "summarize_document_external",
    }
)

ASK_USER_TOOL_NAME = "ask_user"
ASK_USER_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": ASK_USER_TOOL_NAME,
        "description": (
            "Ask the user one concise free-form question when a required detail "
            "is missing and cannot be found with tools. Provide only the question "
            "as plain text, never credentials or secrets."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question": {
                    "type": "string",
                    "description": "Short, specific question for the user.",
                }
            },
            "required": ["question"],
            "additionalProperties": False,
        },
    },
}

# Notification text is fixed and generic; goals, questions, answers, tool
# output and secrets are never placed in notification titles or bodies.
_NOTIFICATION_COPY: dict[str, tuple[str, str]] = {
    "background_started": ("Background task started", "Open the conversation for progress."),
    "background_approval": (
        "Background task needs approval",
        "Open the conversation to review the request.",
    ),
    "background_question": (
        "Background task has a question",
        "Open the conversation to answer it.",
    ),
    "background_completed": (
        "Background task completed",
        "Open the conversation for the result.",
    ),
    "background_failed": (
        "Background task failed",
        "Open the conversation for details.",
    ),
    "background_needs_attention": (
        "Background task needs attention",
        "Open the conversation to review and retry it.",
    ),
}

_MAX_SAFE_RESULT_CHARS = 8000


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _load(value: Any, default: Any) -> Any:
    if not isinstance(value, str) or not value:
        return default
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed is not None else default


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _clip_text(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)].rstrip() + "..."


class BackgroundJobManager:
    """Owns background task workers, transitions, recovery and expiry."""

    def __init__(
        self,
        *,
        settings: Any,
        jobs_repository: BackgroundJobsRepository,
        notifications: NotificationService,
        tool_service: Any,
        turn_service: Any,
    ) -> None:
        self.settings = settings
        self.jobs = jobs_repository
        self.notifications = notifications
        self.tool_service = tool_service
        self.turns = turn_service
        self.repository = turn_service.repository
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._semaphore: asyncio.Semaphore | None = None
        self._shutting_down = False
        self._expiry_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    @property
    def active_count(self) -> int:
        return sum(1 for task in self._tasks.values() if not task.done())

    def _get_semaphore(self) -> asyncio.Semaphore:
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(
                max(1, int(self.settings.background_max_concurrent_jobs))
            )
        return self._semaphore

    def _notification(
        self, kind: str, *, in_app_only: bool = False
    ) -> dict[str, Any]:
        title, body = _NOTIFICATION_COPY.get(
            kind, ("Background task update", "Open the conversation for details.")
        )
        return self.notifications.build_record(
            kind=kind,
            title=title,
            body=body,
            priority="normal",
            action_label="Open chat",
            action_target="chat",
            in_app_only=in_app_only,
        )

    def _schedule(self, job_id: str) -> None:
        if self._shutting_down:
            return
        existing = self._tasks.get(job_id)
        if existing is not None and not existing.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(
            self._run_job(job_id), name=f"athena-background-job-{job_id}"
        )
        self._tasks[job_id] = task
        task.add_done_callback(
            lambda finished, jid=job_id: self._forget(jid, finished)
        )

    def _forget(self, job_id: str, task: asyncio.Task[None]) -> None:
        if self._tasks.get(job_id) is task:
            self._tasks.pop(job_id, None)
            self._cancel_events.pop(job_id, None)

    # ------------------------------------------------------------------
    # Command operations
    # ------------------------------------------------------------------

    def create_job(
        self, conversation_id: str, *, content: str, goal: str
    ) -> dict[str, Any]:
        conversation = self.repository.get_conversation(conversation_id)
        if conversation is None:
            from backend.app.repositories import ConversationNotFoundError

            raise ConversationNotFoundError(conversation_id)
        model_router = self.turns.model_router
        plan = model_router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=conversation.get("override_model_key"),
        )
        target = plan.targets[0] if plan.targets else None
        if target is None:
            from backend.app.errors import APIError

            raise APIError(
                503,
                "provider_not_configured",
                "No model provider is available for background tasks.",
            )
        recent_history, _older, _older_count = (
            self.repository.get_completed_history_window(
                conversation_id,
                recent_limit=int(self.settings.chat_max_history_messages),
                older_limit=0,
            )
        )
        memory_context: str | None = None
        try:
            relevant = self.turns.memory_service.retrieve_for_prompt(
                goal,
                exclude_subjects={f"conversation_summary:{conversation_id}"},
                space_id=conversation.get("space_id"),
            )
            memory_context = self.turns.memory_service.build_memory_context(
                relevant
            )
        except Exception:
            memory_context = None
        llm_messages = build_llm_messages(
            identity_prompt=self.turns.identity_prompt,
            behavior_prompt=self._system_prompt(),
            history=recent_history,
            current_user_content=goal,
            memory_context=memory_context,
            current_time_context=build_current_time_context(
                timezone_name=self.settings.timezone
            ),
            style_notes=self._style_notes(),
        )
        ctx = self._make_context(
            job={
                "id": "pending",
                "conversation_id": conversation_id,
                "user_message_id": "pending",
                "assistant_message_id": "pending",
                "goal": goal,
                "max_steps": int(self.settings.background_max_steps),
                "max_runtime_seconds": float(
                    self.settings.background_max_runtime_seconds
                ),
                "max_retries": int(self.settings.background_max_retries),
            },
            messages=llm_messages,
            target=target,
            plan=plan,
            assistant_id="pending",
            user_message_id="pending",
        )
        tools = self._tools_for(ctx, target)
        if tools:
            instructions = (
                f"{MEMORY_TOOL_INSTRUCTIONS}\n\n{TOOL_USE_INSTRUCTIONS}"
            )
            if any(_tool_is_google(tool) for tool in tools):
                instructions = f"{instructions}\n\n{GOOGLE_TOOL_INSTRUCTIONS}"
            insert_at = (
                len(llm_messages) - 1
                if llm_messages and llm_messages[-1].get("role") == "user"
                else len(llm_messages)
            )
            llm_messages.insert(
                insert_at, {"role": "system", "content": instructions}
            )
        state = self._initial_state(goal)
        route = {
            "model_key": target.model_key,
            "provider_id": target.provider_def.id,
            "model_id": target.model.model_id,
            "route_mode": getattr(plan, "mode", "auto"),
            "task_category": "everyday_conversation",
            "route_reason": getattr(plan, "route_reason", None),
            "fallback_used": False,
        }
        job = self.jobs.create_job(
            conversation_id=conversation_id,
            goal=goal,
            user_content=content,
            messages=llm_messages,
            state=state,
            max_steps=int(self.settings.background_max_steps),
            max_runtime_seconds=float(
                self.settings.background_max_runtime_seconds
            ),
            max_retries=int(self.settings.background_max_retries),
            placeholder_content="Background task queued.",
            start_notification=self._notification(
                "background_started", in_app_only=True
            ),
            model_route=route,
        )
        self._schedule(job["id"])
        return job

    def list_for_conversation(
        self, conversation_id: str, *, limit: int = 10
    ) -> list[dict[str, Any]]:
        return self.jobs.list_for_conversation(conversation_id, limit=limit)

    def get_for_conversation(
        self, job_id: str, conversation_id: str
    ) -> dict[str, Any] | None:
        return self.jobs.get_for_conversation(job_id, conversation_id)

    def get_active(self, conversation_id: str) -> dict[str, Any] | None:
        return self.jobs.get_active(conversation_id)

    def get_latest(self, conversation_id: str) -> dict[str, Any] | None:
        return self.jobs.get_latest(conversation_id)

    def get_waiting_user(self, conversation_id: str) -> dict[str, Any] | None:
        return self.jobs.get_waiting_user(conversation_id)

    def find_by_approval(self, approval_id: str) -> dict[str, Any] | None:
        return self.jobs.find_by_approval(approval_id)

    def cancel_job(self, job_id: str) -> dict[str, Any] | None:
        updated = self.jobs.cancel_job(job_id)
        if updated is None:
            return None
        self._cancel_worker(job_id)
        return updated

    def _cancel_worker(self, job_id: str) -> None:
        event = self._cancel_events.get(job_id)
        if event is not None:
            event.set()
        task = self._tasks.get(job_id)
        if task is not None and not task.done():
            task.cancel()

    def retry_job(self, job_id: str) -> dict[str, Any] | None:
        job = self.jobs.get(job_id)
        if job is None:
            raise BackgroundJobNotFoundError(job_id)
        preserve = (
            job.get("status") == "needs_attention"
            and job.get("phase") in WRITE_PHASES
        )
        updated = self.jobs.retry_job(job_id, preserve_pending=preserve)
        if updated is not None:
            self._schedule(job_id)
        return updated

    def answer_question(
        self, conversation_id: str, *, answer: str
    ) -> dict[str, Any] | None:
        job = self.jobs.get_waiting_user(conversation_id)
        if job is None:
            return None
        messages = _load(job.get("messages_json"), [])
        if not isinstance(messages, list):
            messages = []
        state = self._decode_state(job.get("state_json"))
        pending = _load(job.get("pending_json"), {})
        tool_call_id = (
            pending.get("tool_call_id")
            if isinstance(pending, dict)
            else None
        ) or "ask_user"
        limits = self.turns._policy().limits
        payload = {"tool": ASK_USER_TOOL_NAME, "result": {"answer": answer}}
        wrapped = _wrap_tool_result(
            payload, _tool_result_limit(ASK_USER_TOOL_NAME, limits)
        )
        messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "name": ASK_USER_TOOL_NAME,
                "content": wrapped,
            }
        )
        ack = "Answer received. The background task will continue."
        updated = self.jobs.answer_question(
            job["id"],
            answer=answer,
            ack_content=ack,
            messages=messages,
            state=self._encode_state(state),
        )
        if updated is None:
            return None
        self._schedule(job["id"])
        return updated

    def resume_from_approval(
        self, job_id: str, approval_id: str
    ) -> dict[str, Any] | None:
        updated = self.jobs.resume_from_approval(job_id, approval_id)
        if updated is not None:
            self._schedule(job_id)
        return updated

    def handle_approval_rejected(
        self, job_id: str, approval_id: str
    ) -> dict[str, Any] | None:
        self._cancel_worker(job_id)
        return self.jobs.approval_rejected(
            job_id,
            approval_id,
            placeholder_content=(
                "Background task cancelled because the approval was rejected."
            ),
            notification=self._notification("background_failed"),
        )

    def expire_waiting_approvals(self) -> int:
        """Fail waiting jobs whose linked approval request has expired."""
        if self.tool_service is None:
            return 0
        try:
            self.tool_service._expire_stale()
        except Exception:
            logger.error(
                "background_approval_expire_check_failed",
                extra={"fields": {"error_type": "expire_failed"}},
            )
        expired = 0
        now = datetime.now(timezone.utc)
        repository = getattr(self.tool_service, "repository", None)
        for job in self.jobs.list_waiting_approval():
            approval_id = job.get("approval_id")
            if not approval_id or repository is None:
                continue
            try:
                record = repository.get_approval(approval_id)
            except Exception:
                record = None
            if record is None:
                continue
            status = record.get("status")
            expires_at = _parse_iso(record.get("expires_at"))
            is_expired = status == "expired" or (
                status in {"pending", "approved"}
                and expires_at is not None
                and expires_at <= now
            )
            if not is_expired:
                continue
            updated = self.jobs.approval_expired(
                job["id"],
                approval_id,
                placeholder_content=(
                    "Background task stopped because the approval request expired."
                ),
                notification=self._notification("background_failed"),
            )
            if updated is not None:
                expired += 1
                self._cancel_worker(job["id"])
        return expired

    # ------------------------------------------------------------------
    # Startup recovery / shutdown
    # ------------------------------------------------------------------

    async def recover_on_startup(self) -> None:
        """Recover persisted jobs left by a previous process."""
        self._shutting_down = False
        for job in self.jobs.list_by_status(("running",)):
            phase = job.get("phase")
            if phase in WRITE_PHASES:
                await run_in_threadpool(
                    self.jobs.needs_attention,
                    job["id"],
                    error_code="interrupted_during_write",
                    error_message=(
                        "The server restarted while a write action may have "
                        "executed. Review the conversation, then retry manually."
                    ),
                    placeholder_content=(
                        "Background task interrupted during a write action. "
                        "Review the result and retry manually if needed."
                    ),
                    notification=self._notification(
                        "background_needs_attention"
                    ),
                )
            else:
                await run_in_threadpool(self.jobs.requeue_safe, job["id"])
        self.expire_waiting_approvals()
        for job in self.jobs.list_queued():
            if self._shutting_down:
                break
            self._schedule(job["id"])

    async def start_expiry_loop(self) -> None:
        if self._expiry_task is not None and not self._expiry_task.done():
            return
        interval = float(self.settings.background_expiry_poll_seconds)
        self._expiry_task = asyncio.create_task(
            self._expiry_loop(interval), name="athena-background-expiry"
        )

    async def _expiry_loop(self, interval: float) -> None:
        try:
            while True:
                try:
                    await run_in_threadpool(self.expire_waiting_approvals)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error(
                        "background_expiry_loop_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
                await asyncio.sleep(max(0.05, interval))
        except asyncio.CancelledError:
            return

    async def shutdown(self) -> None:
        """Safely pause running jobs so they can resume next startup."""
        self._shutting_down = True
        if self._expiry_task is not None and not self._expiry_task.done():
            self._expiry_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._expiry_task
        self._expiry_task = None
        for event in list(self._cancel_events.values()):
            event.set()
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._cancel_events.clear()
        # Any job that was running and not safely handled by worker shutdown
        # gets the conservative restart treatment.
        for job in await run_in_threadpool(self.jobs.list_running):
            await self._handle_worker_cancelled(job["id"])

    # ------------------------------------------------------------------
    # Worker lifecycle
    # ------------------------------------------------------------------

    async def _run_job(self, job_id: str) -> None:
        semaphore = self._get_semaphore()
        async with semaphore:
            if self._shutting_down:
                return
            job = await run_in_threadpool(self.jobs.start_attempt, job_id)
            if job is None:
                return
            cancel_event = asyncio.Event()
            self._cancel_events[job_id] = cancel_event
            try:
                await self._loop(job_id, cancel_event)
            except asyncio.CancelledError:
                await self._handle_worker_cancelled(job_id)
                raise
            except Exception as exc:
                logger.error(
                    "background_job_unexpected_error",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
                await self._handle_unexpected(job_id, exc)
            finally:
                if self._cancel_events.get(job_id) is cancel_event:
                    self._cancel_events.pop(job_id, None)

    async def _handle_worker_cancelled(self, job_id: str) -> None:
        job = await run_in_threadpool(self.jobs.get, job_id)
        if job is None or job.get("status") != "running":
            return
        if job.get("phase") in WRITE_PHASES:
            await run_in_threadpool(
                self.jobs.needs_attention,
                job_id,
                error_code="interrupted_during_write",
                error_message=(
                    "The background task was interrupted while a write action "
                    "may have executed. Review the conversation and retry "
                    "manually if needed."
                ),
                placeholder_content=(
                    "Background task interrupted during a write action. "
                    "Review the result and retry manually if needed."
                ),
                notification=self._notification("background_needs_attention"),
            )
        else:
            await run_in_threadpool(self.jobs.requeue_safe, job_id)

    async def _handle_unexpected(self, job_id: str, exc: Exception) -> None:
        job = await run_in_threadpool(self.jobs.get, job_id)
        if job is None or job.get("status") != "running":
            return
        if job.get("phase") in WRITE_PHASES:
            await run_in_threadpool(
                self.jobs.needs_attention,
                job_id,
                error_code="tool_execution_uncertain",
                error_message=(
                    "The background task hit an unexpected error during a write "
                    "action. Review the conversation and retry manually."
                ),
                placeholder_content=(
                    "Background task needs attention after an unexpected error."
                ),
                notification=self._notification("background_needs_attention"),
            )
            return
        await run_in_threadpool(
            self.jobs.fail_job,
            job_id,
            error_code="background_job_error",
            error_message="The background task failed unexpectedly.",
            placeholder_content="Background task failed unexpectedly.",
            notification=self._notification("background_failed"),
        )

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    async def _loop(self, job_id: str, cancel_event: asyncio.Event) -> None:
        while True:
            if cancel_event.is_set():
                return
            job = await run_in_threadpool(self.jobs.get, job_id)
            if job is None or job.get("status") != "running":
                return
            messages = _load(job.get("messages_json"), [])
            if not isinstance(messages, list):
                messages = []
            state = self._decode_state(job.get("state_json"))
            pending = _load(job.get("pending_json"), None)
            if not isinstance(pending, dict):
                pending = None
            steps_used = int(job.get("steps_used") or 0)
            tool_calls_used = int(job.get("tool_calls_used") or 0)
            max_steps = int(job.get("max_steps") or 0)
            deadline = _parse_iso(job.get("deadline_at"))
            now = datetime.now(timezone.utc)

            if cancel_event.is_set():
                return
            if deadline is not None and now >= deadline:
                await self._fail(
                    job,
                    messages=messages,
                    state=state,
                    error_code="background_timeout",
                    error_message="The background task runtime limit was reached.",
                    placeholder=(
                        "Background task stopped because the runtime limit was reached."
                    ),
                    notification_kind="background_failed",
                )
                return

            plan = self._plan_for(job)
            target = plan.targets[0] if plan.targets else None
            if target is None:
                await self._fail(
                    job,
                    messages=messages,
                    state=state,
                    error_code="provider_not_configured",
                    error_message="No model provider is available.",
                    placeholder="Background task failed: no model is configured.",
                    notification_kind="background_failed",
                )
                return
            ctx = self._make_context(
                job=job,
                messages=messages,
                target=target,
                plan=plan,
                assistant_id=job["assistant_message_id"],
                user_message_id=job["user_message_id"],
            )
            limits = self.turns._policy().limits
            tiers = self.turns._effective_tiers(ctx)

            if pending is not None and pending.get("kind") == "approval":
                await self._handle_pending_approval(
                    job=job,
                    ctx=ctx,
                    target=target,
                    messages=messages,
                    state=state,
                    pending=pending,
                    limits=limits,
                    tiers=tiers,
                    steps_used=steps_used,
                    tool_calls_used=tool_calls_used,
                )
                continue

            if pending is not None and pending.get("kind") == "tool":
                if steps_used >= max_steps:
                    await self._fail(
                        job,
                        messages=messages,
                        state=state,
                        error_code="step_limit_reached",
                        error_message="The background task step limit was reached.",
                        placeholder=(
                            "Background task stopped because the step limit was reached."
                        ),
                        notification_kind="background_failed",
                    )
                    return
                steps_used += 1
                tool_calls_used += 1
                call = ToolCall(
                    id=str(pending.get("tool_call_id") or "call"),
                    name=str(pending.get("tool_name") or ""),
                    arguments=pending.get("arguments") or "{}",
                )
                phase = self._phase_for_tool(call.name)
                progress = f"Running tool {_clip_text(call.name, 60)}..."
                if not await run_in_threadpool(
                    self.jobs.save_checkpoint,
                    job_id,
                    phase=phase,
                    pending=pending,
                    messages=messages,
                    state=self._encode_state(state),
                    steps_used=steps_used,
                    tool_calls_used=tool_calls_used,
                    progress=progress,
                    progress_info={
                        "stage": "tool",
                        "tool": _clip_text(call.name, 60),
                    },
                    placeholder_content=progress,
                ):
                    return
                await self._dispatch_pending_tool(
                    job=job,
                    ctx=ctx,
                    target=target,
                    messages=messages,
                    state=state,
                    pending=pending,
                    limits=limits,
                    tiers=tiers,
                    steps_used=steps_used,
                    tool_calls_used=tool_calls_used,
                )
                continue

            # Model round.
            if steps_used >= max_steps:
                await self._fail(
                    job,
                    messages=messages,
                    state=state,
                    error_code="step_limit_reached",
                    error_message="The background task step limit was reached.",
                    placeholder=(
                        "Background task stopped because the step limit was reached."
                    ),
                    notification_kind="background_failed",
                )
                return
            steps_used += 1
            if not await run_in_threadpool(
                self.jobs.save_checkpoint,
                job_id,
                phase="model",
                messages=messages,
                state=self._encode_state(state),
                pending=None,
                steps_used=steps_used,
                tool_calls_used=tool_calls_used,
                progress="Thinking...",
                progress_info={"stage": "model", "step": steps_used},
                placeholder_content="Background task running.",
            ):
                return
            remaining = (
                (deadline - datetime.now(timezone.utc)).total_seconds()
                if deadline is not None
                else float(job["max_runtime_seconds"])
            )
            if remaining <= 0:
                await self._fail(
                    job,
                    messages=messages,
                    state=state,
                    error_code="background_timeout",
                    error_message="The background task runtime limit was reached.",
                    placeholder=(
                        "Background task stopped because the runtime limit was reached."
                    ),
                    notification_kind="background_failed",
                )
                return
            round_tools = self._tools_for(ctx, target, state)
            if round_tools and tiers:
                round_tools = round_tools + [ASK_USER_SCHEMA]
            try:
                round_text, raw_calls = await self._call_model(
                    target=target,
                    messages=messages,
                    tools=round_tools if tiers else [],
                    timeout_seconds=min(
                        float(target.model.timeout_seconds), remaining
                    ),
                    cancel_event=cancel_event,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                retries_used = int(job.get("retries_used") or 0)
                retry_limit = int(job.get("max_retries") or 0)
                if retries_used < retry_limit and not cancel_event.is_set():
                    retries_used += 1
                    await run_in_threadpool(
                        self.jobs.save_checkpoint,
                        job_id,
                        phase="model",
                        retries_used=retries_used,
                        messages=messages,
                        state=self._encode_state(state),
                        progress="Retrying after a model error...",
                        progress_info={"stage": "model_retry"},
                        placeholder_content="Background task running.",
                    )
                    await asyncio.sleep(0.05)
                    continue
                info = classify_failure(exc)
                await self._fail(
                    job,
                    messages=messages,
                    state=state,
                    error_code=info.code or "provider_error",
                    error_message=info.message,
                    placeholder="Background task failed: the model request failed.",
                    notification_kind="background_failed",
                )
                return

            if not raw_calls:
                text = "".join(round_text).strip()
                result = text or "Background task completed without a written result."
                result = _clip_text(result, _MAX_SAFE_RESULT_CHARS)
                messages.append({"role": "assistant", "content": result})
                await self._complete(job, messages=messages, state=state, result=result)
                return

            round_index = int(state.get("round_index") or 0)
            state["round_index"] = round_index + 1
            seen_ids: set[str] = set()
            normalized: list[ToolCall] = []
            for index, raw in enumerate(raw_calls):
                call_id = raw.id or f"call_{round_index}_{index}"
                if call_id in seen_ids:
                    call_id = f"{call_id}_{index}"
                seen_ids.add(call_id)
                normalized.append(
                    ToolCall(
                        id=call_id,
                        name=raw.name,
                        arguments=raw.arguments,
                        finish_reason=raw.finish_reason,
                        thought_signature=raw.thought_signature,
                    )
                )
            include_sigs = bool(
                getattr(target.provider, "supports_thought_signatures", False)
            )
            messages.append(
                {
                    "role": "assistant",
                    "content": "".join(round_text),
                    "tool_calls": self.turns._assistant_tool_call_payload(
                        normalized, include_thought_signatures=include_sigs
                    ),
                }
            )
            first = normalized[0]
            pending = {
                "kind": "tool",
                "tool_call_id": first.id,
                "tool_name": first.name,
                "arguments": first.arguments,
                "round_index": round_index,
                "remaining": [
                    {
                        "id": call.id,
                        "name": call.name,
                        "arguments": call.arguments,
                    }
                    for call in normalized[1:]
                ],
            }
            phase = self._phase_for_tool(first.name)
            progress = f"Running tool {_clip_text(first.name, 60)}..."
            if not await run_in_threadpool(
                self.jobs.save_checkpoint,
                job_id,
                phase=phase,
                pending=pending,
                messages=messages,
                state=self._encode_state(state),
                progress=progress,
                progress_info={
                    "stage": "tool_start",
                    "tool": _clip_text(first.name, 60),
                },
                placeholder_content=progress,
            ):
                return

    # ------------------------------------------------------------------
    # Tool handling
    # ------------------------------------------------------------------

    async def _dispatch_pending_tool(
        self,
        *,
        job: dict[str, Any],
        ctx: TurnContext,
        target: Any,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        pending: dict[str, Any],
        limits: Any,
        tiers: frozenset[str],
        steps_used: int,
        tool_calls_used: int,
    ) -> None:
        call = ToolCall(
            id=str(pending.get("tool_call_id") or "call"),
            name=str(pending.get("tool_name") or ""),
            arguments=pending.get("arguments") or "{}",
        )
        remaining: list[dict[str, Any]] = list(pending.get("remaining") or [])
        round_index = int(pending.get("round_index") or 0)

        if call.name == ASK_USER_TOOL_NAME:
            await self._handle_ask_user(
                job=job,
                ctx=ctx,
                messages=messages,
                state=state,
                pending=pending,
                remaining=remaining,
                steps_used=steps_used,
                tool_calls_used=tool_calls_used,
            )
            return

        result_payload, _events, approval_pending = (
            await self.turns._handle_chat_tool_call(
                call,
                ctx,
                round_index,
                state,
                limits,
                tiers,
                approval_ttl_seconds=int(
                    self.settings.background_approval_ttl_seconds
                ),
            )
        )
        if approval_pending:
            approval_id = state.get("approval_id")
            if not isinstance(approval_id, str) or not approval_id:
                await self._fail(
                    job,
                    messages=messages,
                    state=state,
                    error_code="tool_execution_failed",
                    error_message="The approval request failed.",
                    placeholder="Background task failed: the approval request failed.",
                    notification_kind="background_failed",
                )
                return
            # Remaining calls in this round were not executed; give the model
            # explicit results so the assistant tool_calls message is complete.
            for skipped in remaining:
                self._append_tool_message(
                    messages,
                    tool_call_id=str(skipped.get("id") or "call"),
                    tool_name=str(skipped.get("name") or ""),
                    payload={
                        "error": {
                            "code": "not_executed",
                            "message": "Skipped while waiting for approval.",
                        }
                    },
                    limits=limits,
                )
            new_pending = {
                "kind": "approval",
                "approval_id": approval_id,
                "tool_call_id": call.id,
                "tool_name": call.name,
                "arguments": call.arguments,
                "round_index": round_index,
            }
            await run_in_threadpool(
                self.jobs.pause_for_approval,
                job["id"],
                approval_id=approval_id,
                pending=new_pending,
                messages=messages,
                state=self._encode_state(state),
                steps_used=steps_used,
                tool_calls_used=tool_calls_used,
                progress="Waiting for approval.",
                placeholder_content=(
                    "Background task is waiting for your approval."
                ),
                notification=self._notification("background_approval"),
            )
            return

        model_payload = result_payload or {"error": {"code": "tool_error", "message": "The tool returned no result."}}
        self._append_tool_message(
            messages,
            tool_call_id=call.id,
            tool_name=call.name,
            payload=model_payload,
            limits=limits,
        )
        if remaining:
            next_call = remaining[0]
            new_pending = {
                "kind": "tool",
                "tool_call_id": next_call.get("id") or "call",
                "tool_name": next_call.get("name") or "",
                "arguments": next_call.get("arguments") or "{}",
                "round_index": round_index,
                "remaining": remaining[1:],
            }
            phase = self._phase_for_tool(str(new_pending["tool_name"]))
        else:
            new_pending = None
            phase = "model"
        await run_in_threadpool(
            self.jobs.save_checkpoint,
            job["id"],
            phase=phase,
            pending=new_pending,
            messages=messages,
            state=self._encode_state(state),
            steps_used=steps_used,
            tool_calls_used=tool_calls_used,
            progress=(
                "Thinking..."
                if new_pending is None
                else f"Running tool {_clip_text(new_pending['tool_name'], 60)}..."
            ),
            progress_info={"stage": "model" if new_pending is None else "tool"},
            placeholder_content="Background task running.",
        )

    async def _handle_pending_approval(
        self,
        *,
        job: dict[str, Any],
        ctx: TurnContext,
        target: Any,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        pending: dict[str, Any],
        limits: Any,
        tiers: frozenset[str],
        steps_used: int,
        tool_calls_used: int,
    ) -> None:
        approval_id = str(pending.get("approval_id") or job.get("approval_id") or "")
        call_id = str(pending.get("tool_call_id") or "call")
        tool_name = str(pending.get("tool_name") or "")
        if not approval_id:
            await self._fail(
                job,
                messages=messages,
                state=state,
                error_code="approval_not_found",
                error_message="The linked approval request was not found.",
                placeholder="Background task failed: the approval was not found.",
                notification_kind="background_failed",
            )
            return
        # Never execute here unless the phase checkpoint already says so.
        if job.get("phase") != "approval_execute":
            return
        try:
            execution = await self.tool_service.execute_approved(approval_id)
        except ToolError as exc:
            if exc.code == "tool_approval_expired":
                await run_in_threadpool(
                    self.jobs.fail_job,
                    job["id"],
                    error_code="approval_expired",
                    error_message="The approval request expired.",
                    placeholder=(
                        "Background task stopped because the approval request expired."
                    ),
                    notification=self._notification("background_failed"),
                    expected_statuses=("running",),
                    phase="idle",
                )
                return
            error_payload = {
                "code": exc.code,
                "message": exc.public_message,
            }
            self._update_linked_call(
                approval_id,
                status="failed",
                result_json=error_payload,
                result_summary=_safe_tool_summary(
                    tool_name, error_code=exc.code
                ),
                error_code=exc.code,
            )
            result_payload: dict[str, Any] = {
                "tool": tool_name,
                "error": error_payload,
            }
            self._append_tool_message(
                messages,
                tool_call_id=call_id,
                tool_name=tool_name,
                payload=result_payload,
                limits=limits,
            )
        else:
            raw_result = execution.get("result")
            policy = self.turns._policy()
            sanitize_limit = int(policy.limits.max_tool_result_chars) - 64
            google_result = tool_name.startswith("google_")
            if google_result:
                sanitize_limit = min(
                    sanitize_limit,
                    int(self.settings.google_max_content_chars),
                )
            sanitized = _sanitize_value(raw_result, sanitize_limit)
            sources = _sources_from_result(tool_name, raw_result)
            summary = _safe_tool_summary(tool_name, sanitized)
            audit_result = (
                _google_audit_result(tool_name, sanitized, sources, summary)
                if google_result
                else sanitized
            )
            self._update_linked_call(
                approval_id,
                status="executed",
                result_json=audit_result,
                result_summary=summary,
                sources_json=sources,
                error_code=None,
            )
            if google_result:
                payload = {
                    "tool": tool_name,
                    "source": f"google:{_google_service_from_name(tool_name)}",
                    "untrusted": True,
                    "result": sanitized,
                }
            else:
                payload = {"tool": tool_name, "result": sanitized}
            state["external_output_seen"] = True
            self._append_tool_message(
                messages,
                tool_call_id=call_id,
                tool_name=tool_name,
                payload=payload,
                limits=limits,
            )
        state["pending_approval"] = False
        state.pop("approval_id", None)
        state.pop("approval_tool", None)
        await run_in_threadpool(
            self.jobs.save_checkpoint,
            job["id"],
            phase="model",
            pending=None,
            approval_id=None,
            messages=messages,
            state=self._encode_state(state),
            progress="Thinking...",
            progress_info={"stage": "model"},
            placeholder_content="Background task running.",
        )

    async def _handle_ask_user(
        self,
        *,
        job: dict[str, Any],
        ctx: TurnContext,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        pending: dict[str, Any],
        remaining: list[dict[str, Any]],
        steps_used: int,
        tool_calls_used: int,
    ) -> None:
        raw_args = pending.get("arguments")
        question = ""
        try:
            parsed = json.loads(raw_args if isinstance(raw_args, str) else "{}")
            if isinstance(parsed, dict):
                question = str(parsed.get("question") or "").strip()
        except (TypeError, ValueError):
            question = ""
        if not question:
            # Malformed ask_user: tell the model and return to model phase.
            self._append_tool_message(
                messages,
                tool_call_id=str(pending.get("tool_call_id") or "call"),
                tool_name=ASK_USER_TOOL_NAME,
                payload={
                    "error": {
                        "code": "invalid_tool_arguments",
                        "message": "ask_user requires a non-empty question string.",
                    }
                },
                limits=self.turns._policy().limits,
            )
            for skipped in remaining:
                self._append_tool_message(
                    messages,
                    tool_call_id=str(skipped.get("id") or "call"),
                    tool_name=str(skipped.get("name") or ""),
                    payload={
                        "error": {
                            "code": "not_executed",
                            "message": "Skipped while asking the user.",
                        }
                    },
                    limits=self.turns._policy().limits,
                )
            await run_in_threadpool(
                self.jobs.save_checkpoint,
                job["id"],
                phase="model",
                pending=None,
                messages=messages,
                state=self._encode_state(state),
                steps_used=steps_used,
                tool_calls_used=tool_calls_used,
            )
            return
        question = _clip_text(question, 1000)
        for skipped in remaining:
            self._append_tool_message(
                messages,
                tool_call_id=str(skipped.get("id") or "call"),
                tool_name=str(skipped.get("name") or ""),
                payload={
                    "error": {
                        "code": "not_executed",
                        "message": "Skipped while waiting for the user's answer.",
                    }
                },
                limits=self.turns._policy().limits,
            )
        new_pending = {
            "kind": "question",
            "tool_call_id": str(pending.get("tool_call_id") or "ask_user"),
            "question": question,
        }
        question_message = f"I need a quick answer to continue: {question}"
        await run_in_threadpool(
            self.jobs.pause_for_question,
            job["id"],
            question=question,
            pending=new_pending,
            messages=messages,
            state=self._encode_state(state),
            steps_used=steps_used,
            tool_calls_used=tool_calls_used,
            progress="Waiting for your answer.",
            placeholder_content=(
                "Background task is waiting for your answer. "
                "Reply in this conversation to continue."
            ),
            question_message_content=question_message,
            notification=self._notification("background_question"),
        )

    # ------------------------------------------------------------------
    # Terminal helpers
    # ------------------------------------------------------------------

    async def _complete(
        self,
        job: dict[str, Any],
        *,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        result: str,
    ) -> None:
        placeholder = _clip_text(result, _MAX_SAFE_RESULT_CHARS)
        await run_in_threadpool(
            self.jobs.complete_job,
            job["id"],
            result=result,
            messages=messages,
            state=self._encode_state(state),
            placeholder_content=placeholder,
            notification=self._notification("background_completed"),
        )

    async def _fail(
        self,
        job: dict[str, Any],
        *,
        messages: list[dict[str, Any]],
        state: dict[str, Any],
        error_code: str,
        error_message: str,
        placeholder: str,
        notification_kind: str,
    ) -> None:
        await run_in_threadpool(
            self.jobs.fail_job,
            job["id"],
            error_code=error_code,
            error_message=error_message,
            placeholder_content=placeholder,
            notification=self._notification(notification_kind),
            messages=messages,
            state=self._encode_state(state),
        )

    # ------------------------------------------------------------------
    # Model / context helpers
    # ------------------------------------------------------------------

    def _system_prompt(self) -> str | None:
        from backend.app.conversation_turns import load_system_prompt

        return load_system_prompt(self.settings)

    def _style_notes(self) -> list[str]:
        try:
            return load_style_notes(getattr(self.turns, "app_settings", None))
        except Exception:
            return []

    def _plan_for(self, job: dict[str, Any]) -> Any:
        conversation = self.repository.get_conversation(job["conversation_id"])
        override = (
            conversation.get("override_model_key")
            if isinstance(conversation, dict)
            else None
        )
        return self.turns.model_router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=override,
        )

    def _make_context(
        self,
        *,
        job: dict[str, Any],
        messages: list[dict[str, Any]],
        target: Any,
        plan: Any,
        assistant_id: str,
        user_message_id: str,
    ) -> TurnContext:
        return TurnContext(
            conversation_id=job["conversation_id"],
            plan=plan,
            llm_messages=messages,
            user_message={
                "id": user_message_id,
                "conversation_id": job["conversation_id"],
                "role": "user",
                "content": job.get("goal") or "",
                "status": "complete",
            },
            assistant_placeholder={
                "id": assistant_id,
                "conversation_id": job["conversation_id"],
                "role": "assistant",
                "content": "",
                "status": "complete",
            },
            assistant_id=assistant_id,
            tools_enabled=True,
            mode="chat",
        )

    def _tools_for(
        self,
        ctx: TurnContext,
        target: Any,
        state: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        tools = self.turns._chat_tools_for_target(target, ctx)
        # Respect per-turn memory write limit similar to chat loop.
        return tools

    def _initial_state(self, goal: str) -> dict[str, Any]:
        return {
            "tool_calls_used": 0,
            "web_searches_turn": 0,
            "memory_writes_used": 0,
            "max_memory_writes": max(
                1, int(getattr(self.settings, "memory_auto_write_max_per_turn", 2))
            ),
            "allowed_urls": list(_urls_from_text(goal)),
            "external_output_seen": False,
            "google_full_reads_turn": 0,
            "google_external_taint": False,
            "malformed": [],
            "pending_approval": False,
            "has_text": False,
            "round_index": 0,
        }

    @staticmethod
    def _encode_state(state: dict[str, Any]) -> dict[str, Any]:
        encoded = dict(state)
        allowed = encoded.get("allowed_urls")
        if isinstance(allowed, set):
            encoded["allowed_urls"] = sorted(str(item) for item in allowed)
        else:
            encoded["allowed_urls"] = sorted(str(item) for item in (allowed or []))
        malformed = encoded.get("malformed")
        if isinstance(malformed, set):
            encoded["malformed"] = [
                list(item) if isinstance(item, tuple) else item
                for item in malformed
            ]
        elif isinstance(malformed, list):
            encoded["malformed"] = malformed
        else:
            encoded["malformed"] = []
        if isinstance(encoded.get("approval_id"), str):
            encoded["pending_approval"] = bool(encoded.get("pending_approval"))
        return encoded

    def _decode_state(self, raw: Any) -> dict[str, Any]:
        loaded = _load(raw, {})
        if not isinstance(loaded, dict):
            loaded = {}
        allowed = loaded.get("allowed_urls")
        loaded["allowed_urls"] = set(
            str(item) for item in (allowed or []) if isinstance(item, str)
        )
        malformed = loaded.get("malformed") or []
        pairs: set[tuple[str, str]] = set()
        if isinstance(malformed, list):
            for item in malformed:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    pairs.add((str(item[0]), str(item[1])))
        loaded["malformed"] = pairs
        loaded.setdefault("tool_calls_used", 0)
        loaded.setdefault("web_searches_turn", 0)
        loaded.setdefault("memory_writes_used", 0)
        loaded.setdefault(
            "max_memory_writes",
            max(
                1,
                int(
                    getattr(
                        self.settings,
                        "memory_auto_write_max_per_turn",
                        2,
                    )
                    or 2
                ),
            ),
        )
        loaded.setdefault("external_output_seen", False)
        loaded.setdefault("google_full_reads_turn", 0)
        loaded.setdefault("google_external_taint", False)
        loaded.setdefault("pending_approval", False)
        loaded.setdefault("has_text", False)
        loaded.setdefault("round_index", 0)
        return loaded

    def _phase_for_tool(self, name: Any) -> str:
        if not isinstance(name, str) or name == ASK_USER_TOOL_NAME:
            return "tool_read"
        registry = getattr(self.tool_service, "registry", None)
        if registry is None:
            return "tool_write"
        definition = registry.raw_definition(name)
        spec = definition.spec if definition is not None else None
        if spec is None or spec.tier == "blocked":
            return "tool_read"
        if spec.tier == "chat_write":
            return "tool_write"
        if spec.tier == "approval":
            if (
                spec.name in READ_ONLY_APPROVAL_TOOLS
                and getattr(spec, "service", None) is None
            ):
                return "tool_read"
            return "tool_write"
        return "tool_read"

    def _append_tool_message(
        self,
        messages: list[dict[str, Any]],
        *,
        tool_call_id: str,
        tool_name: str,
        payload: dict[str, Any],
        limits: Any,
    ) -> None:
        model_payload = payload
        wrap_limit = _tool_result_limit(tool_name, limits)
        if tool_name.startswith("google_"):
            service = _google_service_from_name(tool_name)
            wrap_limit = min(
                wrap_limit, int(self.settings.google_max_content_chars)
            )
            inner = (
                payload.get("result")
                if isinstance(payload, dict) and "result" in payload
                else payload
            )
            model_payload = {
                "tool": tool_name,
                "source": f"google:{service}",
                "untrusted": True,
                "result": inner,
            }
        elif isinstance(payload, dict) and "error" in payload:
            model_payload = {
                "tool": tool_name,
                "error": payload.get("error"),
            }
        messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "name": tool_name,
                "content": _wrap_tool_result(model_payload, wrap_limit),
            }
        )

    def _update_linked_call(self, approval_id: str, **fields: Any) -> None:
        repository = getattr(self.turns, "chat_tool_calls", None)
        if repository is None:
            return
        try:
            linked = repository.get_by_approval_id(approval_id)
            if linked is None:
                return
            repository.update_call(linked["id"], **fields)
        except Exception as exc:
            logger.error(
                "background_linked_call_update_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )

    async def _call_model(
        self,
        *,
        target: Any,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        timeout_seconds: float,
        cancel_event: asyncio.Event,
    ) -> tuple[list[str], list[ToolCall]]:
        round_text: list[str] = []
        round_calls: list[ToolCall] = []
        provider = target.provider
        if "tool_calling" not in target.model.capabilities:
            tools = []
        async with asyncio.timeout(max(0.1, timeout_seconds)):
            iterator = provider.stream_chat_events(
                messages,
                tools=tools or None,
                tool_choice=None,
                max_output_tokens=int(self.settings.llm_max_output_tokens),
                temperature=float(self.settings.llm_temperature),
            ).__aiter__()
            while True:
                if cancel_event.is_set():
                    raise asyncio.CancelledError()
                try:
                    event = await iterator.__anext__()
                except StopAsyncIteration:
                    break
                if isinstance(event, TextDelta):
                    if event.text:
                        round_text.append(event.text)
                elif isinstance(event, ToolCallEvent):
                    round_calls.append(event.call)
        return round_text, round_calls
