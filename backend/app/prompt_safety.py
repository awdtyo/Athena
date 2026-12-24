"""Helpers for keeping untrusted external content fenced away from rules."""

from __future__ import annotations

import re
from typing import Any

# Wrapper markers used by research synthesis, the research pipeline, external
# document summarization and context shrinking (token_budget.py).
_UNTRUSTED_DELIMITER_RE = re.compile(
    r"<<<\s*UNTRUSTED\s+(?:SOURCE|DOCUMENT)\s+EXCERPT\s+(?:START|END)\s*>>>",
    re.IGNORECASE,
)


def escape_untrusted_delimiters(value: Any) -> str:
    """Neutralize sentinel wrappers found inside untrusted external content.

    External pages, snippets, documents and titles can contain text that looks
    like our ``<<<UNTRUSTED ... EXCERPT END>>>`` markers. Escaping the angle
    brackets keeps the real wrapper unambiguous so the model cannot be shown a
    fake end-of-data boundary.
    """
    text = "" if value is None else str(value)
    return _UNTRUSTED_DELIMITER_RE.sub(
        lambda match: match.group(0).replace("<", "‹").replace(">", "›"),
        text,
    )
