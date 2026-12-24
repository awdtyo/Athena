"""In-memory login failure throttling with increasing capped delay."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

FAILURE_WINDOW_SECONDS = 15 * 60
FREE_FAILURES = 4
BASE_DELAY_SECONDS = 0.15
MAX_DELAY_SECONDS = 2.0


@dataclass
class _Entry:
    failures: list[float] = field(default_factory=list)


class LoginThrottle:
    """Track failed logins per IP prefix and account with a capped delay."""

    def __init__(self) -> None:
        self._entries: dict[str, _Entry] = {}
        self._lock = threading.Lock()

    def _keys(self, ip_prefix: str, account: str) -> tuple[str, str]:
        return (f"ip:{ip_prefix}", f"account:{account}")

    def _prune(self, entry: _Entry, now: float) -> None:
        cutoff = now - FAILURE_WINDOW_SECONDS
        entry.failures = [stamp for stamp in entry.failures if stamp > cutoff]

    def failure_count(self, ip_prefix: str, account: str, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        with self._lock:
            counts = []
            for key in self._keys(ip_prefix, account):
                entry = self._entries.get(key, _Entry())
                self._prune(entry, now)
                if entry.failures:
                    self._entries[key] = entry
                else:
                    self._entries.pop(key, None)
                counts.append(len(entry.failures))
            return max(counts, default=0)

    def delay_for(self, ip_prefix: str, account: str, now: float | None = None) -> float:
        count = self.failure_count(ip_prefix, account, now)
        if count <= FREE_FAILURES:
            return 0.0
        return min(BASE_DELAY_SECONDS * (2 ** (count - FREE_FAILURES - 1)), MAX_DELAY_SECONDS)

    def record_failure(self, ip_prefix: str, account: str, now: float | None = None) -> float:
        now = time.monotonic() if now is None else now
        with self._lock:
            for key in self._keys(ip_prefix, account):
                entry = self._entries.setdefault(key, _Entry())
                self._prune(entry, now)
                entry.failures.append(now)
            count = max(
                len(self._entries[key].failures)
                for key in self._keys(ip_prefix, account)
            )
        if count <= FREE_FAILURES:
            return 0.0
        return min(BASE_DELAY_SECONDS * (2 ** (count - FREE_FAILURES - 1)), MAX_DELAY_SECONDS)

    def reset(self, ip_prefix: str, account: str) -> None:
        with self._lock:
            for key in self._keys(ip_prefix, account):
                self._entries.pop(key, None)

    def apply_delay(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)
