"""Phase 6 tool safety tiers, approval workflow and execution tests."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.app.search import SearchResult
from backend.app.tools import (
    ToolApprovalMismatchError,
    ToolBlockedError,
    ToolNotFoundError,
    ToolValidationError,
)
from backend.app.tools_repository import canonical_arguments
from backend.llm.base import TextDelta, ToolCall, ToolCallEvent
from backend.tests.helpers import MockProvider
from backend.tests.phase6_helpers import (
    FakeSearchProvider,
    FakeWebFetcher,
    phase6_client,
)

FREE_TOOLS = {
    "list_tasks",
    "get_task",
    "list_reminders",
    "get_briefing",
    "list_file_roots",
    "list_files",
    "list_processed_documents",
    "research_status",
    "search_memories",
    "search_conversations",
}
CHAT_WRITE_TOOLS = {"save_memory"}
APPROVAL_TOOLS = {
    "create_task",
    "create_reminder",
    "cancel_reminder",
    "web_search",
    "read_webpage",
    "web_research",
    "summarize_document_external",
    "delete_processed_document",
}
BLOCKED_TOOLS = {"shell_command", "unrestricted_browser"}


def test_tool_catalog_exposes_only_free_tools_to_model_and_requires_auth(
    tmp_path,
):
    with phase6_client(tmp_path, authenticate=False) as client:
        for method, path in [
            ("GET", "/tools"),
            ("POST", "/tools/execute"),
            ("GET", "/tools/approvals"),
            ("POST", "/tools/approvals"),
        ]:
            response = client.request(method, path, json={})
            assert response.status_code == 401

    with phase6_client(tmp_path) as client:
        catalog = client.get("/tools").json()
        tools = {item["name"]: item for item in catalog["tools"]}
        assert set(tools) == FREE_TOOLS | CHAT_WRITE_TOOLS | APPROVAL_TOOLS | BLOCKED_TOOLS
        assert {
            item["name"] for item in catalog["model_tools"]
        } == FREE_TOOLS | CHAT_WRITE_TOOLS | APPROVAL_TOOLS
        assert all(tools[name]["tier"] == "free" for name in FREE_TOOLS)
        assert all(tools[name]["exposed_to_model"] is True for name in FREE_TOOLS)
        assert all(tools[name]["tier"] == "chat_write" for name in CHAT_WRITE_TOOLS)
        assert all(
            tools[name]["exposed_to_model"] is True
            and tools[name]["requires_approval"] is False
            and tools[name]["blocked"] is False
            for name in CHAT_WRITE_TOOLS
        )
        assert all(tools[name]["tier"] == "approval" for name in APPROVAL_TOOLS)
        assert all(
            tools[name]["requires_approval"] is True
            and tools[name]["exposed_to_model"] is True
            for name in APPROVAL_TOOLS
        )
        assert all(tools[name]["tier"] == "blocked" for name in BLOCKED_TOOLS)
        assert all(
            tools[name]["blocked"] is True
            and tools[name]["exposed_to_model"] is False
            for name in BLOCKED_TOOLS
        )
        assert catalog["policy"] == {
            "free_tools_exposed_to_model": True,
            "approval_tools_require_exact_arguments": True,
            "blocked_tools_never_execute": True,
            "chat_write_tools_require_chat_context": True,
            "max_model_tool_schemas": 64,
        }
        assert catalog["approvals"] == {"pending": 0, "approved": 0}
        model_schema_text = json.dumps(catalog["model_tools"])
        for name in BLOCKED_TOOLS:
            assert name not in model_schema_text


def test_search_memories_tool_is_free_chat_allowlisted_and_bounded(tmp_path):
    with phase6_client(tmp_path) as client:
        created = client.post(
            "/memories",
            json={
                "category": "user_fact",
                "content": "Synthetic profile fact for tool search.",
                "subject": "profile",
            },
        )
        assert created.status_code == 201
        catalog = client.get("/tools").json()
        tools = {item["name"]: item for item in catalog["tools"]}
        assert tools["search_memories"]["tier"] == "free"
        assert tools["search_memories"]["exposed_to_model"] is True
        chat_tools = client.app.state.tool_registry.chat_model_tools()
        chat_names = [item["function"]["name"] for item in chat_tools]
        assert "save_memory" in chat_names
        assert "search_memories" in chat_names
        assert "web_search" in chat_names
        assert "shell_command" not in chat_names

        # Chat-write tools cannot be invoked through the generic free endpoint.
        generic_write = client.post(
            "/tools/execute",
            json={
                "tool_name": "save_memory",
                "arguments": {
                    "category": "user_fact",
                    "content": "Synthetic generic write should fail.",
                },
            },
        )
        assert generic_write.status_code == 404
        assert generic_write.json()["error"]["code"] == "tool_not_found"

        result = client.post(
            "/tools/execute",
            json={"tool_name": "search_memories", "arguments": {}},
        )
        assert result.status_code == 200
        body = result.json()
        assert body["tier"] == "free"
        assert body["result"]["total"] == 1
        assert (
            body["result"]["memories"][0]["content"]
            == "Synthetic profile fact for tool search."
        )

        invalid = client.post(
            "/tools/execute",
            json={
                "tool_name": "search_memories",
                "arguments": {"limit": 0},
            },
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "invalid_tool_arguments"

        async def run_blocked() -> None:
            with pytest.raises(ToolNotFoundError):
                await client.app.state.tools.execute_chat_free(
                    "shell_command", {}
                )

        asyncio.run(run_blocked())


def test_free_tool_execution_blocked_and_approval_tiers_enforced(tmp_path):
    with phase6_client(tmp_path) as client:
        client.post("/tasks", json={"title": "Synthetic free tool task"})
        result = client.post(
            "/tools/execute",
            json={"tool_name": "list_tasks", "arguments": {}},
        )
        assert result.status_code == 200
        body = result.json()
        assert body["tool"] == "list_tasks"
        assert body["tier"] == "free"
        assert body["result"]["total"] == 1
        task_id = body["result"]["tasks"][0]["id"]

        get_task = client.post(
            "/tools/execute",
            json={"tool_name": "get_task", "arguments": {"task_id": task_id}},
        )
        assert get_task.status_code == 200
        missing_task = client.post(
            "/tools/execute",
            json={"tool_name": "get_task", "arguments": {"task_id": "missing"}},
        )
        assert missing_task.status_code == 404
        assert missing_task.json()["error"]["code"] == "tool_target_not_found"

        briefing = client.post(
            "/tools/execute",
            json={
                "tool_name": "get_briefing",
                "arguments": {"briefing_type": "daily"},
            },
        )
        assert briefing.status_code == 200
        assert briefing.json()["result"]["briefing"]["briefing_type"] == "daily"
        status = client.post(
            "/tools/execute", json={"tool_name": "research_status", "arguments": {}}
        )
        assert status.status_code == 200
        assert status.json()["result"]["provider"] == "fake-search"

        approval_blocked = client.post(
            "/tools/execute",
            json={
                "tool_name": "create_task",
                "arguments": {"title": "Synthetic bypass"},
            },
        )
        assert approval_blocked.status_code == 409
        assert approval_blocked.json()["error"]["code"] == "tool_approval_required"
        assert client.get("/tasks").json()["total"] == 1

        for blocked_tool, args in [
            ("shell_command", {"command": "echo synthetic"}),
            ("unrestricted_browser", {"action": "open example.org"}),
        ]:
            blocked = client.post(
                "/tools/execute",
                json={"tool_name": blocked_tool, "arguments": args},
            )
            assert blocked.status_code == 403
            assert blocked.json()["error"]["code"] == "tool_blocked"
            blocked_approval = client.post(
                "/tools/approvals",
                json={"tool_name": blocked_tool, "arguments": args},
            )
            assert blocked_approval.status_code == 403
            assert blocked_approval.json()["error"]["code"] == "tool_blocked"

        unknown = client.post(
            "/tools/execute",
            json={"tool_name": "not_a_tool", "arguments": {}},
        )
        assert unknown.status_code == 404
        assert unknown.json()["error"]["code"] == "tool_not_found"

        invalid_args = client.post(
            "/tools/execute",
            json={"tool_name": "list_tasks", "arguments": {"limit": 0}},
        )
        assert invalid_args.status_code == 422
        assert invalid_args.json()["error"]["code"] == "invalid_tool_arguments"
        unexpected_field = client.post(
            "/tools/execute",
            json={
                "tool_name": "list_tasks",
                "arguments": {"unknown_field": "value"},
            },
        )
        assert unexpected_field.status_code == 422
        wrong_type = client.post(
            "/tools/execute",
            json={"tool_name": "list_tasks", "arguments": {"limit": "5"}},
        )
        assert wrong_type.status_code == 422

        free_approval = client.post(
            "/tools/approvals",
            json={"tool_name": "list_tasks", "arguments": {}},
        )
        assert free_approval.status_code == 422


def test_approval_lifecycle_requires_exact_action_and_single_execution(tmp_path):
    with phase6_client(tmp_path) as client:
        requested = client.post(
            "/tools/approvals",
            json={
                "tool_name": "create_task",
                "arguments": {
                    "title": "Synthetic approved task",
                    "description": "Synthetic description",
                    "priority": "high",
                    "due_at": "2027-07-01T09:00:00+00:00",
                },
            },
        )
        assert requested.status_code == 201
        approval = requested.json()["approval"]
        approval_id = approval["id"]
        assert approval["status"] == "pending"
        assert approval["tier"] == "approval"
        assert approval["tool_name"] == "create_task"
        assert approval["arguments"]["title"] == "Synthetic approved task"
        assert "Synthetic approved task" in approval["summary"]
        assert "priority high" in approval["summary"]
        assert approval["expires_at"] > approval["created_at"]

        listed = client.get("/tools/approvals", params={"status": "pending"})
        assert listed.json()["total"] == 1
        assert client.get(f"/tools/approvals/{approval_id}").status_code == 200

        too_early = client.post(f"/tools/approvals/{approval_id}/execute")
        assert too_early.status_code == 409
        assert too_early.json()["error"]["code"] == "tool_approval_required"
        assert client.get("/tasks").json()["total"] == 0

        approved = client.post(f"/tools/approvals/{approval_id}/approve")
        assert approved.status_code == 200
        assert approved.json()["approval"]["status"] == "approved"
        assert approved.json()["approval"]["decided_at"] is not None
        idempotent_approve = client.post(
            f"/tools/approvals/{approval_id}/approve"
        )
        assert idempotent_approve.status_code == 200
        cannot_reject = client.post(f"/tools/approvals/{approval_id}/reject")
        assert cannot_reject.status_code == 409
        assert (
            cannot_reject.json()["error"]["code"]
            == "tool_approval_invalid_state"
        )

        executed = client.post(f"/tools/approvals/{approval_id}/execute")
        assert executed.status_code == 200
        body = executed.json()
        assert body["approval"]["status"] == "executed"
        assert body["approval"]["executed_at"] is not None
        task = body["result"]["task"]
        assert task["title"] == "Synthetic approved task"
        assert task["priority"] == "high"
        assert task["source"] == "assistant_tool"
        assert client.get(f"/tasks/{task['id']}").status_code == 200

        repeat = client.post(f"/tools/approvals/{approval_id}/execute")
        assert repeat.status_code == 409
        assert repeat.json()["error"]["code"] == "tool_approval_already_used"
        assert client.get("/tasks").json()["total"] == 1

        rejected_request = client.post(
            "/tools/approvals",
            json={
                "tool_name": "create_task",
                "arguments": {"title": "Synthetic rejected task"},
            },
        ).json()["approval"]
        rejected = client.post(
            f"/tools/approvals/{rejected_request['id']}/reject"
        )
        assert rejected.status_code == 200
        assert rejected.json()["approval"]["status"] == "rejected"
        repeat_reject = client.post(
            f"/tools/approvals/{rejected_request['id']}/reject"
        )
        assert repeat_reject.status_code == 200
        rejected_execute = client.post(
            f"/tools/approvals/{rejected_request['id']}/execute"
        )
        assert rejected_execute.status_code == 409
        rejected_approve = client.post(
            f"/tools/approvals/{rejected_request['id']}/approve"
        )
        assert rejected_approve.status_code == 409
        assert client.get("/tasks").json()["total"] == 1

        missing = client.post("/tools/approvals/not-real/approve")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "tool_approval_not_found"
        invalid_status = client.get(
            "/tools/approvals", params={"status": "bogus"}
        )
        assert invalid_status.status_code == 422


def test_approval_expiry_execution_failure_and_mismatch(tmp_path):
    with phase6_client(tmp_path) as client:
        tools = client.app.state.tools
        requested = client.post(
            "/tools/approvals",
            json={
                "tool_name": "create_task",
                "arguments": {"title": "Synthetic expiring task"},
            },
        ).json()["approval"]
        future = datetime.now(timezone.utc) + timedelta(hours=2)
        tools._now_fn = lambda: future
        expired = client.post(f"/tools/approvals/{requested['id']}/approve")
        assert expired.status_code == 410
        assert expired.json()["error"]["code"] == "tool_approval_expired"
        shown = client.get(f"/tools/approvals/{requested['id']}").json()
        assert shown["approval"]["status"] == "expired"
        assert client.get("/tasks").json()["total"] == 0

        tools._now_fn = None
        invalid_schedule = client.post(
            "/tools/approvals",
            json={
                "tool_name": "create_task",
                "arguments": {
                    "title": "Synthetic invalid due task",
                    "due_at": "2027-07-01T09:00:00",
                },
            },
        )
        assert invalid_schedule.status_code == 422
        assert (
            invalid_schedule.json()["error"]["code"]
            == "invalid_tool_arguments"
        )
        past_schedule = client.post(
            "/tools/approvals",
            json={
                "tool_name": "create_task",
                "arguments": {
                    "title": "Synthetic past due task",
                    "due_at": "2026-07-01T09:00:00+00:00",
                },
            },
        )
        assert past_schedule.status_code == 422
        assert past_schedule.json()["error"]["code"] == "invalid_tool_arguments"

        failed_request = client.post(
            "/tools/approvals",
            json={
                "tool_name": "read_webpage",
                "arguments": {"url": "https://example.org/missing-tool-page"},
            },
        ).json()["approval"]
        assert client.post(
            f"/tools/approvals/{failed_request['id']}/approve"
        ).status_code == 200
        failed = client.post(f"/tools/approvals/{failed_request['id']}/execute")
        assert failed.status_code == 502
        assert failed.json()["error"]["code"] == "fetch_failed"
        failed_state = client.get(
            f"/tools/approvals/{failed_request['id']}"
        ).json()["approval"]
        assert failed_state["status"] == "failed"
        assert failed_state["error_code"] == "fetch_failed"
        retry = client.post(f"/tools/approvals/{failed_request['id']}/execute")
        assert retry.status_code == 409
        assert retry.json()["error"]["code"] == "tool_approval_already_used"
        assert client.get("/tasks").json()["total"] == 0

        registry = client.app.state.tool_registry
        record = {
            "id": "synthetic-approval",
            "tool_name": "create_task",
            "tier": "approval",
            "status": "approved",
            "arguments_json": canonical_arguments({"title": "Approved title"}),
            "executed_at": None,
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        }
        try:
            asyncio.run(
                registry.execute(
                    "create_task",
                    {"title": "Different title"},
                    approval=record,
                )
            )
        except ToolApprovalMismatchError as exc:
            assert exc.code == "tool_approval_mismatch"
        else:  # pragma: no cover - defensive
            raise AssertionError("mismatched arguments were executed")

        wrong_tool_record = dict(record, tool_name="create_reminder")
        try:
            asyncio.run(
                registry.execute(
                    "create_task",
                    {"title": "Approved title"},
                    approval=wrong_tool_record,
                )
            )
        except ToolApprovalMismatchError:
            pass
        else:  # pragma: no cover - defensive
            raise AssertionError("mismatched approval tool was executed")

        try:
            asyncio.run(
                registry.execute(
                    "shell_command",
                    {"command": "echo should-not-run"},
                    approval=record,
                )
            )
        except ToolBlockedError:
            pass
        else:  # pragma: no cover - defensive
            raise AssertionError("blocked tool executed")

        try:
            asyncio.run(
                registry.execute(
                    "create_task",
                    {"title": "Approved title"},
                    approval=dict(record, executed_at="2026-01-01T00:00:00+00:00"),
                )
            )
        except Exception as exc:
            assert getattr(exc, "code", "") == "tool_approval_already_used"
        else:  # pragma: no cover - defensive
            raise AssertionError("used approval executed twice")
        assert registry.get("shell_command").handler is not None


def test_approval_flow_for_reminders_web_and_files(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    document_text = (
        "Synthetic document sentence for approval flow. "
        "synthetic-document-secret-marker-2204"
    )
    (root / "doc.txt").write_text(document_text, encoding="utf-8")
    provider = MockProvider(chunks=["Synthetic approved summary."])
    search = FakeSearchProvider(
        results=[
            type(
                "Result",
                (),
                {
                    "url": "https://example.org/tool",
                    "title": "Tool source",
                    "snippet": "Tool snippet",
                    "domain": "example.org",
                },
            )()
        ]
    )
    fetcher = FakeWebFetcher(
        pages={
            "https://example.org/tool": {
                "title": "Tool source",
                "text": "Synthetic fetched tool page about approval flow.",
            }
        }
    )
    settings_overrides = {"file_allowed_roots": str(root)}
    with phase6_client(
        tmp_path,
        settings_overrides=settings_overrides,
        provider=provider,
        search_provider=search,
        web_fetcher=fetcher,
    ) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        free_roots = client.post(
            "/tools/execute",
            json={"tool_name": "list_file_roots", "arguments": {}},
        )
        assert free_roots.status_code == 200
        assert str(root) not in free_roots.text
        free_files = client.post(
            "/tools/execute",
            json={
                "tool_name": "list_files",
                "arguments": {"root_id": root_id},
            },
        )
        assert free_files.status_code == 200
        document = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "doc.txt"},
        ).json()["document"]
        docs = client.post(
            "/tools/execute",
            json={"tool_name": "list_processed_documents", "arguments": {}},
        )
        assert docs.status_code == 200
        assert "extracted_text" not in json.dumps(docs.json()["result"])
        assert "synthetic-document-secret-marker-2204" not in docs.text

        def request_and_execute(tool_name: str, arguments: dict) -> dict:
            requested = client.post(
                "/tools/approvals",
                json={"tool_name": tool_name, "arguments": arguments},
            )
            assert requested.status_code == 201, requested.text
            approval = requested.json()["approval"]
            approved = client.post(
                f"/tools/approvals/{approval['id']}/approve"
            )
            assert approved.status_code == 200
            executed = client.post(
                f"/tools/approvals/{approval['id']}/execute"
            )
            assert executed.status_code == 200, executed.text
            return executed.json()

        reminder_result = request_and_execute(
            "create_reminder",
            {
                "title": "Synthetic tool reminder",
                "note": "Synthetic note",
                "remind_at": "2027-08-01T09:00:00+05:30",
                "timezone": "Asia/Kolkata",
                "recurrence": "daily",
            },
        )
        reminder = reminder_result["result"]["reminder"]
        assert reminder["title"] == "Synthetic tool reminder"
        assert reminder["source"] == "assistant_tool"
        assert reminder["recurrence"] == "daily"
        cancelled = request_and_execute(
            "cancel_reminder", {"reminder_id": reminder["id"]}
        )
        assert cancelled["result"]["reminder"]["status"] == "cancelled"

        requested_search = client.post(
            "/tools/approvals",
            json={
                "tool_name": "web_search",
                "arguments": {"query": "synthetic-tool-query-marker-7712"},
            },
        )
        assert requested_search.status_code == 201
        search_approval = requested_search.json()["approval"]
        assert "fake-search" in search_approval["summary"]
        assert "leaves" in search_approval["summary"].lower() or "sends" in search_approval["summary"].lower()
        assert search.calls == []
        assert client.post(
            f"/tools/approvals/{search_approval['id']}/approve"
        ).status_code == 200
        searched = client.post(
            f"/tools/approvals/{search_approval['id']}/execute"
        )
        assert searched.status_code == 200
        assert searched.json()["result"]["result_count"] == 1
        assert search.calls == [
            {
                "query": "synthetic-tool-query-marker-7712",
                "max_results": 5,
            }
        ]

        page_result = request_and_execute(
            "read_webpage", {"url": "https://example.org/tool"}
        )
        assert page_result["result"]["read"] is True
        assert "Synthetic fetched tool page" in page_result["result"]["source"][
            "text"
        ]
        assert fetcher.calls == ["https://example.org/tool"]

        external_request = client.post(
            "/tools/approvals",
            json={
                "tool_name": "summarize_document_external",
                "arguments": {"document_id": document["id"]},
            },
        )
        assert external_request.status_code == 201
        external_approval = external_request.json()["approval"]
        assert "LLM provider" in external_approval["summary"]
        assert "shares local document content" in external_approval["summary"]
        assert provider.calls == []
        assert client.post(
            f"/tools/approvals/{external_approval['id']}/approve"
        ).status_code == 200
        summary_response = client.post(
            f"/tools/approvals/{external_approval['id']}/execute"
        )
        assert summary_response.status_code == 200
        summary = summary_response.json()["result"]
        assert summary["mode"] == "external"
        assert summary["consent_confirmed"] is True
        assert len(provider.calls) == 1
        messages = provider.calls[0]["messages"]
        assert "<<<UNTRUSTED DOCUMENT EXCERPT START>>>" in messages[1]["content"]
        assert "synthetic-document-secret-marker-2204" in messages[1]["content"]

        missing_doc_request = client.post(
            "/tools/approvals",
            json={
                "tool_name": "summarize_document_external",
                "arguments": {"document_id": "missing-document"},
            },
        )
        assert missing_doc_request.status_code == 404
        assert (
            missing_doc_request.json()["error"]["code"]
            == "tool_target_not_found"
        )

        delete_requested = client.post(
            "/tools/approvals",
            json={
                "tool_name": "delete_processed_document",
                "arguments": {"document_id": document["id"]},
            },
        )
        assert delete_requested.status_code == 201
        delete_approval = delete_requested.json()["approval"]
        assert "original local file will not be changed" in delete_approval[
            "summary"
        ]
        bypass = client.post(
            "/tools/execute",
            json={
                "tool_name": "delete_processed_document",
                "arguments": {"document_id": document["id"]},
            },
        )
        assert bypass.status_code == 409
        assert bypass.json()["error"]["code"] == "tool_approval_required"
        assert client.get(f"/files/documents/{document['id']}").status_code == 200
        assert client.post(
            f"/tools/approvals/{delete_approval['id']}/approve"
        ).status_code == 200
        deleted = client.post(
            f"/tools/approvals/{delete_approval['id']}/execute"
        )
        assert deleted.status_code == 200
        assert deleted.json()["result"]["deleted"] is True
        assert client.get(f"/files/documents/{document['id']}").status_code == 404
        assert (root / "doc.txt").exists()
        assert (root / "doc.txt").read_text(encoding="utf-8") == document_text

        failed_read_request = client.post(
            "/tools/approvals",
            json={
                "tool_name": "read_webpage",
                "arguments": {"url": "https://example.org/missing"},
            },
        ).json()["approval"]
        client.post(
            f"/tools/approvals/{failed_read_request['id']}/approve"
        )
        failed_read = client.post(
            f"/tools/approvals/{failed_read_request['id']}/execute"
        )
        assert failed_read.status_code == 502
        assert failed_read.json()["error"]["code"] == "fetch_failed"
        assert fetcher.calls == [
            "https://example.org/tool",
            "https://example.org/missing",
        ]

        log_text = (tmp_path / "logs" / "athena.log").read_text(encoding="utf-8")
        assert "synthetic-document-secret-marker-2204" not in log_text
        assert "synthetic-tool-query-marker-7712" not in log_text
        assert "Synthetic fetched tool page" not in log_text
        assert str(root) not in log_text


def test_tool_schema_validation_rejects_extra_and_invalid_values(tmp_path):
    with phase6_client(tmp_path) as client:
        registry = client.app.state.tool_registry
        spec = registry.get("create_task").spec
        with pytest.raises(ToolValidationError):
            registry.validate_arguments(
                spec, {"title": "Synthetic past timestamp", "due_at": "2026-01-01T00:00:00+00:00"}
            )
        with pytest.raises(ToolValidationError):
            registry.validate_arguments(
                spec, {"title": "Synthetic naive timestamp", "due_at": "2027-07-01T09:00:00"}
            )
        try:
            registry.validate_arguments(
                spec, {"title": "x", "unexpected": "value"}
            )
        except ToolValidationError:
            pass
        else:  # pragma: no cover - defensive
            raise AssertionError("extra argument accepted")
        try:
            registry.validate_arguments(spec, {})
        except ToolValidationError:
            pass
        else:  # pragma: no cover - defensive
            raise AssertionError("missing required argument accepted")
        try:
            registry.validate_arguments(spec, {"title": "x", "priority": "bad"})
        except ToolValidationError:
            pass
        else:  # pragma: no cover - defensive
            raise AssertionError("invalid enum accepted")
        try:
            registry.validate_arguments(spec, {"title": 5})
        except ToolValidationError:
            pass
        else:  # pragma: no cover - defensive
            raise AssertionError("invalid type accepted")


def test_chat_tool_choice_required_only_on_first_round_for_web_intent(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="web_search",
                        arguments=json.dumps(
                            {"query": "synthetic web intent query"}
                        ),
                    )
                )
            ],
            [TextDelta("Synthetic answer from web results.")],
        ]
    )
    search = FakeSearchProvider(
        results=[
            SearchResult(
                url="https://example.org/synthetic",
                title="Synthetic result",
                snippet="Synthetic snippet.",
                domain="example.org",
                provider="fake-search",
                rank=1,
            )
        ]
    )
    with phase6_client(
        tmp_path, provider=provider, search_provider=search
    ) as client:
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the internet for synthetic links.",
                "stream": False,
            },
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == (
            "Synthetic answer from web results."
        )
        assert len(provider.calls) == 2
        assert provider.calls[0]["tools"]
        assert provider.calls[0]["tool_choice"] == "required"
        assert provider.calls[1]["tools"]
        assert provider.calls[1]["tool_choice"] is None


def test_chat_tool_choice_none_for_non_web_message(tmp_path):
    provider = MockProvider(responses=[[TextDelta("Hello!")]])
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "what do you think?", "stream": False},
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "Hello!"
        assert len(provider.calls) == 1
        assert provider.calls[0]["tools"]
        assert provider.calls[0]["tool_choice"] is None
