"""Wake-word extension point.

Phase 8 deliberately does not start microphone capture or a wake-word runtime.
The evaluation and future contract are documented in
``docs/wake-word-evaluation.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class WakeWordEvent:
    """A future detector's activation event."""

    keyword: str
    confidence: float
    detected_at: str


class WakeWordDetector(Protocol):
    """Minimal contract a future local detector must implement."""

    def status(self) -> dict[str, Any]:
        """Return safe status metadata for monitoring."""

    def start(self) -> None:
        """Begin listening only after hardware and privacy approval."""

    def stop(self) -> None:
        """Stop listening and release audio resources."""

    def poll(self) -> list[WakeWordEvent]:
        """Return detections since the previous poll."""


class DeferredWakeWordDetector:
    """Non-listening placeholder that reports wake word as deferred."""

    def __init__(self, *, enabled: bool = False) -> None:
        self._enabled = bool(enabled)
        self._started = False

    def status(self) -> dict[str, Any]:
        return {
            "implemented": False,
            "enabled": self._enabled,
            "listening": False,
            "status": "deferred",
            "reason": "wake_word_runtime_deferred",
            "candidate": "openWakeWord",
            "extension_point": "backend.app.wake_word.WakeWordDetector",
            "evaluation_document": "docs/wake-word-evaluation.md",
        }

    def start(self) -> None:
        raise RuntimeError("wake_word_runtime_deferred")

    def stop(self) -> None:
        self._started = False

    def poll(self) -> list[WakeWordEvent]:
        return []


def build_wake_word_detector(settings: Any) -> WakeWordDetector:
    """Return the safe Phase 8 detector placeholder.

    Even if ``wake_word_enabled`` is configured, no audio runtime is started.
    """
    return DeferredWakeWordDetector(
        enabled=bool(getattr(settings, "wake_word_enabled", False))
    )
