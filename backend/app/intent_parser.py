"""Deterministic timezone-aware parser for plain-language task/reminder intent."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo
import re

_WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
_REMINDER_RE = re.compile(r"\b(remind me|reminder|don'?t let me forget)\b", re.I)
_TASK_RE = re.compile(r"\b(add (a )?task|create (a )?task|todo|to-do|task to)\b", re.I)
_CLEAN_PREFIX_RE = re.compile(
    r"^\s*(please\s+)?(remind me to|remind me|set (a )?reminder (to|for)|"
    r"add (a )?task (to|for)?|create (a )?task (to|for)?|add todo|todo|task)\s*[:,-]?\s*",
    re.I,
)
_TIME_RE = re.compile(
    r"\b(?:at|by|around|for)?\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.I
)
_BARE_TIME_RE = re.compile(r"\b(?:at|by)\s+(\d{1,2})(?::(\d{2}))?\b", re.I)
_IN_N_RE = re.compile(r"\bin\s+(\d{1,4})\s*(minutes?|mins?|hours?|hrs?|days?)\b", re.I)
_DATE_ISO_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}):(\d{2}))?\b")
_WEEKDAY_RE = re.compile(
    r"\b(next\s+)?(" + "|".join(_WEEKDAYS) + r")\b", re.I
)
_STRIP_TAIL_RE = re.compile(
    r"\s+(?:(?:by|on)\s+)?\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?\s*$|\s+\b(?:by|on)\s+(?:next\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b.*$|\s+\b(?:tomorrow|today|tonight|next week)\b.*$|\s+\bin\s+\d{1,4}\s*(?:minutes?|mins?|hours?|hrs?|days?)\b.*$|\s+\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\b.*$",
    re.I,
)


def _parse_time(text: str) -> tuple[int, int, bool] | None:
    match = _TIME_RE.search(text)
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3).lower()
    if minute > 59 or hour < 1 or hour > 12:
        return None
    if meridiem == "pm" and hour != 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    return hour, minute, True


def _parse_due(text: str, now: datetime) -> datetime | None:
    due_date: datetime | None = None
    lowered = text.lower()

    iso = _DATE_ISO_RE.search(text)
    if iso:
        try:
            if iso.group(2) is not None:
                parsed = datetime.fromisoformat(
                    f"{iso.group(1)}T{iso.group(2)}:{iso.group(3)}"
                )
                due_date = parsed.replace(tzinfo=now.tzinfo)
            else:
                parsed_date = datetime.fromisoformat(iso.group(1))
                due_date = parsed_date.replace(
                    hour=9, minute=0, tzinfo=now.tzinfo
                )
        except ValueError:
            due_date = None

    if due_date is None and "tomorrow" in lowered:
        due_date = (now + timedelta(days=1)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
    if due_date is None and ("today" in lowered or "tonight" in lowered):
        due_date = now.replace(hour=18 if "tonight" in lowered else 9,
                               minute=0, second=0, microsecond=0)
    if due_date is None and "next week" in lowered:
        due_date = (now + timedelta(days=7)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
    if due_date is None:
        weekday = _WEEKDAY_RE.search(text)
        if weekday:
            target = _WEEKDAYS[weekday.group(2).lower()]
            days_ahead = (target - now.weekday()) % 7
            if days_ahead == 0 or weekday.group(1):
                days_ahead = days_ahead or 7
                if weekday.group(1) and days_ahead < 7:
                    days_ahead += 7
            due_date = (now + timedelta(days=days_ahead)).replace(
                hour=9, minute=0, second=0, microsecond=0
            )
    if due_date is None:
        relative = _IN_N_RE.search(text)
        if relative:
            amount = int(relative.group(1))
            unit = relative.group(2).lower()
            if unit.startswith("min"):
                due_date = now + timedelta(minutes=amount)
            elif unit.startswith("h"):
                due_date = now + timedelta(hours=amount)
            else:
                due_date = now + timedelta(days=amount)

    time_parts = _parse_time(text)
    if time_parts is None:
        bare = _BARE_TIME_RE.search(text)
        if bare:
            hour = int(bare.group(1))
            minute = int(bare.group(2) or 0)
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                time_parts = (hour, minute, False)
    if time_parts is not None and due_date is None:
        hour, minute, _ = time_parts
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        due_date = candidate
    if time_parts is not None and due_date is not None and not iso:
        hour, minute, _ = time_parts
        due_date = due_date.replace(hour=hour, minute=minute)
    if due_date is not None and due_date <= now and _IN_N_RE.search(text) is None:
        # A bare time that already passed moves to tomorrow; explicit past dates
        # stay as written so the confirmation card lets the user correct them.
        if "today" not in lowered and "tonight" not in lowered and not iso:
            due_date += timedelta(days=1)
    return due_date


def parse_intent(
    text: str,
    *,
    timezone_name: str = "UTC",
    now: datetime | None = None,
) -> dict[str, Any]:
    content = (text or "").strip()
    tz = ZoneInfo(timezone_name)
    current = (now or datetime.now(tz)).astimezone(tz)
    intent: str | None = None
    if _REMINDER_RE.search(content):
        intent = "reminder"
    elif _TASK_RE.search(content):
        intent = "task"

    title = _CLEAN_PREFIX_RE.sub("", content).strip()
    due = _parse_due(content, current) if intent else None
    if due is not None:
        title = _STRIP_TAIL_RE.sub("", title).strip()
    title = re.sub(r"\s+", " ", title).strip(" ,.-")[:200]
    if not title:
        title = content[:200]
    return {
        "intent": intent,
        "proposal": intent is not None,
        "requires_confirmation": True,
        "title": title,
        "due_at": due.isoformat() if due is not None else None,
        "timezone": timezone_name,
        "original_text": content[:500],
        "summary": (
            f"Create a {intent}: {title}"
            + (f" due {due.isoformat()}" if due else " (no due time detected)")
            if intent
            else None
        ),
    }
