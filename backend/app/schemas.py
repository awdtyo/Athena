"""Validated request schemas for the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=1024)
    device_name: str | None = Field(default=None, max_length=80)


class DeviceRenameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_name: str = Field(min_length=1, max_length=80)


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)
    space_id: str | None = Field(default=None, max_length=128)


class ConversationSpaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space_id: str | None = Field(default=None, max_length=128)


class SpaceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    instructions: str = Field(default="", max_length=2000)


class SpaceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=80)
    instructions: str | None = Field(default=None, max_length=2000)


class CaptureSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gmail_enabled: bool | None = None
    drive_enabled: bool | None = None


class CapturePollRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["gmail", "drive"] | None = None


class InboxItemUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["new", "accepted", "dismissed"]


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
    tools_enabled: bool = True
    idempotency_key: str | None = Field(default=None, max_length=128)
    image_ids: list[str] = Field(default_factory=list, max_length=3)


class ModeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["auto", "manual"]
    manual_model_key: str | None = Field(default=None, max_length=120)


class TaskRouteUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_keys: list[str] = Field(default_factory=list)


class CustomProviderSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(min_length=1, max_length=2048)
    model_id: str = Field(min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=4096)
    label: str | None = Field(default=None, max_length=120)
    timeout_seconds: float = Field(default=30.0, ge=1, le=600)
    supports_tool_calling: bool = False


class CustomProviderFetchModelsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str | None = Field(default=None, max_length=4096)
    connection_id: str | None = Field(default=None, max_length=120)


class CustomProviderConnectionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str = Field(min_length=1, max_length=4096)


class CustomProviderConnectionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    base_url: str | None = Field(default=None, min_length=1, max_length=2048)
    api_key: str | None = Field(default=None, max_length=4096)


class CustomProviderModelsAddRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_ids: list[str] = Field(min_length=1, max_length=100)
    timeout_seconds: float = Field(default=30.0, ge=1, le=600)
    supports_tool_calling: bool = False


class CustomProviderModelUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=120)
    timeout_seconds: float | None = Field(default=None, ge=1, le=600)
    supports_tool_calling: bool | None = None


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
    "assistant_inferred",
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
    space_id: str | None = Field(default=None, max_length=128)


class MemoryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory | None = None
    content: str | None = Field(default=None, min_length=1, max_length=10000)
    source: MemorySource | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    subject: str | None = Field(default=None, max_length=120)
    space_id: str | None = Field(default=None, max_length=128)


TaskStatus = Literal["open", "in_progress", "done", "archived"]
TaskPriority = Literal["low", "medium", "high", "urgent"]
ReminderRecurrence = Literal["none", "daily", "weekly", "monthly"]
ReminderStatus = Literal["pending", "delivered", "cancelled"]


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    priority: TaskPriority = "medium"
    due_at: str | None = Field(default=None, max_length=64)


class TaskUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    priority: TaskPriority | None = None
    due_at: str | None = Field(default=None, max_length=64)
    status: TaskStatus | None = None


class ReminderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=2000)
    remind_at: str = Field(min_length=1, max_length=64)
    timezone: str | None = Field(default=None, max_length=64)
    recurrence: ReminderRecurrence = "none"
    task_id: str | None = Field(default=None, max_length=120)


class ResearchSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    max_results: int | None = Field(default=None, ge=1, le=10)
    site: str | None = Field(default=None, max_length=253)
    domains: list[str] | None = Field(default=None, max_length=5)
    freshness: Literal["day", "week", "month", "year"] | None = None
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    topic: Literal["general", "news"] | None = None
    language: str | None = Field(default=None, max_length=16)
    region: str | None = Field(default=None, max_length=2)


class ResearchReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)


class ResearchSynthesizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str | None = Field(default=None, max_length=2000)
    source_ids: list[str] = Field(min_length=1, max_length=10)


class ResearchAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    mode: Literal["quick", "standard", "deep"] | None = None
    site: str | None = Field(default=None, max_length=253)
    domains: list[str] | None = Field(default=None, max_length=5)
    freshness: Literal["day", "week", "month", "year"] | None = None
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    topic: Literal["general", "news"] | None = None
    language: str | None = Field(default=None, max_length=16)
    region: str | None = Field(default=None, max_length=2)
    links_only: bool = False


class FileProcessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    root_id: str = Field(min_length=1, max_length=64)
    relative_path: str = Field(min_length=1, max_length=1024)


class FileSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    document_ids: list[str] | None = Field(default=None, max_length=50)
    limit: int = Field(default=20, ge=1, le=100)


class FileUploadSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    document_ids: list[str] | None = Field(default=None, max_length=50)
    limit: int = Field(default=20, ge=1, le=100)


class FileAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1, max_length=120)
    operation: Literal["preview", "describe", "aggregate"] = "describe"
    table_index: int = Field(default=0, ge=0)
    column: str | None = Field(default=None, max_length=120)
    group_by: str | None = Field(default=None, max_length=120)
    function: Literal["count", "sum", "avg", "min", "max"] = "count"
    filter_column: str | None = Field(default=None, max_length=120)
    filter_value: str | int | float | None = None
    limit: int = Field(default=20, ge=1, le=100)


class FileSummarizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1, max_length=120)
    mode: Literal["local", "external"] = "local"
    focus: str | None = Field(default=None, max_length=500)
    confirm_external: bool = False
    max_sentences: int = Field(default=5, ge=1, le=20)


class FileDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1, max_length=120)
    confirm: bool = False


class ToolExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=100)
    arguments: dict[str, object] = Field(default_factory=dict)


class ToolApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=100)
    arguments: dict[str, object] = Field(default_factory=dict)


GoogleServiceName = Literal["gmail", "calendar", "classroom", "drive", "tasks"]


class GoogleConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: GoogleServiceName
    granted: bool


class GoogleCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: GoogleServiceName


class SystemRestartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str = Field(min_length=1, max_length=128)
    confirm: bool = False



class DraftUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(default="", max_length=100000)


class UiStateUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    last_conversation_id: str | None = Field(default=None, max_length=128)
    scroll_offsets: dict[str, int] = Field(default_factory=dict)
    active_space_id: str | None = Field(default=None, max_length=128)


class PreferencesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_view: Literal["today", "chat"]
    compact_mode: StrictBool


class ProviderTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_key: str = Field(min_length=1, max_length=120)


class PushSubscriptionKeys(BaseModel):
    model_config = ConfigDict(extra="forbid")

    p256dh: str = Field(min_length=1, max_length=256)
    auth: str = Field(min_length=1, max_length=128)


class PushSubscriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    endpoint: str = Field(min_length=1, max_length=2048)
    expiration_time: float | None = Field(default=None, ge=0, le=10**16)
    keys: PushSubscriptionKeys
    label: str | None = Field(default=None, max_length=80)
