"""Groq speech-to-text and optional Orpheus text-to-speech adapters."""

from __future__ import annotations

import httpx

from backend.voice.base import (
    ServerSpeechAudio,
    SpeechAudio,
    VoiceAuthenticationError,
    VoiceNotConfiguredError,
    VoiceProviderError,
    VoiceRateLimitError,
    VoiceRequestError,
    VoiceResponseError,
    VoiceTemporaryError,
    VoiceTimeoutError,
)
from backend.voice.chunking import MAX_SPEECH_CHARS


def _raise_for_status(status_code: int) -> None:
    if status_code in {401, 403}:
        raise VoiceAuthenticationError()
    if status_code == 429:
        raise VoiceRateLimitError()
    if status_code >= 500:
        raise VoiceTemporaryError()
    if status_code >= 400:
        raise VoiceRequestError()


class GroqSTTAdapter:
    """OpenAI-compatible Groq audio transcription adapter."""

    name = "groq"
    model: str

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "whisper-large-v3-turbo",
        base_url: str = "https://api.groq.com/openai/v1",
        timeout_seconds: float = 30.0,
        connect_timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) else None
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.connect_timeout_seconds = connect_timeout_seconds
        self._transport = transport
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    async def transcribe(
        self, audio: bytes, *, content_type: str, filename: str
    ) -> str:
        if not self._api_key:
            raise VoiceNotConfiguredError()
        if not audio:
            raise VoiceRequestError()

        headers = {"Authorization": f"Bearer {self._api_key}"}
        url = f"{self.base_url}/audio/transcriptions"
        files = {"file": (filename, audio, content_type)}
        data = {"model": self.model, "response_format": "json"}

        client = self._http_client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    self.timeout_seconds,
                    connect=self.connect_timeout_seconds,
                ),
                transport=self._transport,
            )
        try:
            try:
                response = await client.post(
                    url, headers=headers, files=files, data=data
                )
            except httpx.TimeoutException as exc:
                raise VoiceTimeoutError() from exc
            except httpx.RequestError as exc:
                raise VoiceTemporaryError() from exc
            _raise_for_status(response.status_code)
            try:
                payload = response.json()
            except ValueError as exc:
                raise VoiceResponseError() from exc
            if not isinstance(payload, dict) or not isinstance(
                payload.get("text"), str
            ):
                raise VoiceResponseError()
            return payload["text"].strip()
        finally:
            if owns_client:
                await client.aclose()


class GroqTTSAdapter:
    """Optional server-side Groq Orpheus WAV synthesis adapter."""

    name = "groq"
    output_mode = "server"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "canopylabs/orpheus-v1-english",
        voice: str = "autumn",
        base_url: str = "https://api.groq.com/openai/v1",
        timeout_seconds: float = 30.0,
        connect_timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) else None
        self.model = model
        self.voice = voice
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.connect_timeout_seconds = connect_timeout_seconds
        self._transport = transport
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    async def synthesize(self, text: str) -> SpeechAudio:
        if not self._api_key:
            raise VoiceNotConfiguredError()
        cleaned = text.strip()
        if not cleaned or len(cleaned) > MAX_SPEECH_CHARS:
            raise VoiceRequestError()

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "audio/wav",
        }
        url = f"{self.base_url}/audio/speech"
        payload = {
            "model": self.model,
            "voice": self.voice,
            "input": cleaned,
            "response_format": "wav",
        }
        client = self._http_client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    self.timeout_seconds,
                    connect=self.connect_timeout_seconds,
                ),
                transport=self._transport,
            )
        try:
            try:
                response = await client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                raise VoiceTimeoutError() from exc
            except httpx.RequestError as exc:
                raise VoiceTemporaryError() from exc
            _raise_for_status(response.status_code)
            if not response.content:
                raise VoiceResponseError()
            media_type = (
                response.headers.get("content-type", "audio/wav")
                .split(";", 1)[0]
                .strip()
                .lower()
            )
            if not media_type.startswith("audio/"):
                media_type = "audio/wav"
            return ServerSpeechAudio(audio=response.content, media_type=media_type)
        finally:
            if owns_client:
                await client.aclose()


def voice_error_for_exception(exc: Exception) -> VoiceProviderError:
    """Map unexpected adapter exceptions to a safe error without leaking details."""
    if isinstance(exc, VoiceProviderError):
        return exc
    if isinstance(exc, TimeoutError):
        return VoiceTimeoutError()
    return VoiceProviderError()
