"""Zero-cost browser speechSynthesis TTS adapter."""

from __future__ import annotations

from backend.voice.base import BrowserSpeechAudio, SpeechAudio, VoiceRequestError
from backend.voice.chunking import MAX_SPEECH_CHARS


class BrowserTTSAdapter:
    """Return text chunks for the browser's local speechSynthesis engine."""

    name = "browser"
    model = "browser-speech-synthesis"
    output_mode = "browser"

    def __init__(self, *, voice: str = "autumn") -> None:
        self.voice = voice

    @property
    def is_configured(self) -> bool:
        return True

    async def synthesize(self, text: str) -> SpeechAudio:
        cleaned = text.strip()
        if not cleaned or len(cleaned) > MAX_SPEECH_CHARS:
            raise VoiceRequestError()
        return BrowserSpeechAudio(text=cleaned)
