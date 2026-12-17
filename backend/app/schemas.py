"""Validated request schemas for the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=1024)


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)


class ConversationOverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_key: str | None = Field(default=None, max_length=120)


class MessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=100000)
    stream: bool = True
    task_category: str = Field(
        default="everyday_conversation", min_length=1, max_length=64
    )
    temporary_model_key: str | None = Field(default=None, max_length=120)


class ModeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["auto", "manual"]
    manual_model_key: str | None = Field(default=None, max_length=120)


class TaskRouteUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_keys: list[str] = Field(default_factory=list)


MemoryCategory = Literal[
    "user_fact",
    "user_preference",
    "project_goal",
    "episodic_summary",
    "active_context",
    "procedural_preference",
]
MemorySource = Literal[
    "user_explicit",
    "chat_explicit",
    "conversation_summary",
    "memory_correction",
]
MemoryStatus = Literal["active", "superseded"]


class MemoryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory
    content: str = Field(min_length=1, max_length=10000)
    source: MemorySource = "user_explicit"
    source_ref: str | None = Field(default=None, max_length=200)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    subject: str | None = Field(default=None, max_length=120)
    conversation_id: str | None = Field(default=None, max_length=120)


class MemoryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory | None = None
    content: str | None = Field(default=None, min_length=1, max_length=10000)
    source: MemorySource | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    subject: str | None = Field(default=None, max_length=120)
