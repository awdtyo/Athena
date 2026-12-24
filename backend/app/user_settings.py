"""Non-secret user preferences, first-run checklist and provider-test limits."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from backend.app.style_notes import load_style_notes

PREFERENCES_SETTING_KEY = "ui_preferences"
CHECKLIST_DISMISSED_SETTING_KEY = "first_run_checklist_dismissed"

DEFAULT_PREFERENCES: dict[str, Any] = {
    "default_view": "today",
    "compact_mode": False,
}

_ALLOWED_DEFAULT_VIEWS = {"today", "chat"}


def load_preferences(app_settings: Any) -> dict[str, Any]:
    """Return validated non-secret UI preferences with safe defaults."""
    preferences = dict(DEFAULT_PREFERENCES)
    if app_settings is None:
        return preferences
    try:
        raw = app_settings.get(PREFERENCES_SETTING_KEY)
        if not raw:
            return preferences
        data = json.loads(raw)
    except Exception:
        return preferences
    if not isinstance(data, dict):
        return preferences
    default_view = data.get("default_view")
    if isinstance(default_view, str) and default_view in _ALLOWED_DEFAULT_VIEWS:
        preferences["default_view"] = default_view
    compact_mode = data.get("compact_mode")
    if isinstance(compact_mode, bool):
        preferences["compact_mode"] = compact_mode
    return preferences


def save_preferences(
    app_settings: Any, default_view: str, compact_mode: bool
) -> dict[str, Any]:
    preferences = {
        "default_view": default_view,
        "compact_mode": bool(compact_mode),
    }
    app_settings.set(PREFERENCES_SETTING_KEY, json.dumps(preferences))
    return preferences


def load_checklist_dismissed(app_settings: Any) -> bool:
    if app_settings is None:
        return False
    try:
        raw = app_settings.get(CHECKLIST_DISMISSED_SETTING_KEY)
    except Exception:
        return False
    return str(raw or "").strip().lower() in {"1", "true", "yes"}


def set_checklist_dismissed(app_settings: Any, dismissed: bool) -> bool:
    value = "true" if dismissed else "false"
    app_settings.set(CHECKLIST_DISMISSED_SETTING_KEY, value)
    return bool(dismissed)


def _safe_attr(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    try:
        return getattr(obj, name, default)
    except Exception:
        return default


def _search_configured(state: Any) -> bool:
    research = getattr(state, "research", None)
    provider = getattr(research, "provider", None)
    return bool(_safe_attr(provider, "is_configured", False))


def _google_connected(state: Any) -> bool:
    google = getattr(state, "google", None)
    if google is None:
        return False
    try:
        status = google.status()
    except Exception:
        return False
    return isinstance(status, dict) and bool(status.get("connected"))


def _telegram_configured(settings: Any) -> bool:
    token = getattr(settings, "telegram_bot_token", None)
    has_token = bool(
        token is not None and token.get_secret_value().strip()
    )
    chat_id = getattr(settings, "telegram_chat_id", "") or ""
    return bool(has_token and chat_id.strip())


def build_checklist(app: Any) -> dict[str, Any]:
    """Compute the first-run checklist from real configuration state only."""
    settings = app.state.settings
    app_settings = getattr(app.state, "app_settings", None)
    provider = getattr(app.state, "provider", None)
    style_notes = load_style_notes(app_settings)

    items = [
        {
            "id": "auth",
            "label": "Password sign-in",
            "complete": bool(getattr(settings, "auth_configured", False)),
            "optional": False,
        },
        {
            "id": "provider",
            "label": "LLM provider",
            "complete": bool(_safe_attr(provider, "is_configured", False)),
            "optional": False,
        },
        {
            "id": "search",
            "label": "Web search",
            "complete": _search_configured(app.state),
            "optional": True,
        },
        {
            "id": "style_notes",
            "label": "Answer style notes",
            "complete": bool(style_notes),
            "optional": True,
        },
        {
            "id": "google",
            "label": "Google account",
            "complete": _google_connected(app.state),
            "optional": True,
        },
        {
            "id": "telegram",
            "label": "Telegram notifications",
            "complete": _telegram_configured(settings),
            "optional": True,
        },
    ]
    return {
        "items": items,
        "dismissed": load_checklist_dismissed(app_settings),
    }


class ProviderTestLimiter:
    """Per-target cooldown for settings provider tests (one per minute)."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self.window_seconds = float(window_seconds)
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def acquire(self, target: str, now: float | None = None) -> int | None:
        """Return Retry-After seconds when limited, else record and return None."""
        current = time.monotonic() if now is None else now
        with self._lock:
            last = self._last.get(target)
            if last is not None:
                elapsed = current - last
                if elapsed < self.window_seconds:
                    retry = max(1, int(self.window_seconds - elapsed + 0.999))
                    return retry
            self._last[target] = current
        return None

    def reset(self) -> None:
        with self._lock:
            self._last.clear()
