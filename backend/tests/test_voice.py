"""Offline Phase 5 voice pipeline, session and security tests."""

from __future__ import annotations

import asyncio
import base64
import json

import pytest
from fastapi.testclient import TestClient

from backend.app.auth import hash_session_token
from backend.app.main import create_app
from backend.tests.helpers import MockProvider, login, make_settings
from backend.voice.base import (
    BrowserSpeechAudio,
    ServerSpeechAudio,
    VoiceAuthenticationError,
    VoiceRateLimitError,
)
from backend.voice.sessions import (
    VoiceSessionLimitError,
    VoiceSessionManager,
    VoiceSessionNotFoundError,
)


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in text.strip().split("\n\n"):
        event_name = None
        data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event_name is not None and data is not None:
            events.append((event_name, data))
    return events


class FakeSTT:
    name = "fake-stt"
    model = "fake-whisper"

    def __init__(
        self,
        transcript: str = "Synthetic voice question",
        *,
        error: Exception | None = None,
        configured: bool = True,
    ) -> None:
        self.transcript = transcript
        self.error = error
        self.configured = configured
        self.calls: list[dict] = []

    @property
    def is_configured(self) -> bool:
        return self.configured

    async def transcribe(
        self, audio: bytes, *, content_type: str, filename: str
    ) -> str:
        self.calls.append(
            {
                "audio": audio,
                "content_type": content_type,
                "filename": filename,
            }
        )
        if self.error is not None:
            raise self.error
        return self.transcript


class FakeTTS:
    name = "fake-tts"
    model = "fake-speech-model"
    voice = "autumn"

    def __init__(
        self,
        *,
        mode: str = "browser",
        error: Exception | None = None,
    ) -> None:
        self.output_mode = mode
        self.error = error
        self.calls: list[str] = []

    @property
    def is_configured(self) -> bool:
        return True

    async def synthesize(self, text: str):
        self.calls.append(text)
        if self.error is not None:
            raise self.error
        if self.output_mode == "browser":
            return BrowserSpeechAudio(text=text)
        return ServerSpeechAudio(
            audio=f"WAV::{text}".encode("utf-8"), media_type="audio/wav"
        )


def _make_voice_client(
    tmp_path,
    *,
    stt=None,
    tts=None,
    chunks=None,
    settings_overrides=None,
):
    settings = make_settings(tmp_path, **(settings_overrides or {}))
    provider = MockProvider(chunks or ["First sentence. ", "Second sentence."])
    stt = stt or FakeSTT()
    tts = tts or FakeTTS()
    app = create_app(
        settings=settings,
        provider=provider,
        voice_stt_adapter=stt,
        voice_tts_adapter=tts,
    )
    client = TestClient(app)
    client.__enter__()
    assert login(client).status_code == 200
    return app, client, provider, stt, tts, settings


def test_voice_turn_browser_tts_streams_and_persists(tmp_path):
    app, client, provider, stt, tts, settings = _make_voice_client(tmp_path)
    try:
        response = client.post(
            "/voice/turns",
            content=b"synthetic-audio-bytes",
            headers={"Content-Type": "audio/webm;codecs=opus"},
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _parse_sse(response.text)
        names = [name for name, _ in events]
        assert names[0] == "session"
        assert names[1] == "state" and events[1][1]["state"] == "transcribing"
        assert "transcript" in names
        assert "turn" in names
        assert "assistant" in names
        assert "speech" in names
        assert names[-1] == "done"
        assert events[0][1]["tts"]["mode"] == "browser"

        transcript_event = next(data for name, data in events if name == "transcript")
        assert transcript_event["text"] == "Synthetic voice question"
        conversation_id = transcript_event["conversation_id"]

        turn_event = next(data for name, data in events if name == "turn")
        assert turn_event["user_message"]["content"] == "Synthetic voice question"
        assert turn_event["assistant_message"]["status"] == "streaming"

        assistant_text = "".join(
            data["delta"] for name, data in events if name == "assistant"
        )
        assert assistant_text == "First sentence. Second sentence."
        speech = [data for name, data in events if name == "speech"]
        assert [item["text"] for item in speech] == [
            "First sentence.",
            "Second sentence.",
        ]
        assert all(item["kind"] == "browser" for item in speech)
        assert any(
            name == "state" and data["state"] == "speaking"
            for name, data in events
        )

        done = events[-1][1]
        assert done["conversation_id"] == conversation_id
        assert done["assistant_message"]["status"] == "complete"
        assert done["assistant_message"]["content"] == "First sentence. Second sentence."
        for key in ("stt_ms", "llm_ms", "tts_first_chunk_ms", "total_ms"):
            assert isinstance(done["timings"][key], int)
            assert done["timings"][key] >= 0
        assert "speech_error" not in done

        assert len(stt.calls) == 1
        assert stt.calls[0]["audio"] == b"synthetic-audio-bytes"
        assert stt.calls[0]["content_type"] == "audio/webm"
        assert stt.calls[0]["filename"] == "audio.webm"
        assert len(provider.calls) == 1
        assert provider.calls[0]["messages"][-1] == {
            "role": "user",
            "content": "Synthetic voice question",
        }
        voice_systems = [
            message["content"]
            for message in provider.calls[0]["messages"]
            if message["role"] == "system"
        ]
        assert any(
            "butler" in text and 'address the user as "sir"' in text
            for text in voice_systems
        )
        assert any(
            "Do not use markdown" in text and "symbols" in text
            for text in voice_systems
        )
        assert len(tts.calls) == 2

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert [message["content"] for message in messages] == [
            "Synthetic voice question",
            "First sentence. Second sentence.",
        ]
        assert messages[1]["status"] == "complete"
        conversation = client.get(f"/conversations/{conversation_id}").json()[
            "conversation"
        ]
        assert conversation["title"] == "Synthetic voice question"

        assert app.state.voice_sessions.active_count() == 0
        log_text = (settings.log_dir / "athena.log").read_text(encoding="utf-8")
        assert "voice_turn_completed" in log_text
        assert "Synthetic voice question" not in log_text
        assert "synthetic-audio-bytes" not in log_text
        assert "First sentence." not in log_text
    finally:
        client.__exit__(None, None, None)


def test_voice_turn_server_tts_returns_wav_chunks(tmp_path):
    app, client, provider, stt, tts, settings = _make_voice_client(
        tmp_path, tts=FakeTTS(mode="server")
    )
    try:
        response = client.post(
            "/voice/turns",
            content=b"audio",
            headers={"Content-Type": "audio/wav"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert events[0][1]["tts"]["mode"] == "server"
        speech = [data for name, data in events if name == "speech"]
        assert len(speech) == 2
        assert all(item["kind"] == "server" for item in speech)
        assert all(item["media_type"] == "audio/wav" for item in speech)
        decoded = [
            base64.b64decode(item["audio_base64"]).decode("utf-8")
            for item in speech
        ]
        assert decoded == [
            "WAV::First sentence.",
            "WAV::Second sentence.",
        ]
        done = events[-1][1]
        assert events[-1][0] == "done"
        assert done["assistant_message"]["status"] == "complete"
        assert done["timings"]["tts_first_chunk_ms"] is not None
        assert "speech_error" not in done
    finally:
        client.__exit__(None, None, None)


def test_voice_turn_tts_failure_keeps_assistant_text(tmp_path):
    app, client, provider, stt, tts, settings = _make_voice_client(
        tmp_path, tts=FakeTTS(mode="server", error=VoiceAuthenticationError())
    )
    try:
        response = client.post(
            "/voice/turns",
            content=b"audio",
            headers={"Content-Type": "audio/wav"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert [name for name, _ in events].count("speech") == 0
        assert events[-1][0] == "done"
        done = events[-1][1]
        assert done["assistant_message"]["content"] == "First sentence. Second sentence."
        assert done["assistant_message"]["status"] == "complete"
        assert done["speech_error"]["code"] == "voice_provider_auth_failed"
        assert all(
            not (name == "state" and data["state"] == "speaking")
            for name, data in events
        )
        messages = client.get(
            f"/conversations/{done['conversation_id']}/messages"
        ).json()["messages"]
        assert messages[-1]["content"] == "First sentence. Second sentence."
    finally:
        client.__exit__(None, None, None)


def test_voice_turn_stt_failure_and_empty_transcript(tmp_path):
    stt = FakeSTT(error=VoiceRateLimitError())
    app, client, provider, stt, tts, settings = _make_voice_client(
        tmp_path, stt=stt
    )
    try:
        response = client.post(
            "/voice/turns",
            content=b"audio",
            headers={"Content-Type": "audio/ogg"},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == [
            "session",
            "state",
            "error",
        ]
        assert events[-1][1]["code"] == "voice_provider_rate_limited"
        assert client.get("/conversations").json()["conversations"] == []
        assert app.state.voice_sessions.active_count() == 0
    finally:
        client.__exit__(None, None, None)

    app2, client2, provider2, stt2, tts2, settings2 = _make_voice_client(
        tmp_path / "empty", stt=FakeSTT("   ")
    )
    try:
        response = client2.post(
            "/voice/turns",
            content=b"audio",
            headers={"Content-Type": "audio/wav"},
        )
        events = _parse_sse(response.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "empty_transcript"
        assert client2.get("/conversations").json()["conversations"] == []
    finally:
        client2.__exit__(None, None, None)


def test_voice_turn_validation_errors_and_auth(tmp_path):
    settings = make_settings(tmp_path, voice_max_audio_bytes=1024)
    provider = MockProvider()
    stt = FakeSTT()
    tts = FakeTTS()
    app = create_app(
        settings=settings,
        provider=provider,
        voice_stt_adapter=stt,
        voice_tts_adapter=tts,
    )
    with TestClient(app) as client:
        unauthenticated = client.post(
            "/voice/turns", content=b"audio", headers={"Content-Type": "audio/wav"}
        )
        assert unauthenticated.status_code == 401
        assert client.delete("/voice/sessions/missing").status_code == 401
        assert login(client).status_code == 200
        unsupported = client.post(
            "/voice/turns",
            content=b"audio",
            headers={"Content-Type": "application/zip"},
        )
        assert unsupported.status_code == 415
        assert unsupported.json()["error"]["code"] == "unsupported_audio_type"
        empty = client.post(
            "/voice/turns",
            content=b"",
            headers={"Content-Type": "audio/wav"},
        )
        assert empty.status_code == 422
        assert empty.json()["error"]["code"] == "empty_audio"
        too_large = client.post(
            "/voice/turns",
            content=b"x" * 1025,
            headers={"Content-Type": "audio/wav"},
        )
        assert too_large.status_code == 413
        assert too_large.json()["error"]["code"] == "audio_too_large"
        bad_category = client.post(
            "/voice/turns?task_category=not_real",
            content=b"audio",
            headers={"Content-Type": "audio/wav"},
        )
        assert bad_category.status_code == 422
        assert bad_category.json()["error"]["code"] == "invalid_task_category"
        missing_conversation = client.post(
            "/voice/turns?conversation_id=does-not-exist",
            content=b"audio",
            headers={"Content-Type": "audio/wav"},
        )
        assert missing_conversation.status_code == 404
        assert (
            missing_conversation.json()["error"]["code"]
            == "conversation_not_found"
        )
        missing_session = client.delete("/voice/sessions/does-not-exist")
        assert missing_session.status_code == 404
        assert (
            missing_session.json()["error"]["code"]
            == "voice_session_not_found"
        )


def test_voice_disabled_and_missing_provider_responses(tmp_path):
    settings = make_settings(tmp_path, voice_enabled=False)
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        assert login(client).status_code == 200
        response = client.post(
            "/voice/turns",
            content=b"audio",
            headers={"Content-Type": "audio/wav"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "voice_disabled"
        ready = client.get("/ready")
        assert ready.status_code == 200
        voice_check = ready.json()["checks"]["voice"]
        assert voice_check["enabled"] is False
        assert voice_check["ready"] is False
        assert voice_check["stt"]["reason"] == "voice_disabled"

    missing_settings = make_settings(
        tmp_path / "missing", llm_api_key=None, groq_api_key=None
    )
    missing_app = create_app(
        settings=missing_settings, provider=MockProvider(configured=True)
    )
    with TestClient(missing_app) as client:
        ready = client.get("/ready")
        assert ready.status_code == 200
        voice_check = ready.json()["checks"]["voice"]
        assert voice_check["enabled"] is True
        assert voice_check["ready"] is False
        assert voice_check["stt"]["configured"] is False
        assert voice_check["stt"]["reason"] == "missing_provider_credentials"
        assert voice_check["tts"]["configured"] is True
        assert voice_check["tts"]["mode"] == "browser"
        assert login(client).status_code == 200
        response = client.post(
            "/voice/turns",
            content=b"audio",
            headers={"Content-Type": "audio/wav"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "voice_stt_not_configured"


def test_voice_session_cancel_endpoint_binds_owner(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(
        settings=settings,
        provider=MockProvider(),
        voice_stt_adapter=FakeSTT(),
        voice_tts_adapter=FakeTTS(),
    )
    with TestClient(app) as client:
        assert login(client).status_code == 200
        token = client.cookies.get(settings.session_cookie_name)
        assert token
        owner = hash_session_token(token)
        session = app.state.voice_sessions.create(owner=owner)
        other = app.state.voice_sessions.create(owner="different-owner")
        denied = client.delete(f"/voice/sessions/{other.id}")
        assert denied.status_code == 404
        response = client.delete(f"/voice/sessions/{session.id}")
        assert response.status_code == 200
        assert response.json() == {
            "session_id": session.id,
            "cancelled": True,
        }
        assert session.cancel_event.is_set()
        assert session.reason == "cancelled"
        app.state.voice_sessions.finish(session.id)
        app.state.voice_sessions.finish(other.id)


def test_voice_session_manager_limits_owner_and_expiry():
    async def scenario() -> None:
        manager = VoiceSessionManager(
            max_active_sessions=1, max_session_seconds=0.05
        )
        first = manager.create("owner-a")
        with pytest.raises(VoiceSessionLimitError):
            manager.create("owner-b")
        with pytest.raises(VoiceSessionNotFoundError):
            manager.cancel(first.id, "owner-b")
        manager.cancel(first.id, "owner-a")
        assert first.cancel_event.is_set()
        assert first.reason == "cancelled"
        manager.finish(first.id)
        second = manager.create("owner-b")
        await asyncio.sleep(0.08)
        assert second.cancel_event.is_set()
        assert second.reason == "timeout"
        assert manager.active_count() == 0

    asyncio.run(scenario())
