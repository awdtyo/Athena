"""Provider-neutral speech interfaces and safe error types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable


class VoiceError(Exception):
    """Base error for speech provider failures with safe public metadata."""

    code = "voice_provider_error"
    public_message = "The speech provider request failed."
    retryable = False


VoiceProviderError = VoiceError


class VoiceNotConfiguredError(VoiceError):
    code = "voice_provider_not_configured"
    public_message = "The speech provider is not configured."


class VoiceAuthenticationError(VoiceError):
    code = "voice_provider_auth_failed"
    public_message = "The speech provider authentication failed."


class VoiceRateLimitError(VoiceError):
    code = "voice_provider_rate_limited"
    public_message = "The speech provider rate limit was reached. Try again later."
    retryable = True


class VoiceTimeoutError(VoiceError):
    code = "voice_provider_timeout"
    public_message = "The speech provider timed out."
    retryable = True


class VoiceTemporaryError(VoiceError):
    code = "voice_provider_unavailable"
    public_message = "The speech provider is temporarily unavailable. Try again later."
    retryable = True


class VoiceRequestError(VoiceError):
    code = "voice_provider_request_error"
    public_message = "The speech provider rejected the request."


class VoiceResponseError(VoiceError):
    code = "voice_provider_response_error"
    public_message = "The speech provider returned an invalid response."


@dataclass(frozen=True)
class BrowserSpeechAudio:
    """Instruction for the browser's local speechSynthesis engine."""

    text: str
    kind: Literal["browser"] = "browser"
    audio: None = None
    media_type: None = None


@dataclass(frozen=True)
class ServerSpeechAudio:
    """Synthesized audio bytes returned by a server-side TTS provider."""

    audio: bytes
    media_type: str
    kind: Literal["server"] = "server"
    text: None = None


SpeechAudio = BrowserSpeechAudio | ServerSpeechAudio


@runtime_checkable
class STTAdapter(Protocol):
    """Minimal interface implemented by speech-to-text providers."""

    name: str
    model: str

    @property
    def is_configured(self) -> bool:
        """Whether the adapter has enough configuration to run."""
        ...

    async def transcribe(
        self, audio: bytes, *, content_type: str, filename: str
    ) -> str:
        """Transcribe one audio clip into plain text."""
        ...


@runtime_checkable
class TTSAdapter(Protocol):
    """Minimal interface implemented by speech-synthesis providers."""

    name: str
    model: str
    voice: str
    output_mode: Literal["browser", "server"]

    @property
    def is_configured(self) -> bool:
        """Whether the adapter is ready to synthesize or instruct playback."""
        ...

    async def synthesize(self, text: str) -> SpeechAudio:
        """Return browser speech instructions or synthesized audio bytes."""
        ...
