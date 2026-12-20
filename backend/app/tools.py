"""Validated assistant tool registry and exact-argument approval workflow."""

from __future__ import annotations

import inspect
import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from backend.app.errors import APIError
from backend.app.files import (
    DocumentNotFoundError,
    FileRootNotFoundError,
    FileRootUnavailableError,
    FileService,
    FileServiceError,
    FileValidationError,
    LocalFileNotFoundError,
)
from backend.app.file_parsers import DocumentParseError
from backend.app.productivity import (
    ProductivityNotFoundError,
    ProductivityRuleError,
    ProductivityService,
    ProductivityValidationError,
)
from backend.app.research import (
    ResearchError,
    ResearchNotFoundError,
    ResearchService,
    ResearchSourceNotReadError,
    ResearchSynthesisError,
    ResearchValidationError,
)
from backend.app.search import SearchError
from backend.app.tools_repository import (
    APPROVAL_STATUSES,
    ToolApprovalsRepository,
    canonical_arguments,
)
from backend.app.web_research import FetchError

logger = logging.getLogger("athena")

MAX_MODEL_TOOL_SCHEMAS = 64
_APPROVAL_STATUS_SET = set(APPROVAL_STATUSES)


class ToolError(Exception):
    """Base class for safe tool execution/approval errors."""

    code = "tool_error"
    status_code = 400
    public_message = "The tool request failed."

    def __init__(self, message: str | None = None) -> None:
        self.public_message = message or self.public_message
        super().__init__(self.public_message)


class ToolNotFoundError(ToolError):
    code = "tool_not_found"
    status_code = 404
    public_message = "Tool not found."


class ToolValidationError(ToolError):
    code = "invalid_tool_arguments"
    status_code = 422
    public_message = "Tool arguments are invalid."


class ToolBlockedError(ToolError):
    code = "tool_blocked"
    status_code = 403
    public_message = "This tool is blocked and cannot be executed."


class ToolApprovalRequiredError(ToolError):
    code = "tool_approval_required"
    status_code = 409
    public_message = (
        "This tool requires explicit approval before it can be executed."
    )


class ToolApprovalNotFoundError(ToolError):
    code = "tool_approval_not_found"
    status_code = 404
    public_message = "Tool approval request not found."


class ToolApprovalStateError(ToolError):
    code = "tool_approval_invalid_state"
    status_code = 409
    public_message = "This approval request cannot perform that action."


class ToolApprovalExpiredError(ToolError):
    code = "tool_approval_expired"
    status_code = 410
    public_message = "This approval request has expired."


class ToolApprovalAlreadyUsedError(ToolError):
    code = "tool_approval_already_used"
    status_code = 409
    public_message = "This approval request has already been used."


class ToolApprovalMismatchError(ToolError):
    code = "tool_approval_mismatch"
    status_code = 409
    public_message = (
        "The tool call does not exactly match the approved action."
    )


class ToolExecutionError(ToolError):
    code = "tool_execution_failed"
    status_code = 502
    public_message = "The tool failed."


class ToolTargetNotFoundError(ToolError):
    code = "tool_target_not_found"
    status_code = 404
    public_message = "The requested local record or file was not found."


@dataclass(frozen=True)
class ToolContext:
    productivity: ProductivityService
    research: ResearchService
    files: FileService
    settings: Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    tier: str
    parameters: dict[str, Any]
    handler: Callable[..., Any] | None = None
    summarizer: Callable[[ToolContext, dict[str, Any]], str] | None = None


@dataclass(frozen=True)
class ToolDefinition:
    spec: ToolSpec
    handler: Callable[..., Any]


def _short(value: str, limit: int = 120) -> str:
    compact = " ".join(str(value).split())
    if len(compact) <= limit:
        return compact
    return compact[:limit].rstrip() + "..."


def _schema_object(
    properties: dict[str, Any], required: list[str] | None = None
) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def _string(
    *,
    max_length: int = 500,
    min_length: int = 1,
    enum: list[str] | None = None,
) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "string",
        "minLength": min_length,
        "maxLength": max_length,
    }
    if enum:
        schema["enum"] = enum
    return schema


def _integer(*, minimum: int = 0, maximum: int = 1000) -> dict[str, Any]:
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


# ---------------------------------------------------------------------------
# Plain typed tool functions with docstrings and explicit argument validation.
# ---------------------------------------------------------------------------


def tool_list_tasks(
    context: ToolContext,
    *,
    status: str | None = None,
    priority: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """List local ATHENA tasks with optional status, priority and text filters."""
    tasks, total = context.productivity.list_tasks(
        query=query,
        status=status,
        priority=priority,
        limit=limit,
        offset=offset,
    )
    return {"tasks": tasks, "total": total}


def tool_get_task(context: ToolContext, *, task_id: str) -> dict[str, Any]:
    """Read one local ATHENA task by identifier."""
    if not isinstance(task_id, str) or not task_id.strip():
        raise ProductivityValidationError("task_id must be a non-empty string.")
    return {"task": context.productivity.get_task(task_id.strip())}


def tool_list_reminders(
    context: ToolContext,
    *,
    status: str | None = None,
    upcoming_before: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """List local reminders, optionally filtered by status or time window."""
    reminders, total = context.productivity.list_reminders(
        status=status,
        upcoming_before=upcoming_before,
        limit=limit,
        offset=offset,
    )
    return {"reminders": reminders, "total": total}


def tool_get_briefing(
    context: ToolContext,
    *,
    briefing_type: str,
    timezone: str | None = None,
) -> dict[str, Any]:
    """Build a daily or weekly briefing from local tasks and reminders."""
    if briefing_type not in {"daily", "weekly"}:
        raise ProductivityValidationError("Unknown briefing type.")
    return {
        "briefing": context.productivity.briefing(
            briefing_type, timezone_name=timezone
        )
    }


def tool_list_file_roots(context: ToolContext) -> dict[str, Any]:
    """List approved file roots as opaque identifiers and relative metadata."""
    return context.files.list_roots()


def tool_list_files(
    context: ToolContext,
    *,
    root_id: str,
    relative_path: str = "",
    limit: int = 200,
) -> dict[str, Any]:
    """List files and folders inside an approved root using relative paths."""
    return context.files.list_files(
        root_id, relative_path, limit=limit
    )


def tool_list_processed_documents(
    context: ToolContext,
    *,
    root_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """List metadata for locally processed documents (no document contents)."""
    documents, total = context.files.list_documents(
        root_id=root_id, limit=limit, offset=offset
    )
    return {"documents": documents, "total": total}


def tool_research_status(context: ToolContext) -> dict[str, Any]:
    """Report search provider readiness, privacy notes and source counts."""
    return context.research.status()


def tool_create_task(
    context: ToolContext,
    *,
    title: str,
    description: str = "",
    priority: str = "medium",
    due_at: str | None = None,
) -> dict[str, Any]:
    """Create a local task; requires explicit approval before execution."""
    task = context.productivity.create_task(
        title=title,
        description=description,
        priority=priority,
        due_at=due_at,
        source="assistant_tool",
    )
    return {"task": task}


def tool_create_reminder(
    context: ToolContext,
    *,
    title: str,
    note: str = "",
    remind_at: str,
    timezone: str | None = None,
    recurrence: str = "none",
    task_id: str | None = None,
) -> dict[str, Any]:
    """Create a timezone-aware reminder; requires explicit approval."""
    reminder = context.productivity.create_reminder(
        title=title,
        note=note,
        remind_at=remind_at,
        timezone_name=timezone,
        recurrence=recurrence,
        task_id=task_id,
        source="assistant_tool",
    )
    return {"reminder": reminder}


def tool_cancel_reminder(
    context: ToolContext, *, reminder_id: str
) -> dict[str, Any]:
    """Cancel a pending reminder; requires explicit approval."""
    if not isinstance(reminder_id, str) or not reminder_id.strip():
        raise ProductivityValidationError("reminder_id must be a non-empty string.")
    return {
        "reminder": context.productivity.cancel_reminder(reminder_id.strip())
    }


async def tool_web_search(
    context: ToolContext,
    *,
    query: str,
    max_results: int | None = None,
) -> dict[str, Any]:
    """Search the web via the configured provider; requires explicit approval."""
    return await context.research.search(
        query, max_results=max_results, source="assistant_tool"
    )


async def tool_read_webpage(
    context: ToolContext, *, url: str
) -> dict[str, Any]:
    """Fetch and extract a public webpage; requires explicit approval."""
    return await context.research.read(url)


async def tool_summarize_document_external(
    context: ToolContext,
    *,
    document_id: str,
    focus: str | None = None,
) -> dict[str, Any]:
    """Send a bounded processed-document excerpt to the LLM; requires approval."""
    return await context.files.summarize_document(
        document_id,
        mode="external",
        focus=focus,
        confirm_external=True,
    )


def tool_delete_processed_document(
    context: ToolContext, *, document_id: str
) -> dict[str, Any]:
    """Delete a processed document record only; requires explicit approval."""
    return context.files.delete_document(document_id, confirm=True)


# ---------------------------------------------------------------------------
# Summarizers for approval records (safe, concise previews of the exact action)
# ---------------------------------------------------------------------------


def _summary_create_task(context: ToolContext, args: dict[str, Any]) -> str:
    priority = args.get("priority") or "medium"
    due = args.get("due_at")
    due_part = f", due {due}" if due else ""
    return (
        f"Create local task '{_short(str(args.get('title', '')), 120)}' "
        f"(priority {priority}{due_part})."
    )


def _summary_create_reminder(context: ToolContext, args: dict[str, Any]) -> str:
    recurrence = args.get("recurrence") or "none"
    timezone_name = args.get("timezone") or context.settings.timezone
    return (
        f"Create reminder '{_short(str(args.get('title', '')), 120)}' at "
        f"{args.get('remind_at')} ({timezone_name}, recurrence {recurrence})."
    )


def _summary_cancel_reminder(context: ToolContext, args: dict[str, Any]) -> str:
    return f"Cancel pending reminder {args.get('reminder_id')}."


def _summary_web_search(context: ToolContext, args: dict[str, Any]) -> str:
    provider = context.research.provider
    return (
        f"Send a web search query to {provider.name}: "
        f"\"{_short(str(args.get('query', '')), 160)}\". "
        "This sends the query off this device to the search provider."
    )


def _summary_read_webpage(context: ToolContext, args: dict[str, Any]) -> str:
    return (
        f"Fetch and extract the public webpage at "
        f"{_short(str(args.get('url', '')), 200)}. "
        "This sends a request from this device to that website."
    )


def _summary_summarize_document(
    context: ToolContext, args: dict[str, Any]
) -> str:
    document_id = str(args.get("document_id", "")).strip()
    document = context.files.get_document(document_id)
    limit = context.settings.file_external_summary_max_chars
    sent = min(int(document["char_count"]), limit)
    truncated = int(document["char_count"]) > limit
    return (
        f"Send up to {sent} characters"
        + (" (truncated)" if truncated else "")
        + f" of processed document '{_short(document['display_name'], 100)}' "
        "to the configured LLM provider for summarization. "
        "This shares local document content with that provider."
    )


def _summary_delete_processed_document(
    context: ToolContext, args: dict[str, Any]
) -> str:
    document_id = str(args.get("document_id", "")).strip()
    document = context.files.get_document(document_id)
    return (
        f"Delete processed document record '{_short(document['display_name'], 100)}' "
        f"({document_id}). The original local file will not be changed."
    )


class ToolRegistry:
    """Registry that enforces tiers and validates untrusted tool arguments."""

    def __init__(self, context: ToolContext) -> None:
        self.context = context
        self._tools: dict[str, ToolDefinition] = {}
        self._register_defaults()

    def _register(
        self,
        spec: ToolSpec,
        handler: Callable[..., Any] | None = None,
    ) -> None:
        if spec.name in self._tools:
            raise ValueError(f"duplicate tool: {spec.name}")
        resolved = handler if handler is not None else spec.handler
        if spec.tier == "blocked":
            self._tools[spec.name] = ToolDefinition(
                spec=spec, handler=_blocked_handler
            )
            return
        if resolved is None:
            raise ValueError(f"tool {spec.name} requires a handler")
        self._tools[spec.name] = ToolDefinition(spec=spec, handler=resolved)

    def _register_defaults(self) -> None:
        self._register(
            ToolSpec(
                name="list_tasks",
                description=(
                    "List local ATHENA tasks with optional status, priority, "
                    "search text and pagination."
                ),
                tier="free",
                parameters=_schema_object(
                    {
                        "status": _string(
                            max_length=20,
                            enum=[
                                "open",
                                "in_progress",
                                "done",
                                "archived",
                            ],
                        ),
                        "priority": _string(
                            max_length=20,
                            enum=["low", "medium", "high", "urgent"],
                        ),
                        "query": _string(max_length=200),
                        "limit": _integer(minimum=1, maximum=100),
                        "offset": _integer(minimum=0, maximum=100000),
                    }
                ),
                handler=tool_list_tasks,
            ),
        )
        self._register(
            ToolSpec(
                name="get_task",
                description="Read one local ATHENA task by its identifier.",
                tier="free",
                parameters=_schema_object(
                    {"task_id": _string(max_length=120)},
                    required=["task_id"],
                ),
                handler=tool_get_task,
            ),
        )
        self._register(
            ToolSpec(
                name="list_reminders",
                description=(
                    "List local reminders, optionally filtered by status or "
                    "an upcoming time window."
                ),
                tier="free",
                parameters=_schema_object(
                    {
                        "status": _string(
                            max_length=20,
                            enum=["pending", "delivered", "cancelled"],
                        ),
                        "upcoming_before": _string(max_length=64),
                        "limit": _integer(minimum=1, maximum=200),
                        "offset": _integer(minimum=0, maximum=100000),
                    }
                ),
                handler=tool_list_reminders,
            ),
        )
        self._register(
            ToolSpec(
                name="get_briefing",
                description=(
                    "Build a local daily or weekly briefing of tasks and "
                    "reminders for the user's timezone."
                ),
                tier="free",
                parameters=_schema_object(
                    {
                        "briefing_type": _string(
                            max_length=10, enum=["daily", "weekly"]
                        ),
                        "timezone": _string(max_length=64),
                    },
                    required=["briefing_type"],
                ),
                handler=tool_get_briefing,
            ),
        )
        self._register(
            ToolSpec(
                name="list_file_roots",
                description=(
                    "List approved file roots as opaque identifiers without "
                    "filesystem paths."
                ),
                tier="free",
                parameters=_schema_object({}),
                handler=tool_list_file_roots,
            ),
        )
        self._register(
            ToolSpec(
                name="list_files",
                description=(
                    "List files and folders inside an approved file root using "
                    "root-relative paths."
                ),
                tier="free",
                parameters=_schema_object(
                    {
                        "root_id": _string(max_length=64),
                        "relative_path": _string(max_length=1024, min_length=0),
                        "limit": _integer(minimum=1, maximum=500),
                    },
                    required=["root_id"],
                ),
                handler=tool_list_files,
            ),
        )
        self._register(
            ToolSpec(
                name="list_processed_documents",
                description=(
                    "List metadata for locally processed documents without "
                    "returning document text."
                ),
                tier="free",
                parameters=_schema_object(
                    {
                        "root_id": _string(max_length=64),
                        "limit": _integer(minimum=1, maximum=100),
                        "offset": _integer(minimum=0, maximum=100000),
                    }
                ),
                handler=tool_list_processed_documents,
            ),
        )
        self._register(
            ToolSpec(
                name="research_status",
                description=(
                    "Report web research provider readiness, privacy notes and "
                    "stored source counts."
                ),
                tier="free",
                parameters=_schema_object({}),
                handler=tool_research_status,
            ),
        )
        self._register(
            ToolSpec(
                name="create_task",
                description=(
                    "Create a local task. Requires explicit approval of the "
                    "exact arguments."
                ),
                tier="approval",
                parameters=_schema_object(
                    {
                        "title": _string(max_length=200),
                        "description": _string(max_length=4000, min_length=0),
                        "priority": _string(
                            max_length=20,
                            enum=["low", "medium", "high", "urgent"],
                        ),
                        "due_at": _string(max_length=64),
                    },
                    required=["title"],
                ),
                handler=tool_create_task,
                summarizer=_summary_create_task,
            ),
        )
        self._register(
            ToolSpec(
                name="create_reminder",
                description=(
                    "Create a timezone-aware reminder. Requires explicit "
                    "approval of the exact arguments."
                ),
                tier="approval",
                parameters=_schema_object(
                    {
                        "title": _string(max_length=200),
                        "note": _string(max_length=2000, min_length=0),
                        "remind_at": _string(max_length=64),
                        "timezone": _string(max_length=64),
                        "recurrence": _string(
                            max_length=20,
                            enum=["none", "daily", "weekly", "monthly"],
                        ),
                        "task_id": _string(max_length=120),
                    },
                    required=["title", "remind_at"],
                ),
                handler=tool_create_reminder,
                summarizer=_summary_create_reminder,
            ),
        )
        self._register(
            ToolSpec(
                name="cancel_reminder",
                description=(
                    "Cancel a pending reminder. Requires explicit approval of "
                    "the exact reminder identifier."
                ),
                tier="approval",
                parameters=_schema_object(
                    {"reminder_id": _string(max_length=120)},
                    required=["reminder_id"],
                ),
                handler=tool_cancel_reminder,
                summarizer=_summary_cancel_reminder,
            ),
        )
        self._register(
            ToolSpec(
                name="web_search",
                description=(
                    "Send a web search query to the configured search provider. "
                    "Requires explicit approval because the query leaves the "
                    "device."
                ),
                tier="approval",
                parameters=_schema_object(
                    {
                        "query": _string(max_length=500),
                        "max_results": _integer(minimum=1, maximum=10),
                    },
                    required=["query"],
                ),
                handler=tool_web_search,
                summarizer=_summary_web_search,
            ),
        )
        self._register(
            ToolSpec(
                name="read_webpage",
                description=(
                    "Fetch and extract readable text from a public webpage. "
                    "Requires explicit approval because it contacts a website."
                ),
                tier="approval",
                parameters=_schema_object(
                    {"url": _string(max_length=2048)},
                    required=["url"],
                ),
                handler=tool_read_webpage,
                summarizer=_summary_read_webpage,
            ),
        )
        self._register(
            ToolSpec(
                name="summarize_document_external",
                description=(
                    "Send a bounded excerpt of a processed local document to "
                    "the configured LLM provider. Requires explicit approval "
                    "before local document content leaves the device."
                ),
                tier="approval",
                parameters=_schema_object(
                    {
                        "document_id": _string(max_length=120),
                        "focus": _string(max_length=500, min_length=0),
                    },
                    required=["document_id"],
                ),
                handler=tool_summarize_document_external,
                summarizer=_summary_summarize_document,
            ),
        )
        self._register(
            ToolSpec(
                name="delete_processed_document",
                description=(
                    "Delete a processed document record and its extracted copy. "
                    "The original local file is untouched. Requires explicit "
                    "approval."
                ),
                tier="approval",
                parameters=_schema_object(
                    {"document_id": _string(max_length=120)},
                    required=["document_id"],
                ),
                handler=tool_delete_processed_document,
                summarizer=_summary_delete_processed_document,
            ),
        )
        self._register(
            ToolSpec(
                name="shell_command",
                description=(
                    "Blocked placeholder: arbitrary shell command execution is "
                    "never available."
                ),
                tier="blocked",
                parameters=_schema_object(
                    {"command": _string(max_length=2000)},
                    required=["command"],
                ),
            ),
            None,
        )
        self._register(
            ToolSpec(
                name="unrestricted_browser",
                description=(
                    "Blocked placeholder: unrestricted browser automation is "
                    "never available."
                ),
                tier="blocked",
                parameters=_schema_object(
                    {"action": _string(max_length=2000)},
                    required=["action"],
                ),
            ),
            None,
        )

    def get(self, name: Any) -> ToolDefinition:
        if not isinstance(name, str) or not name.strip():
            raise ToolNotFoundError()
        definition = self._tools.get(name.strip())
        if definition is None:
            raise ToolNotFoundError()
        return definition

    def catalog(self) -> dict[str, Any]:
        tools: list[dict[str, Any]] = []
        model_tools: list[dict[str, Any]] = []
        for definition in self._tools.values():
            spec = definition.spec
            exposed = spec.tier == "free"
            tools.append(
                {
                    "name": spec.name,
                    "description": spec.description,
                    "tier": spec.tier,
                    "parameters": spec.parameters,
                    "requires_approval": spec.tier == "approval",
                    "blocked": spec.tier == "blocked",
                    "exposed_to_model": exposed,
                }
            )
            if exposed and len(model_tools) < MAX_MODEL_TOOL_SCHEMAS:
                model_tools.append(
                    {
                        "name": spec.name,
                        "description": spec.description,
                        "parameters": spec.parameters,
                    }
                )
        return {
            "tools": tools,
            "model_tools": model_tools,
            "policy": {
                "free_tools_exposed_to_model": True,
                "approval_tools_require_exact_arguments": True,
                "blocked_tools_never_execute": True,
                "max_model_tool_schemas": MAX_MODEL_TOOL_SCHEMAS,
            },
        }

    @staticmethod
    def validate_arguments(spec: ToolSpec, arguments: Any) -> dict[str, Any]:
        return _validate_object(arguments, spec.parameters)

    def _approval_check(
        self,
        spec: ToolSpec,
        arguments: dict[str, Any],
        approval: dict[str, Any] | None,
    ) -> None:
        if spec.tier == "blocked":
            raise ToolBlockedError()
        if spec.tier == "approval":
            if approval is None:
                raise ToolApprovalRequiredError()
            if approval.get("tool_name") != spec.name:
                raise ToolApprovalMismatchError(
                    "The approval was granted for a different tool."
                )
            if approval.get("status") != "approved":
                raise ToolApprovalStateError(
                    "The approval request is not in an approved state."
                )
            if approval.get("executed_at") is not None:
                raise ToolApprovalAlreadyUsedError()
            expires_at = approval.get("expires_at")
            if not isinstance(expires_at, str):
                raise ToolApprovalStateError(
                    "The approval request has no valid expiry."
                )
            try:
                expires = datetime.fromisoformat(
                    expires_at.replace("Z", "+00:00")
                )
            except ValueError as exc:
                raise ToolApprovalStateError(
                    "The approval request has no valid expiry."
                ) from exc
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if expires <= datetime.now(timezone.utc):
                raise ToolApprovalExpiredError()
            if canonical_arguments(arguments) != approval.get(
                "arguments_json"
            ):
                raise ToolApprovalMismatchError(
                    "The tool arguments do not exactly match the approved action."
                )
        elif spec.tier != "free":
            raise ToolValidationError("Unknown tool tier.")

    async def execute(
        self,
        name: Any,
        arguments: Any,
        *,
        approval: dict[str, Any] | None = None,
    ) -> Any:
        definition = self.get(name)
        spec = definition.spec
        if spec.tier == "blocked":
            raise ToolBlockedError()
        validated = self.validate_arguments(spec, arguments)
        self._approval_check(spec, validated, approval)
        return await _invoke_tool(definition.handler, self.context, validated)


def _blocked_handler(*_args: Any, **_kwargs: Any) -> Any:
    raise ToolBlockedError()


async def _invoke_tool(
    handler: Callable[..., Any],
    context: ToolContext,
    validated: dict[str, Any],
) -> Any:
    try:
        result = handler(context, **validated)
        if inspect.isawaitable(result):
            result = await result
        return result
    except ToolError:
        raise
    except APIError as exc:
        mapped = ToolExecutionError(exc.message)
        mapped.code = exc.code
        mapped.status_code = exc.status_code
        raise mapped from exc
    except (
        ProductivityValidationError,
        ProductivityRuleError,
        ResearchValidationError,
        ResearchSourceNotReadError,
    ) as exc:
        raise ToolExecutionError(str(exc)) from exc
    except (
        ProductivityNotFoundError,
        ResearchNotFoundError,
        DocumentNotFoundError,
        FileRootNotFoundError,
        LocalFileNotFoundError,
    ) as exc:
        raise ToolTargetNotFoundError() from exc
    except FileRootUnavailableError as exc:
        raise ToolExecutionError(
            "The approved file root is not available."
        ) from exc
    except FileServiceError as exc:
        mapped = ToolExecutionError(exc.public_message)
        mapped.code = exc.code
        mapped.status_code = exc.status_code
        raise mapped from exc
    except DocumentParseError as exc:
        mapped = ToolExecutionError(exc.public_message)
        mapped.code = exc.code
        mapped.status_code = exc.status_code
        raise mapped from exc
    except ResearchSynthesisError as exc:
        mapped = ToolExecutionError(str(exc))
        mapped.code = "research_synthesis_failed"
        mapped.status_code = 502
        raise mapped from exc
    except (SearchError, FetchError) as exc:
        mapped = ToolExecutionError(exc.public_message)
        mapped.code = exc.code
        mapped.status_code = getattr(exc, "status_code", 502)
        raise mapped from exc
    except ResearchError as exc:
        raise ToolExecutionError(str(exc)) from exc
    except Exception as exc:
        logger.error(
            "tool_unexpected_failure",
            extra={"fields": {"error_type": type(exc).__name__}},
        )
        raise ToolExecutionError() from exc


def _validate_object(value: Any, schema: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ToolValidationError("Tool arguments must be a JSON object.")
    properties = schema.get("properties", {})
    required = schema.get("required", [])
    unknown = [key for key in value if key not in properties]
    if unknown:
        raise ToolValidationError(
            "Tool arguments contain unsupported fields."
        )
    for key in required:
        if key not in value:
            raise ToolValidationError(
                f"Missing required tool argument: {key}."
            )
    validated: dict[str, Any] = {}
    for key, item in value.items():
        if item is None and key not in required:
            continue
        validated[key] = _validate_value(item, properties[key], key)
    return validated


def _validate_value(value: Any, schema: dict[str, Any], path: str) -> Any:
    expected = schema.get("type")
    if expected == "string":
        if not isinstance(value, str):
            raise ToolValidationError(f"{path} must be a string.")
        min_length = schema.get("minLength")
        if min_length is not None and len(value) < min_length:
            raise ToolValidationError(f"{path} is too short.")
        max_length = schema.get("maxLength")
        if max_length is not None and len(value) > max_length:
            raise ToolValidationError(f"{path} is too long.")
        enum = schema.get("enum")
        if enum is not None and value not in enum:
            raise ToolValidationError(f"{path} is not an allowed value.")
        return value
    if expected == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ToolValidationError(f"{path} must be an integer.")
        minimum = schema.get("minimum")
        if minimum is not None and value < minimum:
            raise ToolValidationError(f"{path} is below the minimum.")
        maximum = schema.get("maximum")
        if maximum is not None and value > maximum:
            raise ToolValidationError(f"{path} is above the maximum.")
        return value
    if expected == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ToolValidationError(f"{path} must be a number.")
        if isinstance(value, float) and not math.isfinite(value):
            raise ToolValidationError(f"{path} must be finite.")
        return value
    if expected == "boolean":
        if not isinstance(value, bool):
            raise ToolValidationError(f"{path} must be a boolean.")
        return value
    if expected == "array":
        if not isinstance(value, list):
            raise ToolValidationError(f"{path} must be an array.")
        max_items = schema.get("maxItems")
        if max_items is not None and len(value) > max_items:
            raise ToolValidationError(f"{path} contains too many items.")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            return [
                _validate_value(item, item_schema, f"{path}[]")
                for item in value
            ]
        return list(value)
    if expected == "object":
        return _validate_object(value, schema)
    return value


class ToolService:
    """Approval request lifecycle and tier-enforcing execution facade."""

    def __init__(
        self,
        *,
        registry: ToolRegistry,
        repository: ToolApprovalsRepository,
        ttl_seconds: int = 600,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.registry = registry
        self.repository = repository
        self.ttl_seconds = max(1, int(ttl_seconds))
        self._now_fn = now_fn

    def _now(self) -> datetime:
        if self._now_fn is not None:
            current = self._now_fn()
        else:
            current = datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        return current.astimezone(timezone.utc)

    def _now_iso(self) -> str:
        return self._now().isoformat()

    def _expire_stale(self) -> None:
        self.repository.expire_stale(self._now_iso())

    @staticmethod
    def _serialize(record: dict[str, Any]) -> dict[str, Any]:
        try:
            arguments = json.loads(record.get("arguments_json") or "{}")
        except (TypeError, ValueError):
            arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        return {
            "id": record["id"],
            "tool_name": record["tool_name"],
            "tier": record["tier"],
            "arguments": arguments,
            "summary": record["summary"],
            "status": record["status"],
            "created_at": record.get("created_at"),
            "expires_at": record.get("expires_at"),
            "decided_at": record.get("decided_at"),
            "executed_at": record.get("executed_at"),
            "error_code": record.get("error_code"),
        }

    def catalog(self) -> dict[str, Any]:
        payload = self.registry.catalog()
        self._expire_stale()
        pending, _ = self.repository.list_approvals(
            status="pending", limit=1, offset=0
        )
        approved, _ = self.repository.list_approvals(
            status="approved", limit=1, offset=0
        )
        payload["approvals"] = {
            "pending": len(pending),
            "approved": len(approved),
        }
        return payload

    async def execute_free(
        self, tool_name: Any, arguments: Any
    ) -> dict[str, Any]:
        definition = self.registry.get(tool_name)
        spec = definition.spec
        if spec.tier == "blocked":
            logger.warning(
                "tool_blocked",
                extra={"fields": {"tool_name": spec.name}},
            )
            raise ToolBlockedError()
        if spec.tier == "approval":
            raise ToolApprovalRequiredError()
        try:
            result = await self.registry.execute(spec.name, arguments)
        except ToolError as exc:
            logger.warning(
                "tool_execution_failed",
                extra={
                    "fields": {
                        "tool_name": spec.name,
                        "tier": spec.tier,
                        "error_code": exc.code,
                    }
                },
            )
            raise
        logger.info(
            "tool_executed",
            extra={
                "fields": {
                    "tool_name": spec.name,
                    "tier": spec.tier,
                    "success": True,
                }
            },
        )
        return {"tool": spec.name, "tier": spec.tier, "result": result}

    def request_approval(
        self, tool_name: Any, arguments: Any
    ) -> dict[str, Any]:
        definition = self.registry.get(tool_name)
        spec = definition.spec
        if spec.tier == "blocked":
            logger.warning(
                "tool_approval_refused_blocked",
                extra={"fields": {"tool_name": spec.name}},
            )
            raise ToolBlockedError()
        if spec.tier != "approval":
            raise ToolValidationError(
                "This tool does not require an approval request."
            )
        validated = self.registry.validate_arguments(spec, arguments)
        try:
            if spec.summarizer is not None:
                summary = spec.summarizer(self.registry.context, validated)
            else:
                summary = spec.description
        except ToolError:
            raise
        except Exception as exc:
            mapped = _map_summary_error(exc)
            raise mapped from exc
        summary = _short(summary, 500)
        expires_at = (
            self._now() + timedelta(seconds=self.ttl_seconds)
        ).isoformat()
        record = self.repository.create_approval(
            tool_name=spec.name,
            tier=spec.tier,
            arguments=validated,
            summary=summary,
            expires_at=expires_at,
        )
        logger.info(
            "tool_approval_requested",
            extra={
                "fields": {
                    "tool_name": spec.name,
                    "approval_id": record["id"],
                    "tier": spec.tier,
                }
            },
        )
        return {"approval": self._serialize(record)}

    def list_approvals(
        self,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        self._expire_stale()
        clean_status: str | None = None
        if status is not None:
            if status not in _APPROVAL_STATUS_SET:
                raise ToolValidationError("Unknown approval status.")
            clean_status = status
        records, total = self.repository.list_approvals(
            status=clean_status, limit=limit, offset=offset
        )
        return {
            "approvals": [self._serialize(record) for record in records],
            "total": total,
        }

    def get_approval(self, approval_id: Any) -> dict[str, Any]:
        if not isinstance(approval_id, str) or not approval_id.strip():
            raise ToolValidationError("approval_id must be a non-empty string.")
        self._expire_stale()
        record = self.repository.get_approval(approval_id.strip())
        if record is None:
            raise ToolApprovalNotFoundError()
        return {"approval": self._serialize(record)}

    def approve(self, approval_id: Any) -> dict[str, Any]:
        if not isinstance(approval_id, str) or not approval_id.strip():
            raise ToolValidationError("approval_id must be a non-empty string.")
        self._expire_stale()
        clean_id = approval_id.strip()
        record = self.repository.get_approval(clean_id)
        if record is None:
            raise ToolApprovalNotFoundError()
        if record["status"] == "approved":
            return {"approval": self._serialize(record)}
        if record["status"] != "pending":
            if record["status"] == "expired":
                raise ToolApprovalExpiredError()
            raise ToolApprovalStateError(
                "This approval request is no longer pending."
            )
        decided_at = self._now_iso()
        if not self.repository.decide(clean_id, "approved", decided_at):
            current = self.repository.get_approval(clean_id)
            if current is not None and current["status"] == "approved":
                return {"approval": self._serialize(current)}
            raise ToolApprovalStateError(
                "This approval request is no longer pending."
            )
        updated = self.repository.get_approval(clean_id)
        if updated is None:  # pragma: no cover - defensive
            raise ToolApprovalNotFoundError()
        logger.info(
            "tool_approval_approved",
            extra={
                "fields": {
                    "approval_id": clean_id,
                    "tool_name": updated["tool_name"],
                }
            },
        )
        return {"approval": self._serialize(updated)}

    def reject(self, approval_id: Any) -> dict[str, Any]:
        if not isinstance(approval_id, str) or not approval_id.strip():
            raise ToolValidationError("approval_id must be a non-empty string.")
        self._expire_stale()
        clean_id = approval_id.strip()
        record = self.repository.get_approval(clean_id)
        if record is None:
            raise ToolApprovalNotFoundError()
        if record["status"] == "rejected":
            return {"approval": self._serialize(record)}
        if record["status"] != "pending":
            if record["status"] == "expired":
                raise ToolApprovalExpiredError()
            raise ToolApprovalStateError(
                "Only pending approval requests can be rejected."
            )
        decided_at = self._now_iso()
        if not self.repository.decide(clean_id, "rejected", decided_at):
            current = self.repository.get_approval(clean_id)
            if current is not None and current["status"] == "rejected":
                return {"approval": self._serialize(current)}
            raise ToolApprovalStateError(
                "Only pending approval requests can be rejected."
            )
        updated = self.repository.get_approval(clean_id)
        if updated is None:  # pragma: no cover - defensive
            raise ToolApprovalNotFoundError()
        logger.info(
            "tool_approval_rejected",
            extra={
                "fields": {
                    "approval_id": clean_id,
                    "tool_name": updated["tool_name"],
                }
            },
        )
        return {"approval": self._serialize(updated)}

    async def execute_approved(self, approval_id: Any) -> dict[str, Any]:
        if not isinstance(approval_id, str) or not approval_id.strip():
            raise ToolValidationError("approval_id must be a non-empty string.")
        self._expire_stale()
        clean_id = approval_id.strip()
        record = self.repository.get_approval(clean_id)
        if record is None:
            raise ToolApprovalNotFoundError()
        if record["status"] == "expired":
            raise ToolApprovalExpiredError()
        if record["status"] == "executed":
            raise ToolApprovalAlreadyUsedError()
        if record["status"] == "failed" and record.get("executed_at"):
            raise ToolApprovalAlreadyUsedError(
                "This approval request has already been executed."
            )
        if record["status"] == "pending":
            raise ToolApprovalNotApprovedError()
        if record["status"] != "approved":
            raise ToolApprovalStateError(
                "This approval request cannot be executed."
            )
        if record.get("executed_at") is not None:
            raise ToolApprovalAlreadyUsedError()
        definition = self.registry.get(record["tool_name"])
        spec = definition.spec
        if spec.tier == "blocked":
            raise ToolBlockedError()
        if spec.tier != "approval":
            raise ToolApprovalMismatchError(
                "This approval does not correspond to an approval-tier tool."
            )
        try:
            stored_arguments = json.loads(record.get("arguments_json") or "{}")
        except (TypeError, ValueError) as exc:
            raise ToolApprovalMismatchError(
                "The stored approval arguments are invalid."
            ) from exc
        if not isinstance(stored_arguments, dict):
            raise ToolApprovalMismatchError(
                "The stored approval arguments are invalid."
            )
        validated = self.registry.validate_arguments(spec, stored_arguments)
        if canonical_arguments(validated) != record.get("arguments_json"):
            raise ToolApprovalMismatchError()
        # Re-check expiry boundary immediately before claiming execution.
        expires_at = str(record.get("expires_at") or "")
        try:
            expires = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ToolApprovalStateError(
                "The approval request has no valid expiry."
            ) from exc
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= self._now():
            self._expire_stale()
            raise ToolApprovalExpiredError()
        if not self.repository.claim_execution(clean_id, self._now_iso()):
            current = self.repository.get_approval(clean_id)
            if current is not None and current.get("executed_at") is not None:
                raise ToolApprovalAlreadyUsedError()
            raise ToolApprovalStateError(
                "This approval request could not be claimed for execution."
            )
        try:
            result = await self.registry.execute(
                spec.name, stored_arguments, approval=record
            )
        except ToolError as exc:
            self.repository.finish_execution(
                clean_id, "failed", error_code=exc.code
            )
            logger.warning(
                "tool_approval_execution_failed",
                extra={
                    "fields": {
                        "approval_id": clean_id,
                        "tool_name": spec.name,
                        "error_code": exc.code,
                    }
                },
            )
            raise
        except Exception as exc:
            self.repository.finish_execution(
                clean_id, "failed", error_code="tool_execution_failed"
            )
            logger.error(
                "tool_approval_execution_error",
                extra={
                    "fields": {
                        "approval_id": clean_id,
                        "tool_name": spec.name,
                        "error_type": type(exc).__name__,
                    }
                },
            )
            raise ToolExecutionError() from exc
        self.repository.finish_execution(clean_id, "executed")
        updated = self.repository.get_approval(clean_id)
        logger.info(
            "tool_approval_executed",
            extra={
                "fields": {
                    "approval_id": clean_id,
                    "tool_name": spec.name,
                    "success": True,
                }
            },
        )
        if updated is None:  # pragma: no cover - defensive
            raise ToolApprovalNotFoundError()
        return {"approval": self._serialize(updated), "result": result}


class ToolApprovalNotApprovedError(ToolError):
    code = "tool_approval_required"
    status_code = 409
    public_message = (
        "This approval request has not been approved yet."
    )


def _map_summary_error(exc: Exception) -> ToolError:
    if isinstance(exc, ToolError):
        return exc
    if isinstance(
        exc,
        (
            DocumentNotFoundError,
            FileRootNotFoundError,
            LocalFileNotFoundError,
            ResearchNotFoundError,
            ProductivityNotFoundError,
        ),
    ):
        return ToolTargetNotFoundError()
    if isinstance(exc, FileServiceError):
        mapped = ToolExecutionError(exc.public_message)
        mapped.code = exc.code
        mapped.status_code = exc.status_code
        return mapped
    if isinstance(exc, (ProductivityValidationError, FileValidationError)):
        return ToolExecutionError(str(exc))
    return ToolExecutionError("The tool summary could not be prepared.")
