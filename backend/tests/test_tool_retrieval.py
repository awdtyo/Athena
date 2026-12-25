"""Deterministic per-turn tool shortlist tests."""

from __future__ import annotations

from typing import Any

from backend.app.tool_retrieval import (
    DEFAULT_CHAT_TOOL_SHORTLIST,
    MAX_MODEL_TOOL_SCHEMAS,
    select_chat_tools,
)
from backend.tests.phase6_helpers import phase6_client


def _schema(
    name: str,
    description: str = "",
    properties: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties or {},
            },
        },
    }


def _schemas() -> list[dict[str, Any]]:
    return [
        _schema(
            "list_tasks",
            "List local ATHENA tasks with optional status, priority and search text.",
            {"status": {}, "priority": {}, "query": {}, "limit": {}},
        ),
        _schema("get_task", "Read one local ATHENA task by identifier.", {"task_id": {}}),
        _schema("create_task", "Propose creating a local task; requires approval.", {"title": {}}),
        _schema(
            "list_reminders",
            "List local reminders with optional status or upcoming time window.",
            {"status": {}, "limit": {}},
        ),
        _schema(
            "create_reminder",
            "Propose creating a timezone-aware reminder; requires approval.",
            {"title": {}, "remind_at": {}},
        ),
        _schema(
            "cancel_reminder",
            "Propose cancelling a reminder; requires approval.",
            {"reminder_id": {}},
        ),
        _schema(
            "get_briefing",
            "Build a local daily or weekly task and reminder briefing.",
            {"briefing_type": {}, "timezone": {}},
        ),
        _schema(
            "list_files",
            "List files and folders inside an approved file root.",
            {"root_id": {}, "relative_path": {}},
        ),
        _schema("search_memories", "Search saved long-term memories.", {"query": {}}),
        _schema(
            "save_memory",
            "Save a durable user fact or preference to memory.",
            {"content": {}, "category": {}},
        ),
        _schema(
            "web_search",
            "Search the web with optional site and freshness filters.",
            {"query": {}, "max_results": {}},
        ),
        _schema(
            "read_webpage",
            "Fetch and read text from a public webpage URL.",
            {"url": {}},
        ),
        _schema(
            "web_research",
            "Run bounded web research with source-linked citations.",
            {"question": {}, "links_only": {}},
        ),
        _schema(
            "summarize_document_external",
            "Share a local document excerpt with the model provider.",
            {"document_id": {}, "focus": {}},
        ),
    ]


def _names(tools: list[dict[str, Any]]) -> list[str]:
    return [tool["function"]["name"] for tool in tools]


def test_web_intent_selects_web_tools():
    tools = _schemas()
    selected = select_chat_tools(
        tools, "Search the internet for YouTube links about synth music"
    )
    names = set(_names(selected))
    assert {"web_search", "web_research", "read_webpage"} <= names
    assert len(selected) <= DEFAULT_CHAT_TOOL_SHORTLIST


def test_reminder_and_task_queries_select_domain_tools():
    tools = _schemas()

    reminders = select_chat_tools(tools, "remind me tomorrow at 9")
    reminder_names = set(_names(reminders))
    assert {"create_reminder", "list_reminders"} <= reminder_names
    assert "web_search" not in reminder_names

    tasks = select_chat_tools(tools, "what are my tasks")
    task_names = set(_names(tasks))
    assert "list_tasks" in task_names
    assert "web_search" not in task_names


def test_ambiguous_or_empty_queries_fall_back_to_all_tools():
    tools = _schemas()
    assert select_chat_tools(tools, "hello") == tools
    assert select_chat_tools(tools, "") == tools
    assert select_chat_tools(tools, "   ") == tools
    assert select_chat_tools(tools, "what do you think?") == tools
    assert select_chat_tools([], "search the web") == []


def test_max_tools_is_respected_and_web_priority_is_kept():
    tools = _schemas()
    selected = select_chat_tools(
        tools, "search the web for links", max_tools=2
    )
    names = _names(selected)
    assert len(names) == 2
    assert set(names) == {"web_search", "web_research"}

    one = select_chat_tools(tools, "search the web for links", max_tools=1)
    assert _names(one) == ["web_search"]


def test_upload_mention_forces_upload_list_and_summary_tools():
    tools = _schemas() + [
        _schema(
            "list_uploaded_documents",
            "List uploaded personal documents with UUIDs, names and status.",
            {"status": {}, "limit": {}},
        ),
        _schema(
            "summarize_uploaded_document_local",
            "Create a local-only summary of an uploaded document.",
            {"document_id": {}, "focus": {}},
        ),
        _schema(
            "search_uploaded_documents",
            "Search local chunks of uploaded documents.",
            {"query": {}, "document_ids": {}},
        ),
    ]
    selected = select_chat_tools(
        tools,
        "@DRMS_Semester_Project_Report_Final.pdf give me a summary of this file",
    )
    names = set(_names(selected))
    assert "list_uploaded_documents" in names
    assert "summarize_uploaded_document_local" in names
    assert len(selected) <= DEFAULT_CHAT_TOOL_SHORTLIST


def test_selection_is_deterministic_with_name_tiebreak():
    tools = [
        _schema("zeta_widget", "Manage a synthetic widget."),
        _schema("alpha_widget", "Manage a synthetic widget."),
        _schema("list_tasks", "List local tasks."),
    ]
    first = select_chat_tools(tools, "widget", max_tools=2)
    second = select_chat_tools(tools, "widget", max_tools=2)
    assert first == second
    assert _names(first) == ["alpha_widget", "zeta_widget"]


def test_selection_caps_fallback_at_max_model_schemas():
    tools = [
        _schema(f"tool_{index:02d}", "Unrelated synthetic utility.")
        for index in range(MAX_MODEL_TOOL_SCHEMAS + 5)
    ]
    fallback = select_chat_tools(tools, "hello")
    assert len(fallback) == MAX_MODEL_TOOL_SCHEMAS
    assert fallback == tools[:MAX_MODEL_TOOL_SCHEMAS]


def test_selection_works_with_registry_schemas(tmp_path):
    with phase6_client(tmp_path) as client:
        registry = client.app.state.tool_registry
        selected = registry.chat_model_tools(
            query="Search the internet for YouTube links."
        )
        names = set(_names(selected))
        assert len(selected) <= DEFAULT_CHAT_TOOL_SHORTLIST
        assert {"web_search", "web_research", "read_webpage"} <= names
        assert "shell_command" not in names
        assert "unrestricted_browser" not in names
