"""Authenticated push-to-talk voice turn and cancellation endpoints."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.routing import TASK_CATEGORIES
from backend.voice.sessions import VoiceSessionLimitError, VoiceSessionNotFoundError

router = APIRouter(prefix="/voice", tags=["voice"])

_AUDIO_FORMATS: dict[str, tuple[str, str]] = {
    "audio/webm": ("audio/webm", "audio.webm"),
    "audio/wav": ("audio/wav", "audio.wav"),
    "audio/x-wav": ("audio/wav", "audio.wav"),
    "audio/wave": ("audio/wav", "audio.wav"),
    "audio/ogg": ("audio/ogg", "audio.ogg"),
    "audio/mpeg": ("audio/mpeg", "audio.mp3"),
    "audio/mp3": ("audio/mpeg", "audio.mp3"),
    "audio/mp4": ("audio/mp4", "audio.m4a"),
    "audio/m4a": ("audio/mp4", "audio.m4a"),
    "audio/x-m4a": ("audio/mp4", "audio.m4a"),
    "audio/flac": ("audio/flac", "audio.flac"),
    "audio/x-flac": ("audio/flac", "audio.flac"),
}


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _read_audio(request: Request, max_bytes: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared = int(content_length)
        except ValueError:
            declared = 0
        if declared > max_bytes:
            raise APIError(
                413, "audio_too_large", "Audio recording is too large."
            )
    audio = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        if len(audio) + len(chunk) > max_bytes:
            raise APIError(
                413, "audio_too_large", "Audio recording is too large."
            )
        audio.extend(chunk)
    if not audio:
        raise APIError(422, "empty_audio", "Audio recording is empty.")
    return bytes(audio)


@router.post("/turns")
async def create_voice_turn(
    request: Request,
    conversation_id: str | None = Query(default=None, max_length=120),
    task_category: str = Query(
        default="everyday_conversation", max_length=64
    ),
    temporary_model_key: str | None = Query(default=None, max_length=120),
    auth_session: dict[str, Any] = Depends(get_current_session),
) -> StreamingResponse:
    settings = request.app.state.settings
    if not settings.voice_enabled:
        raise APIError(503, "voice_disabled", "Voice interaction is disabled.")

    stt = request.app.state.voice_stt
    tts = request.app.state.voice_tts
    if stt is None or not stt.is_configured:
        raise APIError(
            503,
            "voice_stt_not_configured",
            "Speech-to-text is not configured.",
        )
    if tts is None or not tts.is_configured:
        raise APIError(
            503,
            "voice_tts_not_configured",
            "Text-to-speech is not configured.",
        )
    if task_category not in TASK_CATEGORIES:
        raise APIError(
            422, "invalid_task_category", "Unknown task category."
        )

    raw_content_type = request.headers.get("content-type", "")
    media_type = raw_content_type.split(";", 1)[0].strip().lower()
    audio_format = _AUDIO_FORMATS.get(media_type)
    if audio_format is None:
        raise APIError(
            415,
            "unsupported_audio_type",
            "Unsupported audio format.",
        )
    normalized_type, filename = audio_format
    audio = await _read_audio(request, settings.voice_max_audio_bytes)

    if conversation_id is not None:
        conversation = await run_in_threadpool(
            request.app.state.conversations.get_conversation, conversation_id
        )
        if conversation is None:
            raise APIError(
                404, "conversation_not_found", "Conversation not found."
            )

    owner = str(auth_session["token_hash"])
    try:
        voice_session = request.app.state.voice_sessions.create(owner=owner)
    except VoiceSessionLimitError as exc:
        raise APIError(
            429,
            "voice_session_limit",
            "Too many active voice sessions. Try again shortly.",
        ) from exc

    pipeline = request.app.state.voice_pipeline

    async def event_stream() -> AsyncIterator[str]:
        async for event_name, data in pipeline.stream(
            session=voice_session,
            audio=audio,
            content_type=normalized_type,
            filename=filename,
            conversation_id=conversation_id,
            task_category=task_category,
            temporary_model_key=temporary_model_key,
        ):
            yield _sse(event_name, data)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.delete("/sessions/{session_id}")
def cancel_voice_session(
    session_id: str,
    request: Request,
    auth_session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    owner = str(auth_session["token_hash"])
    try:
        request.app.state.voice_sessions.cancel(session_id, owner)
    except VoiceSessionNotFoundError as exc:
        raise APIError(
            404, "voice_session_not_found", "Voice session not found."
        ) from exc
    return {"session_id": session_id, "cancelled": True}
