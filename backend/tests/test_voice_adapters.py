"""Offline adapter and chunking tests using synthetic audio/text."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from backend.voice.base import (
    BrowserSpeechAudio,
    ServerSpeechAudio,
    VoiceAuthenticationError,
    VoiceRateLimitError,
    VoiceRequestError,
    VoiceResponseError,
    VoiceTemporaryError,
    VoiceTimeoutError,
)
from backend.voice.browser import BrowserTTSAdapter
from backend.voice.chunking import SpeechChunker, split_speech_chunks
from backend.voice.groq import GroqSTTAdapter, GroqTTSAdapter


def test_speech_chunking_never_exceeds_limit_and_preserves_words():
    text = (
        "This is a synthetic first sentence with several words. "
        "And here is a second sentence that should stay intact while chunked. "
        + "word " * 80
    ).strip()
    chunks = split_speech_chunks(text)
    assert chunks
    assert all(0 < len(chunk) <= 200 for chunk in chunks)
    assert " ".join(chunks).replace("  ", " ") == text.replace("  ", " ")


def test_incremental_speech_chunker_emits_sentence_and_flushes():
    chunker = SpeechChunker()
    assert chunker.feed("Hello ") == []
    assert chunker.feed("world. Next ") == ["Hello world."]
    assert chunker.feed("sentence") == []
    assert chunker.flush() == ["Next sentence"]
    assert chunker.flush() == []


def test_browser_tts_adapter_returns_browser_instruction():
    adapter = BrowserTTSAdapter(voice="synthetic-voice")
    result = asyncio.run(adapter.synthesize("  Synthetic speech.  "))
    assert result == BrowserSpeechAudio(text="Synthetic speech.")
    with pytest.raises(VoiceRequestError):
        asyncio.run(adapter.synthesize("   "))


def test_groq_stt_adapter_request_and_response():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"text": " synthetic transcript "})

    adapter = GroqSTTAdapter(
        api_key="gsk_synthetic_voice_key_123456",
        model="whisper-large-v3-turbo",
        base_url="https://voice.example/v1",
        transport=httpx.MockTransport(handler),
    )
    transcript = asyncio.run(
        adapter.transcribe(
            b"synthetic-audio-bytes",
            content_type="audio/webm",
            filename="audio.webm",
        )
    )
    assert transcript == "synthetic transcript"
    assert len(captured) == 1
    request = captured[0]
    assert str(request.url) == "https://voice.example/v1/audio/transcriptions"
    assert request.headers["authorization"] == "Bearer gsk_synthetic_voice_key_123456"
    assert "multipart/form-data" in request.headers["content-type"]
    assert b"whisper-large-v3-turbo" in request.content
    assert b"synthetic-audio-bytes" in request.content


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (401, VoiceAuthenticationError),
        (403, VoiceAuthenticationError),
        (429, VoiceRateLimitError),
        (500, VoiceTemporaryError),
        (400, VoiceRequestError),
    ],
)
def test_groq_stt_adapter_maps_status_codes(status, error_type):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "hidden upstream detail"})

    adapter = GroqSTTAdapter(
        api_key="gsk_synthetic_voice_key_123456",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(error_type) as exc_info:
        asyncio.run(
            adapter.transcribe(
                b"audio", content_type="audio/wav", filename="audio.wav"
            )
        )
    assert "hidden upstream detail" not in str(exc_info.value)
    assert "gsk_synthetic_voice_key_123456" not in str(exc_info.value)


def test_groq_stt_adapter_timeout_malformed_and_unconfigured():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("synthetic timeout", request=request)

    def malformed_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    timeout_adapter = GroqSTTAdapter(
        api_key="gsk_synthetic_voice_key_123456",
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(VoiceTimeoutError):
        asyncio.run(
            timeout_adapter.transcribe(
                b"audio", content_type="audio/wav", filename="audio.wav"
            )
        )
    malformed_adapter = GroqSTTAdapter(
        api_key="gsk_synthetic_voice_key_123456",
        transport=httpx.MockTransport(malformed_handler),
    )
    with pytest.raises(VoiceResponseError):
        asyncio.run(
            malformed_adapter.transcribe(
                b"audio", content_type="audio/wav", filename="audio.wav"
            )
        )
    unconfigured = GroqSTTAdapter(api_key=None)
    assert unconfigured.is_configured is False


def test_groq_tts_adapter_request_and_audio_response():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            content=b"RIFF-synthetic-wav",
            headers={"content-type": "audio/wav"},
        )

    adapter = GroqTTSAdapter(
        api_key="gsk_synthetic_voice_key_123456",
        model="canopylabs/orpheus-v1-english",
        voice="autumn",
        base_url="https://voice.example/v1",
        transport=httpx.MockTransport(handler),
    )
    result = asyncio.run(adapter.synthesize("Synthetic speech."))
    assert result == ServerSpeechAudio(
        audio=b"RIFF-synthetic-wav", media_type="audio/wav"
    )
    payload = json.loads(captured[0].content)
    assert str(captured[0].url) == "https://voice.example/v1/audio/speech"
    assert captured[0].headers["authorization"] == "Bearer gsk_synthetic_voice_key_123456"
    assert payload == {
        "model": "canopylabs/orpheus-v1-english",
        "voice": "autumn",
        "input": "Synthetic speech.",
        "response_format": "wav",
    }
    with pytest.raises(VoiceRequestError):
        asyncio.run(adapter.synthesize("x" * 201))


def test_groq_tts_adapter_maps_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "synthetic"})

    adapter = GroqTTSAdapter(
        api_key="gsk_synthetic_voice_key_123456",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(VoiceRateLimitError):
        asyncio.run(adapter.synthesize("Synthetic speech."))
    unconfigured = GroqTTSAdapter(api_key=None)
    assert unconfigured.is_configured is False
