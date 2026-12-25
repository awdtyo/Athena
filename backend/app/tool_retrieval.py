"""Deterministic per-turn shortlisting for chat tool schemas."""

from __future__ import annotations

import re
from typing import Any

from backend.app.routing_heuristics import wants_web_search

MAX_MODEL_TOOL_SCHEMAS = 64
DEFAULT_CHAT_TOOL_SHORTLIST = 6
WEB_TOOL_NAMES = ("web_search", "web_research", "read_webpage")
DRIVE_TOOL_NAMES = (
    "google_drive_search_files",
    "google_drive_outline",
    "google_drive_search",
    "google_drive_read_range",
    "google_drive_read_file",
)
UPLOAD_RESOLVER_TOOL_NAMES = ("list_uploaded_documents",)

_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_RESEARCH_INTENT_RE = re.compile(r"\bresearch\w*\b", re.IGNORECASE)
_DRIVE_INTENT_RE = re.compile(
    r"\b(drive|gdrive|google\s+docs?|google\s+sheets?|google\s+slides?|"
    r"colab|notebooks?|ipynb|jupyter)\b",
    re.IGNORECASE,
)
_UPLOAD_INTENT_RE = re.compile(
    r"(?:^|\s)@\S|\b(upload(?:ed|s)?|document library|upload library)\b",
    re.IGNORECASE,
)

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "get",
        "give",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "may",
        "me",
        "might",
        "mine",
        "must",
        "my",
        "of",
        "on",
        "or",
        "our",
        "please",
        "shall",
        "she",
        "should",
        "show",
        "some",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "today",
        "tomorrow",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)

_SYNONYMS: dict[str, str] = {}
for _canonical, _terms in {
    "reminder": ("remind", "reminder", "alarm"),
    "task": ("task", "todo", "due"),
    "calendar": ("calendar", "meeting", "event", "schedule"),
    "email": ("email", "gmail", "mail"),
    "file": ("file", "document", "attachment"),
    "drive": (
        "drive",
        "gdrive",
        "colab",
        "notebook",
        "notebooks",
        "ipynb",
        "jupyter",
    ),
    "memory": ("memory", "remember", "preference"),
    "web": ("search", "web", "internet", "online", "youtube", "link", "url"),
    "summarize": ("summarize", "summarise", "summary"),
    "briefing": ("briefing", "morning"),
}.items():
    for _term in _terms:
        _SYNONYMS[_term] = _canonical


def _has_web_intent(query: str) -> bool:
    return wants_web_search(query) or bool(_RESEARCH_INTENT_RE.search(query))


def _has_drive_intent(query: str) -> bool:
    return bool(_DRIVE_INTENT_RE.search(query))


def _has_upload_intent(query: str) -> bool:
    return bool(_UPLOAD_INTENT_RE.search(query))


def _stem(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if (
        len(token) > 3
        and token.endswith("s")
        and not token.endswith(("ss", "us", "is"))
    ):
        return token[:-1]
    return token


def _raw_tokens(text: str) -> list[str]:
    if not text:
        return []
    split = _CAMEL_RE.sub(" ", text)
    return [token for token in _SPLIT_RE.split(split.lower()) if token]


def _terms(text: str) -> set[str]:
    terms: set[str] = set()
    for raw in _raw_tokens(text):
        if len(raw) < 2:
            continue
        stemmed = _stem(raw)
        if stemmed in _STOPWORDS or raw in _STOPWORDS:
            continue
        terms.add(stemmed)
        synonym = _SYNONYMS.get(stemmed) or _SYNONYMS.get(raw)
        if synonym:
            terms.add(synonym)
    return terms


def _parameter_names(schema: Any) -> list[str]:
    names: list[str] = []
    if not isinstance(schema, dict):
        return names
    properties = schema.get("properties")
    if isinstance(properties, dict):
        for key, value in properties.items():
            if isinstance(key, str):
                names.append(key)
            names.extend(_parameter_names(value))
    items = schema.get("items")
    if isinstance(items, dict):
        names.extend(_parameter_names(items))
    for combiner in ("anyOf", "oneOf", "allOf"):
        variants = schema.get(combiner)
        if isinstance(variants, list):
            for variant in variants:
                names.extend(_parameter_names(variant))
    return names


def _tool_parts(tool: Any) -> tuple[str, set[str], set[str], set[str]]:
    function = tool.get("function") if isinstance(tool, dict) else None
    if not isinstance(function, dict):
        return "", set(), set(), set()
    name = function.get("name")
    name = name if isinstance(name, str) else ""
    description = function.get("description")
    description = description if isinstance(description, str) else ""
    parameter_text = " ".join(_parameter_names(function.get("parameters")))
    return (
        name,
        _terms(name),
        _terms(description),
        _terms(parameter_text),
    )


def select_chat_tools(
    tools: list[dict[str, Any]],
    query: str,
    *,
    max_tools: int = DEFAULT_CHAT_TOOL_SHORTLIST,
) -> list[dict[str, Any]]:
    """Select a deterministic small tool shortlist for one user query."""
    capped = tools[:MAX_MODEL_TOOL_SCHEMAS]
    query_text = (query or "").strip()
    if not tools or not query_text:
        return capped
    try:
        limit = int(max_tools)
    except (TypeError, ValueError):
        limit = DEFAULT_CHAT_TOOL_SHORTLIST
    if limit <= 0:
        return capped

    query_terms = _terms(query_text)
    if not query_terms:
        return capped

    scored: dict[str, tuple[int, str, dict[str, Any]]] = {}
    for tool in tools:
        name, name_terms, description_terms, parameter_terms = _tool_parts(tool)
        if not name:
            continue
        score = (
            3 * len(query_terms & name_terms)
            + len(query_terms & description_terms)
            + len(query_terms & parameter_terms)
        )
        scored[name] = (score, name, tool)

    ranked = sorted(scored.values(), key=lambda item: (-item[0], item[1]))
    positive = [item for item in ranked if item[0] > 0]
    drive_intent = _has_drive_intent(query_text)
    web_intent = _has_web_intent(query_text)
    upload_intent = _has_upload_intent(query_text)
    if not positive and not web_intent and not drive_intent and not upload_intent:
        return capped

    selected_names: set[str] = set()
    if drive_intent:
        available = {name: tool for name, (_, _, tool) in scored.items()}
        for drive_name in DRIVE_TOOL_NAMES:
            if len(selected_names) >= limit:
                break
            if drive_name in available:
                selected_names.add(drive_name)
    if web_intent:
        available = {name: tool for name, (_, _, tool) in scored.items()}
        for web_name in WEB_TOOL_NAMES:
            if len(selected_names) >= limit:
                break
            if web_name in available:
                selected_names.add(web_name)
    if upload_intent:
        available = {name: tool for name, (_, _, tool) in scored.items()}
        for upload_name in UPLOAD_RESOLVER_TOOL_NAMES:
            if len(selected_names) >= limit:
                break
            if upload_name in available:
                selected_names.add(upload_name)
    for _score, name, _tool in positive:
        if len(selected_names) >= limit:
            break
        selected_names.add(name)

    if not selected_names:
        return capped
    selected = [
        (score, name, tool)
        for score, name, tool in ranked
        if name in selected_names
    ]
    return [tool for _score, _name, tool in selected]
