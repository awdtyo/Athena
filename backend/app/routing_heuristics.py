"""Transparent, deterministic message routing heuristics (no extra model call)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re

_CODE_RE = re.compile(
    r"(```|`[^`]+`|\b(def|class|function|const|let|var|import|return|SELECT|"
    r"traceback|stack trace|regex|sql|python|javascript|typescript|react|"
    r"refactor|debug|compile|api endpoint|unit test)\b)",
    re.IGNORECASE,
)
_MATH_RE = re.compile(
    r"(\b(solve|prove|derive|equation|integral|derivative|theorem|probability|"
    r"calculate|step[- ]by[- ]step|reason through)\b|[=<>]\s*\d|\d+\s*[\+\-\*/^]\s*\d+)",
    re.IGNORECASE,
)
_WEB_SEARCH_PATTERN = (
    r"\b(search(?:es|ed|ing)?|google|googling|brows(?:e|es|ed|ing)|web|"
    r"internet|online|websites?|urls?|links?|youtube)\b"
)
_WEB_SEARCH_RE = re.compile(_WEB_SEARCH_PATTERN, re.IGNORECASE)
_RESEARCH_RE = re.compile(
    _WEB_SEARCH_PATTERN
    + r"|\b(research|compare|comparison|analy[sz]e|analysis|sources?|cite|"
    r"citation|latest|news|study|studies|evidence|survey|who is|what happened|"
    r"find information|look up|explain why)\b",
    re.IGNORECASE,
)
_TOOL_RE = re.compile(
    r"\b(remind|reminder|calendar|schedule|meeting|event|email|gmail|"
    r"drive|task|todo|due|appointment|send a message|create a note)\b",
    re.IGNORECASE,
)
_SUMMARY_RE = re.compile(
    r"\b(summarize|summarise|tl;?dr|key points|shorten|condense|brief me)\b",
    re.IGNORECASE,
)
# A bare trailing "Research:" (for example from an accidentally appended slash
# template) is a placeholder, not a research request.
_TRAILING_RESEARCH_MARKER_RE = re.compile(
    r"(?:^|\s)research:\s*$", re.IGNORECASE
)


@dataclass(frozen=True)
class RouteHint:
    task_category: str
    route_size: str
    reason: str
    signals: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["signals"] = list(self.signals)
        return data


def wants_web_search(content: str) -> bool:
    """Whether a message explicitly asks for web/search actions."""
    text = (content or "").strip()
    routing_text = _TRAILING_RESEARCH_MARKER_RE.sub("", text).strip()
    return bool(_WEB_SEARCH_RE.search(routing_text))


def analyze_message(content: str, *, attachments: int = 0) -> RouteHint:
    """Classify a message into an existing task category and size hint."""
    text = (content or "").strip()
    routing_text = _TRAILING_RESEARCH_MARKER_RE.sub("", text).strip()
    signals: list[str] = []
    if attachments > 0:
        signals.append("attachments")
    if _CODE_RE.search(routing_text):
        signals.append("code")
    if _MATH_RE.search(routing_text):
        signals.append("math_or_reasoning")
    if _RESEARCH_RE.search(routing_text):
        signals.append("research")
    if _TOOL_RE.search(routing_text):
        signals.append("tool_intent")
    if _SUMMARY_RE.search(routing_text):
        signals.append("summarization")
    if len(text) > 700:
        signals.append("long_message")

    if "code" in signals:
        return RouteHint("coding", "large", "Code or technical signals detected.", tuple(signals))
    if "math_or_reasoning" in signals:
        return RouteHint(
            "reasoning", "large", "Math or step-by-step reasoning signals detected.", tuple(signals)
        )
    if "research" in signals:
        return RouteHint(
            "research_analysis",
            "large",
            "Research or comparison signals detected.",
            tuple(signals),
        )
    if "tool_intent" in signals:
        return RouteHint(
            "tool_action_planning",
            "small",
            "Task, reminder or connected-tool intent detected.",
            tuple(signals),
        )
    if "summarization" in signals:
        size = "large" if "long_message" in signals else "small"
        return RouteHint(
            "summarization", size, "Summarization request detected.", tuple(signals)
        )
    if "attachments" in signals:
        return RouteHint(
            "reasoning",
            "large",
            "Attachments included; using a larger route.",
            tuple(signals),
        )
    if "long_message" in signals:
        return RouteHint(
            "reasoning",
            "large",
            "Long message; using a larger route.",
            tuple(signals),
        )
    return RouteHint(
        "everyday_conversation",
        "small",
        "Short conversational message; using the lightweight route.",
        tuple(signals),
    )


def resolve_task_category(requested: str, hint: RouteHint) -> tuple[str, str | None]:
    """Keep explicit task choices; auto-refine the default category."""
    if requested != "everyday_conversation":
        return requested, None
    if hint.task_category != "everyday_conversation":
        return hint.task_category, hint.reason
    return "everyday_conversation", hint.reason
