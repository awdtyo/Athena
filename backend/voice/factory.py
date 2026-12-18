"""Build configured voice adapters from application settings."""

from __future__ import annotations

from backend.app.config import Settings
from backend.voice.base import STTAdapter, TTSAdapter
from backend.voice.browser import BrowserTTSAdapter
from backend.voice.groq import GroqSTTAdapter, GroqTTSAdapter


def build_stt_adapter(settings: Settings) -> STTAdapter:
    if settings.voice_stt_provider == "groq":
        return GroqSTTAdapter(
            api_key=settings.voice_stt_provider_api_key,
            model=settings.voice_stt_model,
            base_url=settings.voice_stt_base_url,
            timeout_seconds=settings.voice_stt_timeout_seconds,
            connect_timeout_seconds=settings.voice_connect_timeout_seconds,
        )
    raise ValueError("Unsupported STT provider.")


def build_tts_adapter(settings: Settings) -> TTSAdapter:
    if settings.voice_tts_provider == "browser":
        return BrowserTTSAdapter(voice=settings.voice_tts_voice)
    if settings.voice_tts_provider == "groq":
        return GroqTTSAdapter(
            api_key=settings.voice_tts_provider_api_key,
            model=settings.voice_tts_model,
            voice=settings.voice_tts_voice,
            base_url=settings.voice_tts_base_url,
            timeout_seconds=settings.voice_tts_timeout_seconds,
            connect_timeout_seconds=settings.voice_connect_timeout_seconds,
        )
    raise ValueError("Unsupported TTS provider.")
