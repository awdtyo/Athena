"""Shared validation and text helpers for Google service adapters."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from backend.app.google.errors import GoogleValidationError

_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
_WHITESPACE_RE = re.compile(r"\s+")
_SCRIPT_STYLE_RE = re.compile(r"(?is)<(script|style)\b[^>]*>.*?</\1>")
_BREAK_RE = re.compile(r"(?i)<(?:br\s*/?|/p|/div|/li|/tr|/h[1-6])>")
_TAG_RE = re.compile(r"(?s)<[^>]+>")


def url_segment(value: str) -> str:
    return quote(value, safe="")


def require_id(value: Any, field: str, *, max_length: int = 512) -> str:
    if not isinstance(value, str):
        raise GoogleValidationError(f"{field} must be a non-empty string.")
    cleaned = value.strip()
    if (
        not cleaned
        or len(cleaned) > max_length
        or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in cleaned)
    ):
        raise GoogleValidationError(f"{field} is invalid.")
    return cleaned


def require_text(
    value: Any,
    field: str,
    *,
    max_length: int,
    min_length: int = 1,
    allow_newlines: bool = True,
    strip: bool = True,
) -> str:
    if not isinstance(value, str):
        raise GoogleValidationError(f"{field} must be a string.")
    cleaned = value.strip() if strip else value
    if len(cleaned) < min_length:
        raise GoogleValidationError(f"{field} is too short.")
    if len(cleaned) > max_length:
        raise GoogleValidationError(f"{field} is too long.")
    for char in cleaned:
        code = ord(char)
        if code == 0 or code == 127:
            raise GoogleValidationError(f"{field} contains invalid characters.")
        if char in "\r\n":
            if not allow_newlines:
                raise GoogleValidationError(
                    f"{field} must not contain line breaks."
                )
        elif allow_newlines and char == "\t":
            continue
        elif code < 32:
            raise GoogleValidationError(f"{field} contains invalid characters.")
    return cleaned


def optional_text(
    value: Any,
    field: str,
    *,
    max_length: int,
    allow_newlines: bool = True,
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise GoogleValidationError(f"{field} must be a string.")
    if value == "":
        return ""
    return require_text(
        value,
        field,
        max_length=max_length,
        min_length=0,
        allow_newlines=allow_newlines,
        strip=True,
    )


def validate_recipients(
    value: Any,
    field: str,
    *,
    required: bool = True,
    max_count: int = 50,
) -> list[str]:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise GoogleValidationError(f"{field} is required.")
        return []
    if isinstance(value, str):
        raw_items = value.split(",")
    elif isinstance(value, (list, tuple)):
        raw_items = [str(item) for item in value]
    else:
        raise GoogleValidationError(
            f"{field} must be a comma-separated list of email addresses."
        )
    addresses: list[str] = []
    for raw in raw_items:
        item = raw.strip()
        if not item:
            continue
        if len(item) > 320 or not _EMAIL_RE.fullmatch(item):
            raise GoogleValidationError(f"{field} contains an invalid email address.")
        if item not in addresses:
            addresses.append(item)
    if required and not addresses:
        raise GoogleValidationError(f"{field} is required.")
    if len(addresses) > max_count:
        raise GoogleValidationError(f"{field} contains too many recipients.")
    return addresses


def parse_datetime(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip() or len(value) > 64:
        raise GoogleValidationError(
            f"{field} must be an ISO 8601 date-time with timezone offset."
        )
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise GoogleValidationError(
            f"{field} must be an ISO 8601 date-time with timezone offset."
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise GoogleValidationError(f"{field} must include a timezone offset.")
    return parsed.astimezone(timezone.utc)


def truncate(value: str, max_chars: int) -> tuple[str, bool]:
    if len(value) <= max_chars:
        return value, False
    return value[:max_chars], True


def strip_html_to_text(value: str) -> str:
    text = _SCRIPT_STYLE_RE.sub(" ", value)
    text = _BREAK_RE.sub("\n", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = _WHITESPACE_RE.sub(" ", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def normalize_mime_type(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.split(";", 1)[0].strip().lower()[:120]


def int_range(value: Any, field: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GoogleValidationError(f"{field} must be an integer.")
    if value < minimum or value > maximum:
        raise GoogleValidationError(
            f"{field} must be between {minimum} and {maximum}."
        )
    return value
