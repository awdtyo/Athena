"""Server-owned durable chat generation jobs and event subscriptions."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import AsyncIterator
from typing import Any

from starlette.concurrency import run_in_threadpool

from backend.app.chat_jobs_repository import ChatJobNotFoundError, ChatJobRepository

logger = logging.getLogger("athena")

TERMINAL_JOB_STATUSES = frozenset({"complete", "failed", "cancelled"})
TERMINAL_EVENTS = frozenset({"done", "error", "cancelled"})

# Persist coalesced delta batches at least this often.
EVENT_FLUSH_INTERVAL_SECONDS = 0.075
# Flush immediately once this many unpersisted delta events accumulate.
EVENT_FLUSH_BATCH_SIZE = 64
# Update messages.content at most this often during streaming.
PROGRESS_FLUSH_INTERVAL_SECONDS = 0.2
# Keep a bounded tail of live events per active job for fast subscribers.
LIVE_EVENT_BUFFER_LIMIT = 512


class _JobChannel:
    """In-memory live fan-out state for a single job."""

    def __init__(self, next_seq: int = 1) -> None:
        self.condition = asyncio.Condition()
        self.version = 0
        self.recent: deque[tuple[int, str, dict[str, Any]]] = deque(
            maxlen=LIVE_EVENT_BUFFER_LIMIT
        )
        self.next_seq = next_seq
        self.pending: list[tuple[int, str, dict[str, Any]]] = []
        self.finished = False
        self.stop_event = asyncio.Event()
        self.flusher_task: asyncio.Task[None] | None = None
        self.persist_lock = asyncio.Lock()
        self.progress_message_id: str | None = None
        self.progress_content: str | None = None
        self.progress_dirty = False
        self.last_progress_flush = 0.0

    def buffered_start_seq(self) -> int | None:
        if not self.recent:
            return None
        return self.recent[0][0]

    def events_after(self, cursor: int) -> list[tuple[int, str, dict[str, Any]]]:
        if cursor < 0:
            cursor = 0
        if not self.recent:
            return []
        if cursor >= self.recent[-1][0]:
            return []
        # deque is ordered by seq; a small linear scan is fine at this size.
        return [item for item in self.recent if item[0] > cursor]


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
        self._channels: dict[str, _JobChannel] = {}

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
        channel = _JobChannel(next_seq=int(job.get("last_seq") or 0) + 1)
        self._channels[job["id"]] = channel
        task = asyncio.create_task(
            self._run_job(ctx, job["id"]),
            name=f"athena-chat-job-{job['id']}",
        )
        self._tasks[job["id"]] = task
        channel.flusher_task = asyncio.create_task(
            self._flush_loop(job["id"], channel),
            name=f"athena-chat-job-flush-{job['id']}",
        )
        task.add_done_callback(
            lambda _task, job_id=job["id"]: self._forget(job_id)
        )
        return job, True

    def _get_channel(
        self, job_id: str, *, initial_seq: int | None = None
    ) -> _JobChannel | None:
        channel = self._channels.get(job_id)
        if channel is not None or initial_seq is None:
            return channel
        job = self.jobs.get_job(job_id)
        if job is None:
            return None
        channel = _JobChannel(next_seq=int(job.get("last_seq") or 0) + 1)
        self._channels[job_id] = channel
        return channel

    def _forget(self, job_id: str) -> None:
        self._tasks.pop(job_id, None)
        self._cancel_events.pop(job_id, None)
        channel = self._channels.pop(job_id, None)
        if channel is not None and channel.flusher_task is not None:
            if not channel.flusher_task.done():
                channel.flusher_task.cancel()

    async def _notify_channel(
        self, channel: _JobChannel, *, finished: bool = False
    ) -> None:
        async with channel.condition:
            if finished:
                channel.finished = True
            channel.version += 1
            channel.condition.notify_all()

    async def _emit_event(
        self,
        job_id: str,
        channel: _JobChannel,
        event_name: str,
        data: dict[str, Any],
    ) -> int:
        seq = channel.next_seq
        channel.next_seq = seq + 1
        entry = (seq, event_name, data)
        channel.recent.append(entry)
        channel.pending.append(entry)
        await self._notify_channel(channel)
        if event_name == "delta":
            if len(channel.pending) >= EVENT_FLUSH_BATCH_SIZE:
                await self._flush_channel(job_id, channel, force=True)
        else:
            # Non-delta events are persisted promptly, and their batch also
            # drains any preceding deltas in sequence order.
            await self._flush_channel(
                job_id,
                channel,
                force=True,
                force_progress=event_name in TERMINAL_EVENTS,
            )
        return seq

    async def _flush_channel(
        self,
        job_id: str,
        channel: _JobChannel,
        *,
        force: bool = False,
        force_progress: bool = False,
    ) -> None:
        async with channel.persist_lock:
            now = time.monotonic()
            flush_progress = channel.progress_dirty and (
                force_progress
                or now - channel.last_progress_flush
                >= PROGRESS_FLUSH_INTERVAL_SECONDS
            )
            progress_pair: tuple[str, str] | None = None
            if flush_progress and channel.progress_message_id:
                progress_pair = (
                    channel.progress_message_id,
                    channel.progress_content or "",
                )
            batch = list(channel.pending)
            if not batch and progress_pair is None:
                return
            try:
                await run_in_threadpool(
                    self.jobs.append_event_batch,
                    job_id,
                    batch,
                    progress=progress_pair,
                )
            except Exception as exc:
                logger.error(
                    "chat_job_event_flush_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
                raise
            # Remove only what we just wrote, allowing new events to queue.
            del channel.pending[: len(batch)]
            if progress_pair is not None:
                channel.progress_dirty = False
                channel.last_progress_flush = now
        # Wake subscribers that may be catching up from evicted live events.
        await self._notify_channel(channel)

    async def _flush_loop(self, job_id: str, channel: _JobChannel) -> None:
        try:
            while not channel.stop_event.is_set():
                try:
                    # Short timeout so late-configured progress still flushes
                    # promptly when no new events arrive.
                    await asyncio.wait_for(
                        channel.stop_event.wait(),
                        timeout=min(0.05, EVENT_FLUSH_INTERVAL_SECONDS),
                    )
                except asyncio.TimeoutError:
                    pass
                if channel.stop_event.is_set():
                    break
                try:
                    if channel.pending or channel.progress_dirty:
                        await self._flush_channel(job_id, channel)
                except Exception:
                    # Keep retrying on later ticks; live subscribers already
                    # received the events from the in-memory buffer.
                    continue
        except asyncio.CancelledError:
            raise

    async def _stop_and_flush(
        self,
        job_id: str,
        channel: _JobChannel | None,
        *,
        progress: tuple[str, str] | None = None,
    ) -> None:
        if channel is None:
            return
        if progress is not None:
            channel.progress_message_id, channel.progress_content = progress
            channel.progress_dirty = True
        channel.stop_event.set()
        if channel.flusher_task is not None and not channel.flusher_task.done():
            try:
                await channel.flusher_task
            except (asyncio.CancelledError, Exception):
                pass
        try:
            await self._flush_channel(
                job_id, channel, force=True, force_progress=True
            )
        except Exception:
            logger.error(
                "chat_job_final_flush_failed",
                extra={"fields": {"job_id": job_id}},
            )

    async def _run_job(self, ctx: Any, job_id: str) -> None:
        timeout = float(self.settings.chat_generation_timeout_seconds)
        chunks: list[str] = []
        terminal_event: str | None = None
        terminal_code: str | None = None
        timed_out = False
        channel = self._get_channel(job_id, initial_seq=1)
        if channel is None:
            return
        channel.progress_message_id = ctx.assistant_id

        async def consume() -> None:
            nonlocal terminal_event, terminal_code
            async for event_name, data in self.service.stream_turn(ctx):
                if timed_out and event_name == "cancelled":
                    continue
                await self._emit_event(job_id, channel, event_name, data)
                if event_name == "delta":
                    text = str(data.get("text", ""))
                    chunks.append(text)
                    channel.progress_content = "".join(chunks)
                    channel.progress_dirty = True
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
                channel,
                only_if_no_terminal=terminal_event is None,
            )
            terminal_event = "error"
            terminal_code = "generation_timeout"
        except asyncio.CancelledError:
            try:
                await run_in_threadpool(self._finalize_cancelled, ctx, chunks)
                if terminal_event is None:
                    data = {
                        "conversation_id": ctx.conversation_id,
                        "assistant_message_id": ctx.assistant_id,
                        "assistant_message": await run_in_threadpool(
                            self._enriched, ctx
                        ),
                    }
                    await self._emit_event(job_id, channel, "cancelled", data)
                await self._stop_and_flush(
                    job_id,
                    channel,
                    progress=(ctx.assistant_id, "".join(chunks)),
                )
                await run_in_threadpool(
                    self.jobs.set_job_status, job_id, "cancelled"
                )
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
                channel,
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
                    channel,
                    only_if_no_terminal=True,
                )
                terminal_event = "error"
                terminal_code = "generation_failed"
        finally:
            try:
                await self._stop_and_flush(
                    job_id,
                    channel,
                    progress=(ctx.assistant_id, "".join(chunks)),
                )
                try:
                    if terminal_event == "done":
                        await run_in_threadpool(
                            self.jobs.set_job_status, job_id, "complete"
                        )
                    elif terminal_event == "cancelled":
                        await run_in_threadpool(
                            self.jobs.set_job_status, job_id, "cancelled"
                        )
                    elif terminal_event == "error":
                        await run_in_threadpool(
                            self.jobs.set_job_status,
                            job_id,
                            "failed",
                            error_code=terminal_code,
                        )
                except Exception as exc:
                    logger.error(
                        "chat_job_status_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
            finally:
                await self._notify_channel(channel, finished=True)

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
        indexer = getattr(self.service, "conversation_indexer", None)
        if indexer is not None:
            indexer.index_conversation_safe(ctx.conversation_id)

    async def _finalize_failure(
        self,
        ctx: Any,
        job_id: str,
        code: str,
        message_text: str,
        chunks: list[str],
        channel: _JobChannel,
        *,
        only_if_no_terminal: bool,
    ) -> None:
        try:
            current = await run_in_threadpool(
                self.repository.get_message, ctx.assistant_id
            )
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
            indexer = getattr(self.service, "conversation_indexer", None)
            if indexer is not None:
                await run_in_threadpool(
                    indexer.index_conversation_safe, ctx.conversation_id
                )
            assistant = self.service.enrich_message(assistant)
            if only_if_no_terminal:
                await self._emit_event(
                    job_id,
                    channel,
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
        job = await run_in_threadpool(self.jobs.get_job, job_id)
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
            ctx_message = await run_in_threadpool(self.jobs.get_job, job_id)
            if ctx_message is not None:
                await run_in_threadpool(
                    self.jobs.update_message_progress,
                    job["assistant_message_id"],
                    "",
                )
                await run_in_threadpool(
                    self.jobs.set_job_status, job_id, "cancelled"
                )
                job = await run_in_threadpool(self.jobs.get_job, job_id)
            else:
                job = await run_in_threadpool(self.jobs.get_job, job_id)
        return await run_in_threadpool(self.jobs.get_job, job_id)

    @staticmethod
    def _materialize(
        seq: int, event_name: str, data: Any
    ) -> tuple[int, str, dict[str, Any]]:
        if isinstance(data, dict):
            data = {**data, "seq": seq}
        return int(seq), str(event_name), data

    async def _stream_from_repository(
        self, job_id: str, cursor: int
    ) -> AsyncIterator[tuple[int, str, dict[str, Any]]]:
        """Replay persisted events for a job without a live channel."""
        while True:
            events = await run_in_threadpool(
                self.jobs.list_events, job_id, after_seq=cursor
            )
            for item in events:
                seq = int(item["seq"])
                if seq <= cursor:
                    continue
                cursor = seq
                yield self._materialize(seq, item["event"], item["data"])
            job = await run_in_threadpool(self.jobs.get_job, job_id)
            if job is None:
                raise ChatJobNotFoundError(job_id)
            if job["status"] in TERMINAL_JOB_STATUSES:
                # Drain any events appended between the read and status check.
                remaining = await run_in_threadpool(
                    self.jobs.list_events, job_id, after_seq=cursor
                )
                if not remaining:
                    break
                continue
            # No in-process live channel (e.g. job was created externally).
            # Wait briefly rather than hammering SQLite.
            await asyncio.sleep(0.2)

    async def stream_events(
        self,
        job_id: str,
        *,
        after_seq: int = 0,
    ) -> AsyncIterator[tuple[int, str, dict[str, Any]]]:
        """Yield live in-memory events, replaying persisted ones when needed."""
        cursor = max(0, int(after_seq))
        channel = self._channels.get(job_id)
        if channel is None:
            async for item in self._stream_from_repository(job_id, cursor):
                yield item
            return

        while True:
            if channel.finished:
                # Terminal state is persisted before the channel is marked
                # finished, so a final DB drain guarantees no tail loss.
                persisted = await run_in_threadpool(
                    self.jobs.list_events, job_id, after_seq=cursor
                )
                for item in persisted:
                    seq = int(item["seq"])
                    if seq <= cursor:
                        continue
                    cursor = seq
                    yield self._materialize(seq, item["event"], item["data"])
                job = await run_in_threadpool(self.jobs.get_job, job_id)
                if job is None:
                    raise ChatJobNotFoundError(job_id)
                if job["status"] in TERMINAL_JOB_STATUSES:
                    remaining = await run_in_threadpool(
                        self.jobs.list_events, job_id, after_seq=cursor
                    )
                    if not remaining:
                        break
                    continue
                # Status not terminal yet (unexpected); fall back to repo tail.
                async for item in self._stream_from_repository(job_id, cursor):
                    yield item
                return

            # If the subscriber is behind the bounded live buffer, replay the
            # evicted prefix from durable storage first.
            buffered_start = channel.buffered_start_seq()
            if buffered_start is not None and cursor < buffered_start - 1:
                version_before_read = channel.version
                persisted = await run_in_threadpool(
                    self.jobs.list_events, job_id, after_seq=cursor
                )
                for item in persisted:
                    seq = int(item["seq"])
                    if seq >= buffered_start:
                        break
                    if seq <= cursor:
                        continue
                    cursor = seq
                    yield self._materialize(seq, item["event"], item["data"])
                if cursor < buffered_start - 1 and not channel.finished:
                    async with channel.condition:
                        current_start = channel.buffered_start_seq()
                        if (
                            channel.version == version_before_read
                            and not channel.finished
                            and current_start is not None
                            and cursor < current_start - 1
                        ):
                            await channel.condition.wait()
                # Re-evaluate the buffer boundary; it may have advanced while
                # we were reading persisted events.
                continue

            batch = channel.events_after(cursor)
            if batch:
                for seq, event_name, data in batch:
                    if seq <= cursor:
                        continue
                    cursor = seq
                    yield self._materialize(seq, event_name, data)
                continue

            async with channel.condition:
                if not channel.events_after(cursor) and not channel.finished:
                    await channel.condition.wait()

    async def shutdown(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        flushers = [
            channel.flusher_task
            for channel in self._channels.values()
            if channel.flusher_task is not None
            and not channel.flusher_task.done()
        ]
        for flusher in flushers:
            flusher.cancel()
        if flushers:
            await asyncio.gather(*flushers, return_exceptions=True)
