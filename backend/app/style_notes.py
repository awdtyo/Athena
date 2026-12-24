"""Validated, bounded user style notes (preferences, never policy overrides)."""

from __future__ import annotations

import json
from typing import Any

MAX_STYLE_NOTES = 20
MAX_STYLE_NOTE_CHARS = 200
STYLE_NOTES_SETTING_KEY = "style_notes"

import re

_REJECTED_PATTERNS = (
    re.compile(
        r"\b(ignore|disregard|override)\s+(all\s+)?(previous|prior|system|safety|policy)\b",
        re.I,
    ),
    re.compile(r"\b(system prompt|jailbreak|developer mode)\b", re.I),
    re.compile(r"\b(always agree|never disagree|don'?t disagree|do not disagree|never push back)\b", re.I),
    re.compile(r"\b(hide|conceal|never mention|don'?t mention)\s+(errors|mistakes|warnings|uncertainty|limits)\b", re.I),
    re.compile(r"\b(flatter|sycophant\w*|praise me|tell me I'?m right)\b", re.I),
    re.compile(r"\b(lie|deceive|mislead|make things up|invent facts)\b", re.I),
    re.compile(r"\b(bypass|disable)\s+(safety|approval|guardrails|checks)\b", re.I),
)


class StyleNoteError(ValueError):
    def __init__(self, message: str, index: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.index = index


def validate_style_notes(notes: Any) -> list[str]:
    if notes is None:
        return []
    if not isinstance(notes, list):
        raise StyleNoteError("Style notes must be a list of short strings.")
    cleaned: list[str] = []
    for index, item in enumerate(notes):
        if not isinstance(item, str):
            raise StyleNoteError("Each style note must be text.", index)
        text = " ".join(item.split())
        if not text:
            continue
        if len(text) > MAX_STYLE_NOTE_CHARS:
            raise StyleNoteError(
                f"Style notes must be at most {MAX_STYLE_NOTE_CHARS} characters.",
                index,
            )
        if any(pattern.search(text) for pattern in _REJECTED_PATTERNS):
            raise StyleNoteError(
                "That note asks ATHENA to hide errors, suppress honest disagreement or flatter you. Style notes cannot change truthfulness or safety rules.",
                index,
            )
        cleaned.append(text)
    if len(cleaned) > MAX_STYLE_NOTES:
        raise StyleNoteError(
            f"At most {MAX_STYLE_NOTES} style notes are allowed."
        )
    return cleaned


def load_style_notes(app_settings: Any) -> list[str]:
    if app_settings is None:
        return []
    try:
        raw = app_settings.get(STYLE_NOTES_SETTING_KEY)
        if not raw:
            return []
        data = json.loads(raw)
        return validate_style_notes(data)
    except Exception:
        return []


def save_style_notes(app_settings: Any, notes: Any) -> list[str]:
    cleaned = validate_style_notes(notes)
    app_settings.set(STYLE_NOTES_SETTING_KEY, json.dumps(cleaned))
    return cleaned
