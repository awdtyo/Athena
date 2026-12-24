"""Dependency-free token estimation and safe context shrinking helpers."""

from __future__ import annotations

import re
from typing import Any

_UNTRUSTED_BLOCK_RE = re.compile(
    r"(<<<UNTRUSTED SOURCE EXCERPT START>>>)(.*?)(<<<UNTRUSTED SOURCE EXCERPT END>>>)",
    re.DOTALL,
)


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def estimate_messages_tokens(messages: list[dict[str, Any]]) -> int:
    total = 0
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            total += estimate_tokens(content) + 4
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    total += estimate_tokens(part["text"]) + 4
        else:
            total += 4
    return total


def has_untrusted_blocks(messages: list[dict[str, Any]]) -> bool:
    return any(
        isinstance(message.get("content"), str)
        and bool(_UNTRUSTED_BLOCK_RE.search(message["content"]))
        for message in messages
    )


def shrink_messages_to_budget(
    messages: list[dict[str, Any]],
    max_input_tokens: int,
) -> list[dict[str, Any]]:
    """Shrink untrusted source blocks to fit a token budget.

    System messages, user questions and rules are always preserved. Only text
    inside explicit untrusted source delimiters is shortened.
    """
    if max_input_tokens <= 0:
        return [dict(message) for message in messages]
    current = estimate_messages_tokens(messages)
    if current <= max_input_tokens:
        return [dict(message) for message in messages]

    external_chars = 0
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            for match in _UNTRUSTED_BLOCK_RE.finditer(content):
                external_chars += len(match.group(2))
    if external_chars <= 0:
        return [dict(message) for message in messages]

    excess_tokens = current - max_input_tokens
    excess_chars = max(1, excess_tokens * 4)
    keep_chars = max(0, external_chars - excess_chars)
    if keep_chars <= 0:
        per_block_cap = 0
    else:
        block_count = 0
        for message in messages:
            content = message.get("content")
            if isinstance(content, str):
                block_count += len(_UNTRUSTED_BLOCK_RE.findall(content))
        per_block_cap = max(1, keep_chars // max(1, block_count))

    shrunk: list[dict[str, Any]] = []
    for message in messages:
        clone = dict(message)
        content = clone.get("content")
        if isinstance(content, str) and _UNTRUSTED_BLOCK_RE.search(content):
            def replace(match: re.Match[str]) -> str:
                body = match.group(2)
                if len(body) <= per_block_cap:
                    return match.group(0)
                trimmed = body[:per_block_cap].rstrip()
                return (
                    f"{match.group(1)}{trimmed}"
                    "...[trimmed to fit model context]"
                    f"{match.group(3)}"
                )

            clone["content"] = _UNTRUSTED_BLOCK_RE.sub(replace, content)
        shrunk.append(clone)
    return shrunk
