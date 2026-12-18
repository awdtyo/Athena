"""Replaceable speech-to-text and text-to-speech adapters for Phase 5 voice."""

from backend.voice.base import (
    BrowserSpeechAudio,
    ServerSpeechAudio,
    SpeechAudio,
    STTAdapter,
    TTSAdapter,
    VoiceAuthenticationError,
    VoiceError,
    VoiceNotConfiguredError,
    VoiceProviderError,
    VoiceRateLimitError,
    VoiceRequestError,
    VoiceResponseError,
    VoiceTemporaryError,
    VoiceTimeoutError,
)

__all__ = [
    "BrowserSpeechAudio",
    "ServerSpeechAudio",
    "SpeechAudio",
    "STTAdapter",
    "TTSAdapter",
    "VoiceAuthenticationError",
    "VoiceError",
    "VoiceNotConfiguredError",
    "VoiceProviderError",
    "VoiceRateLimitError",
    "VoiceRequestError",
    "VoiceResponseError",
    "VoiceTemporaryError",
    "VoiceTimeoutError",
]
