"""Validated chat tool policy loaded from config/tool_policy.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)


class ToolPolicyError(ValueError):
    """Raised when the tool policy file is missing, malformed or unsafe."""


class ToolPolicyLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_tool_calls_per_turn: int = Field(default=6, ge=1, le=20)
    max_model_round_trips_per_turn: int = Field(default=5, ge=1, le=20)
    max_web_searches_per_turn: int = Field(default=3, ge=1, le=10)
    max_web_searches_per_day: int = Field(default=20, ge=1, le=500)
    per_tool_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    turn_timeout_seconds: float = Field(default=90.0, gt=0, le=600)
    max_tool_result_chars: int = Field(default=8000, ge=500, le=100000)
    tool_result_char_limits: dict[str, int] = Field(default_factory=dict)

    @field_validator("tool_result_char_limits", mode="before")
    @classmethod
    def _clean_tool_result_char_limits(
        cls, value: Any, info: ValidationInfo
    ) -> dict[str, int]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("tool_result_char_limits must be a mapping")
        max_chars = info.data.get("max_tool_result_chars", 8000)
        if not isinstance(max_chars, int) or isinstance(max_chars, bool):
            max_chars = 8000
        cleaned: dict[str, int] = {}
        for key, limit in value.items():
            if not isinstance(key, str) or not key.strip():
                raise ValueError(
                    "tool_result_char_limits keys must be non-empty tool names"
                )
            if isinstance(limit, bool) or not isinstance(limit, int):
                raise ValueError(
                    "tool_result_char_limits values must be integers"
                )
            if limit < 200 or limit > max_chars:
                raise ValueError(
                    "tool_result_char_limits values must be between 200 and "
                    "max_tool_result_chars"
                )
            cleaned[key.strip()] = limit
        return cleaned


class ToolPolicyDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(default=1, ge=1, le=1)
    auto_approve: list[str] = Field(default_factory=list)
    limits: ToolPolicyLimits = Field(default_factory=ToolPolicyLimits)

    @field_validator("auto_approve")
    @classmethod
    def _clean_auto_approve(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("auto_approve entries must be non-empty tool names")
            name = item.strip()
            if name not in cleaned:
                cleaned.append(name)
        return cleaned


@dataclass(frozen=True)
class ToolPolicy:
    version: int
    auto_approve: frozenset[str]
    limits: ToolPolicyLimits

    def auto_approves(self, tool_name: str) -> bool:
        return tool_name in self.auto_approve

    def public_dict(
        self,
        *,
        chat_tools_enabled: bool,
        voice_chat_tools_enabled: bool,
        timezone: str,
    ) -> dict[str, Any]:
        return {
            "version": self.version,
            "chat_tools_enabled": bool(chat_tools_enabled),
            "voice_chat_tools_enabled": bool(voice_chat_tools_enabled),
            "auto_approve": sorted(self.auto_approve),
            "read_webpage_auto_approve_scope": [
                "same_turn_web_search",
                "user_message",
            ],
            "limits": self.limits.model_dump(),
            "timezone": timezone,
        }


_NON_AUTO_APPROVABLE_TOKENS = frozenset({"delete", "cancel", "send"})
_NON_AUTO_APPROVABLE_NAMES = frozenset({"summarize_document_external"})

# Progressive trust is narrower than YAML auto-approval: it applies only to
# local, non-destructive approval-tier tools and never to outbound/quota tools.
_TRUST_INELIGIBLE_NAMES = frozenset(
    {
        "summarize_document_external",
        "web_search",
        "read_webpage",
        "web_research",
    }
)


def is_trust_eligible(spec: Any) -> bool:
    """Return True when a tool may be offered a user-granted trust rule."""
    if getattr(spec, "tier", None) != "approval":
        return False
    if getattr(spec, "service", None) is not None:
        return False
    if getattr(spec, "feature", None) is not None:
        return False
    name = str(getattr(spec, "name", ""))
    if not name or name in _TRUST_INELIGIBLE_NAMES:
        return False
    tokens = set(name.split("_"))
    if tokens & _NON_AUTO_APPROVABLE_TOKENS:
        return False
    return True


def _validate_against_registry(
    policy: ToolPolicy, registry: Any
) -> ToolPolicy:
    for name in sorted(policy.auto_approve):
        definition = registry.raw_definition(name)
        if definition is None:
            raise ToolPolicyError(f"auto_approve references unknown tool: {name}")
        spec = definition.spec
        if spec.tier == "blocked":
            raise ToolPolicyError(f"blocked tool cannot be auto-approved: {name}")
        if spec.tier != "approval":
            raise ToolPolicyError(
                f"only approval-tier tools may be auto-approved: {name}"
            )
        tokens = set(str(name).split("_"))
        if tokens & _NON_AUTO_APPROVABLE_TOKENS:
            raise ToolPolicyError(
                f"delete, cancel and send tools cannot be auto-approved: {name}"
            )
        if name in _NON_AUTO_APPROVABLE_NAMES:
            raise ToolPolicyError(
                f"external data-sharing tool cannot be auto-approved: {name}"
            )
        if getattr(spec, "service", None) is not None or getattr(
            spec, "feature", None
        ) is not None:
            raise ToolPolicyError(
                f"Google write tools cannot be auto-approved: {name}"
            )
    return policy


def load_tool_policy(
    path: Path, *, registry: Any | None = None
) -> ToolPolicy:
    """Load and validate the policy file; unsafe entries fail loudly."""
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ToolPolicyError("tool policy file could not be read") from exc
    try:
        parsed = yaml.safe_load(raw_text)
    except yaml.YAMLError as exc:
        raise ToolPolicyError("tool policy file is not valid YAML") from exc
    if parsed is None:
        parsed = {}
    try:
        document = ToolPolicyDocument.model_validate(parsed)
    except ValidationError as exc:
        raise ToolPolicyError("tool policy file failed validation") from exc
    policy = ToolPolicy(
        version=document.version,
        auto_approve=frozenset(document.auto_approve),
        limits=document.limits,
    )
    if registry is not None:
        _validate_against_registry(policy, registry)
    return policy


def default_tool_policy() -> ToolPolicy:
    """Return the built-in policy used only when tests construct no file path."""
    return ToolPolicy(
        version=1,
        auto_approve=frozenset({"web_search", "read_webpage", "web_research"}),
        limits=ToolPolicyLimits(),
    )
