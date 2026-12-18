"""Bounded, owner-bound in-memory voice session tracking."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from uuid import uuid4


class VoiceSessionLimitError(Exception):
    """Raised when the maximum number of active voice sessions is reached."""


class VoiceSessionNotFoundError(LookupError):
    """Raised when a voice session does not exist for the authenticated owner."""


@dataclass
class VoiceSession:
    id: str
    owner: str
    created_at: float
    deadline: float
    cancel_event: asyncio.Event
    finished: bool = False
    reason: str | None = None
    expiry_task: asyncio.Task[None] | None = field(default=None, repr=False)

    @property
    def expired(self) -> bool:
        return time.monotonic() >= self.deadline

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline - time.monotonic())

    def cancel(self, reason: str = "cancelled") -> None:
        if not self.reason:
            self.reason = reason
        self.cancel_event.set()


class VoiceSessionManager:
    """Track active voice turns with duration limits and cancellation."""

    def __init__(
        self,
        *,
        max_active_sessions: int = 2,
        max_session_seconds: float = 90.0,
    ) -> None:
        self.max_active_sessions = max_active_sessions
        self.max_session_seconds = max_session_seconds
        self._sessions: dict[str, VoiceSession] = {}

    def _remove(self, session_id: str) -> VoiceSession | None:
        session = self._sessions.pop(session_id, None)
        if session is not None:
            session.finished = True
            task = session.expiry_task
            if task is not None and task is not asyncio.current_task():
                task.cancel()
        return session

    def _cleanup_expired(self) -> None:
        now = time.monotonic()
        for session_id, session in list(self._sessions.items()):
            if now >= session.deadline and not session.finished:
                session.cancel("timeout")
                self._remove(session_id)
            elif session.finished:
                self._sessions.pop(session_id, None)

    async def _expire(self, session: VoiceSession) -> None:
        try:
            await asyncio.sleep(session.remaining_seconds())
            session.cancel("timeout")
        except asyncio.CancelledError:
            return

    def active_count(self) -> int:
        self._cleanup_expired()
        return len(self._sessions)

    def create(self, owner: str) -> VoiceSession:
        self._cleanup_expired()
        if len(self._sessions) >= self.max_active_sessions:
            raise VoiceSessionLimitError()
        now = time.monotonic()
        session = VoiceSession(
            id=str(uuid4()),
            owner=owner,
            created_at=now,
            deadline=now + self.max_session_seconds,
            cancel_event=asyncio.Event(),
        )
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            session.expiry_task = asyncio.create_task(self._expire(session))
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str, owner: str) -> VoiceSession:
        self._cleanup_expired()
        session = self._sessions.get(session_id)
        if session is None or session.owner != owner:
            raise VoiceSessionNotFoundError(session_id)
        return session

    def cancel(self, session_id: str, owner: str) -> VoiceSession:
        session = self.get(session_id, owner)
        session.cancel("cancelled")
        return session

    def finish(self, session_id: str) -> None:
        self._remove(session_id)

    def clear(self) -> None:
        for session_id in list(self._sessions):
            self._remove(session_id)
