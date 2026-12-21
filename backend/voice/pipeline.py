"""Authenticated voice turn pipeline: STT -> shared LLM turn -> streamed TTS."""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

from starlette.concurrency import run_in_threadpool

from backend.app.conversation_turns import ConversationTurnService, TurnCancelled
from backend.app.errors import APIError
from backend.voice.base import STTAdapter, TTSAdapter
from backend.voice.chunking import SpeechChunker
from backend.voice.groq import voice_error_for_exception
from backend.voice.sessions import VoiceSession, VoiceSessionManager

logger = logging.getLogger("athena")


async def _await_with_cancel(awaitable: Any, cancel_event: asyncio.Event) -> Any:
    task = asyncio.create_task(awaitable)
    cancel_task = asyncio.create_task(cancel_event.wait())
    try:
        done, _pending = await asyncio.wait(
            {task, cancel_task}, return_when=asyncio.FIRST_COMPLETED
        )
        if cancel_task in done and cancel_event.is_set():
            task.cancel()
            with suppress(BaseException):
                await task
            raise TurnCancelled()
        cancel_task.cancel()
        with suppress(BaseException):
            await cancel_task
        return task.result()
    finally:
        for pending in (task, cancel_task):
            if not pending.done():
                pending.cancel()
                with suppress(BaseException):
                    await pending


class VoicePipeline:
    """Run one authenticated voice turn and yield safe SSE events."""

    def __init__(
        self,
        *,
        settings: Any,
        stt: STTAdapter,
        tts: TTSAdapter,
        sessions: VoiceSessionManager,
        conversation_turns: ConversationTurnService,
        conversations_repository: Any,
    ) -> None:
        self.settings = settings
        self.stt = stt
        self.tts = tts
        self.sessions = sessions
        self.conversation_turns = conversation_turns
        self.conversations = conversations_repository

    def _log_fields(
        self,
        *,
        status: str,
        error_code: str | None,
        timings: dict[str, int | None],
    ) -> dict[str, Any]:
        return {
            "status": status,
            "error_code": error_code,
            "stt_provider": self.stt.name,
            "stt_model": self.stt.model,
            "tts_provider": self.tts.name,
            "tts_model": self.tts.model,
            "tts_mode": self.tts.output_mode,
            "stt_ms": timings.get("stt_ms"),
            "llm_ms": timings.get("llm_ms"),
            "tts_first_chunk_ms": timings.get("tts_first_chunk_ms"),
            "total_ms": timings.get("total_ms"),
        }

    async def _tts_worker(
        self,
        tts_queue: asyncio.Queue[str | None],
        out_queue: asyncio.Queue[tuple[str, dict[str, Any]] | None],
        session: VoiceSession,
        timings: dict[str, int | None],
        state: dict[str, Any],
    ) -> None:
        while True:
            chunk = await tts_queue.get()
            if chunk is None:
                return
            if session.cancelled or state["suppress_speech"]:
                continue
            if state["speech_error"] is not None:
                continue
            try:
                output = await _await_with_cancel(
                    self.tts.synthesize(chunk), session.cancel_event
                )
            except TurnCancelled:
                return
            except Exception as exc:
                error = voice_error_for_exception(exc)
                state["speech_error"] = {
                    "code": error.code,
                    "message": error.public_message,
                }
                state["suppress_speech"] = True
                logger.warning(
                    "voice_tts_failed",
                    extra={
                        "fields": {
                            "provider": self.tts.name,
                            "model": self.tts.model,
                            "error_code": error.code,
                        }
                    },
                )
                continue
            if session.cancelled:
                return
            if state["suppress_speech"]:
                continue
            if not state["speaking_sent"]:
                state["speaking_sent"] = True
                if (
                    timings["tts_first_chunk_ms"] is None
                    and state["first_chunk_at"] is not None
                ):
                    timings["tts_first_chunk_ms"] = round(
                        (time.perf_counter() - state["first_chunk_at"]) * 1000
                    )
                await out_queue.put(("state", {"state": "speaking"}))
            index = state["speech_index"]
            state["speech_index"] = index + 1
            if output.kind == "browser":
                payload: dict[str, Any] = {
                    "kind": "browser",
                    "index": index,
                    "text": output.text,
                    "voice": self.tts.voice,
                }
            else:
                payload = {
                    "kind": "server",
                    "index": index,
                    "media_type": output.media_type,
                    "audio_base64": base64.b64encode(output.audio).decode("ascii"),
                }
            await out_queue.put(("speech", payload))

    async def _produce_turn_events(
        self,
        ctx: Any,
        session: VoiceSession,
        started: float,
        timings: dict[str, int | None],
        out_queue: asyncio.Queue[tuple[str, dict[str, Any]] | None],
    ) -> None:
        tts_queue: asyncio.Queue[str | None] = asyncio.Queue()
        state: dict[str, Any] = {
            "first_chunk_at": None,
            "speaking_sent": False,
            "speech_error": None,
            "suppress_speech": False,
            "speech_index": 0,
        }
        tts_task = asyncio.create_task(
            self._tts_worker(tts_queue, out_queue, session, timings, state)
        )
        chunker = SpeechChunker()
        final_done: dict[str, Any] | None = None
        final_error: dict[str, Any] | None = None
        final_cancelled: dict[str, Any] | None = None
        llm_started = time.perf_counter()

        async def enqueue_chunk(chunk: str) -> None:
            if chunk:
                if state["first_chunk_at"] is None:
                    state["first_chunk_at"] = time.perf_counter()
                tts_queue.put_nowait(chunk)

        try:
            try:
                async for event_name, data in self.conversation_turns.stream_turn(
                    ctx, cancel_event=session.cancel_event
                ):
                    if event_name == "delta":
                        await out_queue.put(
                            (
                                "assistant",
                                {
                                    "conversation_id": ctx.conversation_id,
                                    "assistant_message_id": ctx.assistant_id,
                                    "delta": data["text"],
                                },
                            )
                        )
                        for chunk in chunker.feed(data["text"]):
                            await enqueue_chunk(chunk)
                    elif event_name == "done":
                        final_done = data
                    elif event_name == "error":
                        final_error = data
                    elif event_name == "cancelled":
                        final_cancelled = data
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "voice_turn_stream_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
                final_error = {
                    "code": "internal_error",
                    "message": "Internal server error.",
                    "conversation_id": ctx.conversation_id,
                    "assistant_message_id": ctx.assistant_id,
                }
            timings["llm_ms"] = round((time.perf_counter() - llm_started) * 1000)

            if final_done is not None:
                if not session.cancelled:
                    for chunk in chunker.flush():
                        await enqueue_chunk(chunk)
                else:
                    state["suppress_speech"] = True
                tts_queue.put_nowait(None)
                await tts_task
                if session.cancelled:
                    final_cancelled = {
                        "conversation_id": ctx.conversation_id,
                        "assistant_message_id": ctx.assistant_id,
                        "assistant_message": final_done.get("assistant_message"),
                    }
                    final_done = None
                else:
                    timings["total_ms"] = round(
                        (time.perf_counter() - started) * 1000
                    )
                    done_payload = {
                        **final_done,
                        "session_id": session.id,
                        "timings": dict(timings),
                    }
                    if state["speech_error"] is not None:
                        done_payload["speech_error"] = state["speech_error"]
                    await out_queue.put(("done", done_payload))

            if final_error is not None:
                state["suppress_speech"] = True
                tts_queue.put_nowait(None)
                await tts_task
                timings["total_ms"] = round((time.perf_counter() - started) * 1000)
                await out_queue.put(
                    (
                        "error",
                        {
                            **final_error,
                            "session_id": session.id,
                            "timings": dict(timings),
                        },
                    )
                )

            if final_cancelled is not None:
                state["suppress_speech"] = True
                tts_queue.put_nowait(None)
                await tts_task
                timings["total_ms"] = round((time.perf_counter() - started) * 1000)
                await out_queue.put(
                    (
                        "cancelled",
                        {
                            **final_cancelled,
                            "session_id": session.id,
                            "reason": session.reason or "cancelled",
                            "timings": dict(timings),
                        },
                    )
                )
        finally:
            if not tts_task.done():
                tts_task.cancel()
                with suppress(BaseException):
                    await tts_task
            out_queue.put_nowait(None)

    async def stream(
        self,
        *,
        session: VoiceSession,
        audio: bytes,
        content_type: str,
        filename: str,
        conversation_id: str | None,
        task_category: str,
        temporary_model_key: str | None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        settings = self.settings
        started = time.perf_counter()
        timings: dict[str, int | None] = {
            "stt_ms": None,
            "llm_ms": None,
            "tts_first_chunk_ms": None,
            "total_ms": None,
        }
        status = "error"
        error_code: str | None = None
        producer_task: asyncio.Task[None] | None = None
        try:
            yield (
                "session",
                {
                    "session_id": session.id,
                    "conversation_id": conversation_id,
                    "tts": {
                        "provider": self.tts.name,
                        "mode": self.tts.output_mode,
                        "model": self.tts.model,
                        "voice": self.tts.voice,
                    },
                    "max_session_seconds": settings.voice_max_session_seconds,
                    "max_recording_seconds": settings.voice_max_recording_seconds,
                },
            )
            yield ("state", {"state": "transcribing"})
            stt_started = time.perf_counter()
            try:
                transcript = await _await_with_cancel(
                    self.stt.transcribe(
                        audio, content_type=content_type, filename=filename
                    ),
                    session.cancel_event,
                )
            except TurnCancelled:
                status = "cancelled"
                error_code = "cancelled"
                yield (
                    "cancelled",
                    {
                        "session_id": session.id,
                        "conversation_id": conversation_id,
                        "reason": session.reason or "cancelled",
                        "timings": dict(timings),
                    },
                )
                return
            except Exception as exc:
                error = voice_error_for_exception(exc)
                status = "error"
                error_code = error.code
                logger.warning(
                    "voice_stt_failed",
                    extra={
                        "fields": {
                            "provider": self.stt.name,
                            "model": self.stt.model,
                            "error_code": error.code,
                        }
                    },
                )
                yield (
                    "error",
                    {
                        "code": error.code,
                        "message": error.public_message,
                        "conversation_id": conversation_id,
                        "session_id": session.id,
                    },
                )
                return
            finally:
                timings["stt_ms"] = round(
                    (time.perf_counter() - stt_started) * 1000
                )

            transcript = transcript.strip()
            if not transcript:
                status = "error"
                error_code = "empty_transcript"
                yield (
                    "error",
                    {
                        "code": "empty_transcript",
                        "message": "No speech was recognized.",
                        "conversation_id": conversation_id,
                        "session_id": session.id,
                    },
                )
                return

            if conversation_id is None:
                try:
                    conversation = await run_in_threadpool(
                        self.conversations.create_conversation, None
                    )
                    conversation_id = conversation["id"]
                except Exception as exc:
                    logger.error(
                        "voice_conversation_create_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
                    status = "error"
                    error_code = "internal_error"
                    yield (
                        "error",
                        {
                            "code": "internal_error",
                            "message": "Internal server error.",
                            "conversation_id": None,
                            "session_id": session.id,
                        },
                    )
                    return

            yield (
                "transcript",
                {"text": transcript, "conversation_id": conversation_id},
            )
            yield ("state", {"state": "thinking"})
            try:
                ctx = await _await_with_cancel(
                    self.conversation_turns.prepare(
                        conversation_id,
                        transcript,
                        task_category=task_category,
                        temporary_model_key=temporary_model_key,
                        mode="voice",
                    ),
                    session.cancel_event,
                )
            except TurnCancelled:
                status = "cancelled"
                error_code = "cancelled"
                yield (
                    "cancelled",
                    {
                        "session_id": session.id,
                        "conversation_id": conversation_id,
                        "reason": session.reason or "cancelled",
                        "timings": dict(timings),
                    },
                )
                return
            except APIError as exc:
                status = "error"
                error_code = exc.code
                yield (
                    "error",
                    {
                        "code": exc.code,
                        "message": exc.message,
                        "conversation_id": conversation_id,
                        "session_id": session.id,
                    },
                )
                return
            except Exception as exc:
                logger.error(
                    "voice_turn_prepare_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
                status = "error"
                error_code = "internal_error"
                yield (
                    "error",
                    {
                        "code": "internal_error",
                        "message": "Internal server error.",
                        "conversation_id": conversation_id,
                        "session_id": session.id,
                    },
                )
                return

            yield (
                "turn",
                {
                    "conversation_id": conversation_id,
                    "user_message": ctx.user_message,
                    "assistant_message": ctx.assistant_placeholder,
                    "task_category": ctx.plan.task_category,
                },
            )
            out_queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = (
                asyncio.Queue()
            )
            producer_task = asyncio.create_task(
                self._produce_turn_events(
                    ctx, session, started, timings, out_queue
                )
            )
            while True:
                item = await out_queue.get()
                if item is None:
                    break
                event_name, data = item
                if event_name == "done":
                    status = "complete"
                elif event_name == "error":
                    status = "error"
                    error_code = str(data.get("code") or "internal_error")
                elif event_name == "cancelled":
                    status = "cancelled"
                    error_code = str(data.get("reason") or "cancelled")
                yield item
        except (asyncio.CancelledError, GeneratorExit):
            status = "cancelled"
            error_code = "client_disconnected"
            session.cancel("client_disconnected")
            raise
        finally:
            if producer_task is not None and not producer_task.done():
                producer_task.cancel()
                with suppress(BaseException):
                    await producer_task
            if timings["total_ms"] is None:
                timings["total_ms"] = round((time.perf_counter() - started) * 1000)
            self.sessions.finish(session.id)
            logger.info(
                "voice_turn_completed",
                extra={
                    "fields": self._log_fields(
                        status=status,
                        error_code=error_code,
                        timings=timings,
                    )
                },
            )
