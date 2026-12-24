"""Non-secret user preferences, first-run checklist and provider-test limits."""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from backend.app.style_notes import load_style_notes
from backend.app.time_utils import utc_now_iso

PREFERENCES_SETTING_KEY = "ui_preferences"
CHECKLIST_DISMISSED_SETTING_KEY = "first_run_checklist_dismissed"
ONBOARDING_COMPLETED_AT_SETTING_KEY = "onboarding_completed_at"
ONBOARDING_VERSION_SETTING_KEY = "onboarding_version"
PROVIDER_TESTED_SETTING_KEY = "provider_tested"
TIMEZONE_CONFIRMED_SETTING_KEY = "timezone_confirmed"
CURRENT_ONBOARDING_VERSION = 1

CHECKLIST_GROUPS = ("required", "recommended", "optional")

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


def _load_bool(app_settings: Any, key: str) -> bool:
    if app_settings is None:
        return False
    try:
        raw = app_settings.get(key)
    except Exception:
        return False
    return str(raw or "").strip().lower() in {"1", "true", "yes"}


def _set_bool(app_settings: Any, key: str, value: bool) -> bool:
    if app_settings is None:
        return False
    app_settings.set(key, "true" if value else "false")
    return bool(value)


def load_onboarding_completed_at(app_settings: Any) -> str | None:
    if app_settings is None:
        return None
    try:
        raw = app_settings.get(ONBOARDING_COMPLETED_AT_SETTING_KEY)
    except Exception:
        return None
    text = str(raw or "").strip()
    return text or None


def load_onboarding_version(app_settings: Any) -> int:
    if app_settings is None:
        return 0
    try:
        raw = app_settings.get(ONBOARDING_VERSION_SETTING_KEY)
    except Exception:
        return 0
    try:
        return int(str(raw or "0").strip())
    except (TypeError, ValueError):
        return 0


def is_onboarding_complete(app_settings: Any) -> bool:
    completed_at = load_onboarding_completed_at(app_settings)
    if not completed_at:
        return False
    return load_onboarding_version(app_settings) >= CURRENT_ONBOARDING_VERSION


def mark_onboarding_complete(
    app_settings: Any, version: int = CURRENT_ONBOARDING_VERSION
) -> str | None:
    """Mark onboarding complete idempotently and return its completion time."""
    if app_settings is None:
        return None
    existing_at = load_onboarding_completed_at(app_settings)
    existing_version = load_onboarding_version(app_settings)
    if existing_at and existing_version >= version:
        return existing_at
    completed_at = existing_at or utc_now_iso()
    app_settings.set(ONBOARDING_COMPLETED_AT_SETTING_KEY, completed_at)
    app_settings.set(ONBOARDING_VERSION_SETTING_KEY, str(int(version)))
    return completed_at


def reset_onboarding(app_settings: Any) -> None:
    """Clear onboarding lifecycle state and restore the Today card."""
    if app_settings is None:
        return
    app_settings.set(ONBOARDING_COMPLETED_AT_SETTING_KEY, "")
    app_settings.set(ONBOARDING_VERSION_SETTING_KEY, "0")
    set_checklist_dismissed(app_settings, False)


def load_provider_tested(app_settings: Any) -> bool:
    return _load_bool(app_settings, PROVIDER_TESTED_SETTING_KEY)


def set_provider_tested(app_settings: Any, tested: bool) -> bool:
    return _set_bool(app_settings, PROVIDER_TESTED_SETTING_KEY, tested)


def load_timezone_confirmed(app_settings: Any) -> bool:
    return _load_bool(app_settings, TIMEZONE_CONFIRMED_SETTING_KEY)


def set_timezone_confirmed(app_settings: Any, confirmed: bool) -> bool:
    return _set_bool(app_settings, TIMEZONE_CONFIRMED_SETTING_KEY, confirmed)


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


def _repo_has_rows(result: Any) -> bool:
    if isinstance(result, tuple) and len(result) == 2:
        rows, total = result
        try:
            if int(total) > 0:
                return True
        except (TypeError, ValueError):
            pass
        return bool(rows)
    if isinstance(result, list):
        return len(result) > 0
    if isinstance(result, dict):
        return bool(result)
    return bool(result)


def _first_action_exists(state: Any) -> bool:
    """Safely probe tasks, reminders and memories; errors count as incomplete."""
    found = False
    productivity_repo = getattr(state, "productivity_repo", None)
    if productivity_repo is not None:
        for method_name in ("list_tasks", "list_reminders"):
            method = getattr(productivity_repo, method_name, None)
            if not callable(method):
                continue
            try:
                if _repo_has_rows(method(limit=1)):
                    found = True
            except Exception:
                continue
    memory_repo = getattr(state, "memory_repository", None)
    if memory_repo is not None:
        memory_method = getattr(memory_repo, "list_memories", None)
        if callable(memory_method):
            try:
                if _repo_has_rows(memory_method(limit=1)):
                    found = True
            except Exception:
                pass
    return found


def _ensure_onboarding_state(app_settings: Any, required_complete: bool) -> None:
    """Auto-complete existing installs while preserving fresh-install lifecycle."""
    if app_settings is None:
        return
    try:
        completed_at = app_settings.get(ONBOARDING_COMPLETED_AT_SETTING_KEY)
        version_raw = app_settings.get(ONBOARDING_VERSION_SETTING_KEY)
    except Exception:
        return
    if str(completed_at or "").strip():
        return
    version_text = str(version_raw or "").strip()
    if version_text:
        return
    if required_complete:
        mark_onboarding_complete(app_settings)
    else:
        # Track this install so finishing required steps later shows the ready
        # state instead of auto-completing silently.
        app_settings.set(ONBOARDING_VERSION_SETTING_KEY, "0")


def build_checklist(app: Any) -> dict[str, Any]:
    """Compute the onboarding checklist from real configuration state only."""
    settings = app.state.settings
    app_settings = getattr(app.state, "app_settings", None)
    provider = getattr(app.state, "provider", None)
    style_notes = load_style_notes(app_settings)

    auth_complete = bool(getattr(settings, "auth_configured", False))
    provider_configured = bool(_safe_attr(provider, "is_configured", False))
    provider_tested = load_provider_tested(app_settings)
    provider_complete = provider_configured or provider_tested
    timezone = str(getattr(settings, "timezone", "") or "").strip()
    timezone_confirmed = load_timezone_confirmed(app_settings)
    timezone_complete = bool(timezone and timezone_confirmed)
    search_complete = _search_configured(app.state)
    first_action_complete = _first_action_exists(app.state)
    google_complete = _google_connected(app.state)
    telegram_complete = _telegram_configured(settings)

    if not provider_configured:
        provider_detail = (
            "Not configured. Set provider credentials in .env or add a custom provider."
        )
    elif provider_tested:
        provider_detail = "Configured and tested successfully."
    else:
        provider_detail = "Configured. Run a provider test to confirm the model responds."

    items = [
        {
            "id": "auth",
            "label": "Password sign-in",
            "description": "Protect this install with the configured password sign-in.",
            "group": "required",
            "complete": auth_complete,
            "optional": False,
            "step": 1,
            "action": {"kind": "navigate", "target": "settings"},
            "detail": (
                "Password sign-in is configured."
                if auth_complete
                else "Set ATHENA_PASSWORD in the backend environment."
            ),
        },
        {
            "id": "provider",
            "label": "LLM provider",
            "description": "Connect a model provider so Athena can answer and use tools.",
            "group": "required",
            "complete": provider_complete,
            "optional": False,
            "step": 2,
            "action": {"kind": "command", "target": "test-provider"},
            "detail": provider_detail,
        },
        {
            "id": "timezone",
            "label": "Confirm timezone",
            "description": "Check that reminders and briefings use your local timezone.",
            "group": "recommended",
            "complete": timezone_complete,
            "optional": True,
            "step": 3,
            "action": {"kind": "command", "target": "confirm-timezone"},
            "detail": (
                f"Timezone confirmed: {timezone or 'unset'}."
                if timezone_complete
                else f"App timezone is {timezone or 'unset'}. Confirm it or update TIMEZONE in .env."
            ),
        },
        {
            "id": "search",
            "label": "Web search",
            "description": "Add a search provider for research and current information.",
            "group": "recommended",
            "complete": search_complete,
            "optional": True,
            "step": 4,
            "action": {"kind": "navigate", "target": "research"},
            "detail": (
                "A web search provider is configured."
                if search_complete
                else "No web search provider is configured. Add one in the backend environment."
            ),
        },
        {
            "id": "first_action",
            "label": "Create your first item",
            "description": "Add a task, reminder or memory to make Athena useful right away.",
            "group": "recommended",
            "complete": first_action_complete,
            "optional": True,
            "step": 5,
            "action": {"kind": "navigate", "target": "tasks:new"},
            "detail": (
                "You already have a task, reminder or memory saved."
                if first_action_complete
                else "No tasks, reminders or memories yet. Create a first task or conversation."
            ),
        },
        {
            "id": "style_notes",
            "label": "Answer style notes",
            "description": "Shape tone, length and formatting for future answers.",
            "group": "optional",
            "complete": bool(style_notes),
            "optional": True,
            "step": 6,
            "action": {"kind": "focus", "target": "settings:style-notes"},
            "detail": (
                f"{len(style_notes)} saved style "
                f"{'note' if len(style_notes) == 1 else 'notes'}."
                if style_notes
                else "No style notes saved yet. Optional."
            ),
        },
        {
            "id": "google",
            "label": "Google account",
            "description": "Connect Google for read-only Gmail, Calendar, Drive and Tasks.",
            "group": "optional",
            "complete": google_complete,
            "optional": True,
            "step": 7,
            "action": {"kind": "command", "target": "connect-google"},
            "detail": (
                "Google account is connected."
                if google_complete
                else "Google is not connected. Optional."
            ),
        },
        {
            "id": "telegram",
            "label": "Telegram notifications",
            "description": "Send reminders and briefings through a Telegram bot.",
            "group": "optional",
            "complete": telegram_complete,
            "optional": True,
            "step": 8,
            "action": {"kind": "focus", "target": "settings:notifications"},
            "detail": (
                "Telegram notifications are configured."
                if telegram_complete
                else "Telegram bot token and chat ID are not configured. Optional."
            ),
        },
    ]

    required_complete = all(
        item["complete"] for item in items if item["group"] == "required"
    )
    _ensure_onboarding_state(app_settings, required_complete)

    completed_count = sum(1 for item in items if item["complete"])
    required_remaining = sum(
        1
        for item in items
        if item["group"] == "required" and not item["complete"]
    )
    completed_at = load_onboarding_completed_at(app_settings)
    stored_version = load_onboarding_version(app_settings)
    onboarding_completed = bool(
        completed_at and stored_version >= CURRENT_ONBOARDING_VERSION
    )
    return {
        "items": items,
        "dismissed": load_checklist_dismissed(app_settings),
        "onboarding_completed": onboarding_completed,
        "onboarding_completed_at": completed_at,
        "onboarding_version": stored_version,
        "onboarding_current_version": CURRENT_ONBOARDING_VERSION,
        "required_complete": required_complete,
        "ready": required_complete,
        "completed_count": completed_count,
        "total_count": len(items),
        "required_remaining": required_remaining,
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
