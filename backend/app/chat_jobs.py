"""Server-owned durable chat generation jobs and event subscriptions."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

from starlette.concurrency import run_in_threadpool

from backend.app.chat_jobs_repository import ChatJobNotFoundError, ChatJobRepository

logger = logging.getLogger("athena")

TERMINAL_JOB_STATUSES = frozenset({"complete", "failed", "cancelled"})
TERMINAL_EVENTS = frozenset({"done", "error", "cancelled"})


class ChatJobManager:
    """Own background generation tasks independently of HTTP connections."""

    def __init__(
        self,
        *,
        settings: Any,
        service: Any,
        repository: Any,
        jobs_repository: ChatJobRepository,
    ) -> None:
        self.settings = settings
        self.service = service
        self.repository = repository
        self.jobs = jobs_repository
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}

    @property
    def active_count(self) -> int:
        return sum(1 for task in self._tasks.values() if not task.done())

    def has_capacity(self) -> bool:
        return self.active_count < int(
            self.settings.chat_max_concurrent_generations
        )

    def recover_stale_jobs(self) -> int:
        """Finalize jobs left running by a previous process with a safe event."""
        stale = self.jobs.list_running_jobs()
        for job in stale:
            data = {
                "code": "generation_interrupted",
                "message": "The response was interrupted because the server restarted.",
                "conversation_id": job["conversation_id"],
                "assistant_message_id": job["assistant_message_id"],
            }
            try:
                seq = self.jobs.append_event(job["id"], "error", data)
                data["seq"] = seq
            except Exception:
                pass
            self.jobs.set_job_status(
                job["id"], "failed", error_code="generation_interrupted"
            )
        return len(stale)

    def start_job(
        self,
        ctx: Any,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Create and start a background job. Returns (job, started)."""
        job = self.jobs.create_job(
            conversation_id=ctx.conversation_id,
            user_message_id=ctx.user_message["id"],
            assistant_message_id=ctx.assistant_id,
        )
        if idempotency_key:
            created = self.jobs.create_idempotency(
                conversation_id=ctx.conversation_id,
                idempotency_key=idempotency_key,
                user_message_id=ctx.user_message["id"],
                assistant_message_id=ctx.assistant_id,
                job_id=job["id"],
            )
            if not created:
                self.jobs.set_job_status(
                    job["id"], "cancelled", error_code="duplicate_request"
                )
                self.jobs.delete_messages(
                    [ctx.user_message["id"], ctx.assistant_id]
                )
                existing = self.jobs.get_idempotency(
                    ctx.conversation_id, idempotency_key
                )
                existing_job = (
                    self.jobs.get_job(existing["job_id"])
                    if existing and existing.get("job_id")
                    else None
                )
                if existing_job is not None:
                    return existing_job, False
                raise ChatJobNotFoundError("idempotency_conflict")
        try:
            self.jobs.delete_draft(ctx.conversation_id)
        except Exception:
            pass
        task = asyncio.create_task(
            self._run_job(ctx, job["id"]),
            name=f"athena-chat-job-{job['id']}",
        )
        self._tasks[job["id"]] = task
        task.add_done_callback(
            lambda _task, job_id=job["id"]: self._forget(job_id)
        )
        return job, True

    def _forget(self, job_id: str) -> None:
        self._tasks.pop(job_id, None)
        self._cancel_events.pop(job_id, None)

    async def _run_job(self, ctx: Any, job_id: str) -> None:
        timeout = float(self.settings.chat_generation_timeout_seconds)
        chunks: list[str] = []
        terminal_event: str | None = None
        terminal_code: str | None = None
        timed_out = False

        async def consume() -> None:
            nonlocal terminal_event, terminal_code
            async for event_name, data in self.service.stream_turn(ctx):
                if timed_out and event_name == "cancelled":
                    continue
                self.jobs.append_event(job_id, event_name, data)
                if event_name == "delta":
                    text = str(data.get("text", ""))
                    chunks.append(text)
                    self.jobs.update_message_progress(
                        ctx.assistant_id, "".join(chunks)
                    )
                elif event_name in TERMINAL_EVENTS:
                    terminal_event = event_name
                    if event_name == "error":
                        terminal_code = str(data.get("code") or "generation_failed")

        try:
            await asyncio.wait_for(consume(), timeout=timeout)
        except asyncio.TimeoutError:
            timed_out = True
            await self._finalize_failure(
                ctx,
                job_id,
                "generation_timeout",
                "The response took too long and was stopped.",
                chunks,
                only_if_no_terminal=terminal_event is None,
            )
            terminal_event = "error"
            terminal_code = "generation_timeout"
        except asyncio.CancelledError:
            try:
                self._finalize_cancelled(ctx, chunks)
                if terminal_event is None:
                    data = {
                        "conversation_id": ctx.conversation_id,
                        "assistant_message_id": ctx.assistant_id,
                        "assistant_message": self._enriched(ctx),
                    }
                    self.jobs.append_event(job_id, "cancelled", data)
                self.jobs.set_job_status(job_id, "cancelled")
            except Exception:
                pass
            raise
        except Exception as exc:
            logger.error(
                "chat_job_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            await self._finalize_failure(
                ctx,
                job_id,
                "generation_failed",
                "The response could not be completed.",
                chunks,
                only_if_no_terminal=terminal_event is None,
            )
            terminal_event = "error"
            terminal_code = "generation_failed"
        else:
            if terminal_event is None:
                await self._finalize_failure(
                    ctx,
                    job_id,
                    "generation_failed",
                    "The response could not be completed.",
                    chunks,
                    only_if_no_terminal=True,
                )
                terminal_event = "error"
                terminal_code = "generation_failed"
        finally:
            try:
                if terminal_event == "done":
                    self.jobs.set_job_status(job_id, "complete")
                elif terminal_event == "cancelled":
                    self.jobs.set_job_status(job_id, "cancelled")
                elif terminal_event == "error":
                    self.jobs.set_job_status(
                        job_id, "failed", error_code=terminal_code
                    )
            except Exception as exc:
                logger.error(
                    "chat_job_status_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )

    def _enriched(self, ctx: Any) -> dict[str, Any]:
        message = self.repository.get_message(ctx.assistant_id)
        if message is None:
            return {
                "id": ctx.assistant_id,
                "conversation_id": ctx.conversation_id,
                "role": "assistant",
                "content": "",
                "status": "error",
            }
        try:
            return self.service.enrich_message(message)
        except Exception:
            return message

    @staticmethod
    def _attribution(message: dict[str, Any]) -> dict[str, Any]:
        return {
            "model_key": message.get("model_key"),
            "provider_id": message.get("provider_id"),
            "model_id": message.get("model_id"),
            "route_mode": message.get("route_mode"),
            "task_category": message.get("task_category"),
            "route_reason": message.get("route_reason"),
            "fallback_used": bool(message.get("fallback_used")),
        }

    def _finalize_cancelled(self, ctx: Any, chunks: list[str]) -> None:
        message = self.repository.get_message(ctx.assistant_id)
        content = "".join(chunks)
        if message is not None and message.get("status") == "cancelled":
            return
        attr = self._attribution(message or {})
        self.repository.update_message(
            ctx.assistant_id,
            content=content or (message or {}).get("content", ""),
            status="cancelled",
            **attr,
        )

    async def _finalize_failure(
        self,
        ctx: Any,
        job_id: str,
        code: str,
        message_text: str,
        chunks: list[str],
        *,
        only_if_no_terminal: bool,
    ) -> None:
        try:
            current = self.repository.get_message(ctx.assistant_id)
            if current is None or current.get("status") not in {
                "streaming",
                "cancelled",
                "error",
                "complete",
            }:
                current = None
            content = "".join(chunks)
            if current is not None and current.get("content"):
                # Prefer whatever stream_turn already persisted (e.g. partial text).
                if not content:
                    content = current.get("content", "")
            attr = self._attribution(current or {})
            assistant = await run_in_threadpool(
                self.repository.update_message,
                ctx.assistant_id,
                content=content,
                status="error",
                **attr,
            )
            assistant = self.service.enrich_message(assistant)
            if only_if_no_terminal:
                self.jobs.append_event(
                    job_id,
                    "error",
                    {
                        "code": code,
                        "message": message_text,
                        "conversation_id": ctx.conversation_id,
                        "assistant_message_id": ctx.assistant_id,
                        "assistant_message": assistant,
                    },
                )
        except Exception as exc:
            logger.error(
                "chat_job_finalize_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )

    async def cancel_job(self, job_id: str) -> dict[str, Any] | None:
        job = self.jobs.get_job(job_id)
        if job is None:
            return None
        if job["status"] != "running":
            return job
        task = self._tasks.get(job_id)
        if task is not None and not task.done():
            task.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=5.0)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                pass
        else:
            ctx_message = self.jobs.get_job(job_id)
            if ctx_message is not None:
                self.jobs.update_message_progress(
                    job["assistant_message_id"], ""
                )
                job = self.jobs.set_job_status(job_id, "cancelled")
            else:
                job = self.jobs.get_job(job_id)
        return self.jobs.get_job(job_id)

    async def stream_events(
        self,
        job_id: str,
        *,
        after_seq: int = 0,
    ) -> AsyncIterator[tuple[int, str, dict[str, Any]]]:
        """Yield persisted events in order until the job reaches a terminal state."""
        cursor = max(0, int(after_seq))
        while True:
            events = self.jobs.list_events(job_id, after_seq=cursor)
            for item in events:
                cursor = max(cursor, int(item["seq"]))
                data = item["data"]
                if isinstance(data, dict):
                    data = {**data, "seq": item["seq"]}
                yield int(item["seq"]), str(item["event"]), data
            job = self.jobs.get_job(job_id)
            if job is None:
                raise ChatJobNotFoundError(job_id)
            if job["status"] in TERMINAL_JOB_STATUSES:
                # Drain any events appended between the read and status check.
                remaining = self.jobs.list_events(job_id, after_seq=cursor)
                if not remaining:
                    break
                continue
            await asyncio.sleep(0.02)

    async def shutdown(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
