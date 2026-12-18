"""Split assistant replies into bounded speech chunks for TTS playback."""

from __future__ import annotations

MAX_SPEECH_CHARS = 200
_BOUNDARY_CHARS = ".!?"
_WHITESPACE = " \n\t\r"


def _split_long(segment: str, max_chars: int) -> list[str]:
    remaining = segment.strip()
    chunks: list[str] = []
    while len(remaining) > max_chars:
        window = remaining[: max_chars + 1]
        cut = -1
        for index in range(len(window) - 1, max(0, len(window) // 2) - 1, -1):
            if (
                window[index] in _BOUNDARY_CHARS
                and index + 1 < len(remaining)
                and remaining[index + 1].isspace()
            ):
                cut = index + 1
                break
        if cut <= 0:
            whitespace_index = max(
                remaining.rfind(char, 0, max_chars + 1) for char in _WHITESPACE
            )
            if whitespace_index > 0:
                cut = whitespace_index
        if cut <= 0:
            cut = max_chars
        chunk = remaining[:cut].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[cut:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


def split_speech_chunks(text: str, *, max_chars: int = MAX_SPEECH_CHARS) -> list[str]:
    """Split text into non-empty chunks of at most ``max_chars`` characters."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    cleaned = text.strip()
    if not cleaned:
        return []
    return _split_long(cleaned, max_chars)


class SpeechChunker:
    """Incrementally emit speakable chunks as assistant deltas arrive."""

    def __init__(self, *, max_chars: int = MAX_SPEECH_CHARS) -> None:
        if max_chars < 1:
            raise ValueError("max_chars must be positive")
        self.max_chars = max_chars
        self.buffer = ""

    def _extract_one(self) -> str | None:
        buffer = self.buffer
        if not buffer.strip():
            self.buffer = ""
            return None
        limit = min(len(buffer), self.max_chars)
        for index in range(limit):
            if buffer[index] == "\n":
                chunk = buffer[: index + 1].strip()
                self.buffer = buffer[index + 1 :].lstrip()
                return chunk
            if (
                buffer[index] in _BOUNDARY_CHARS
                and index + 1 < len(buffer)
                and buffer[index + 1].isspace()
            ):
                chunk = buffer[: index + 1].strip()
                self.buffer = buffer[index + 1 :].lstrip()
                return chunk
        if len(buffer) > self.max_chars:
            whitespace_index = max(
                buffer.rfind(char, 0, self.max_chars + 1) for char in _WHITESPACE
            )
            cut = whitespace_index if whitespace_index > 0 else self.max_chars
            chunk = buffer[:cut].strip()
            self.buffer = buffer[cut:].lstrip()
            return chunk
        return None

    def feed(self, delta: str) -> list[str]:
        """Add generated text and return any completed speech chunks."""
        if not delta:
            return []
        self.buffer += delta
        chunks: list[str] = []
        while True:
            chunk = self._extract_one()
            if chunk is None:
                break
            if chunk:
                chunks.append(chunk)
        return chunks

    def flush(self) -> list[str]:
        """Return remaining text as final chunks and reset the buffer."""
        remaining = self.buffer.strip()
        self.buffer = ""
        if not remaining:
            return []
        return split_speech_chunks(remaining, max_chars=self.max_chars)
