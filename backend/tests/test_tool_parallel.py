"""Parallel execution tests for independent auto-approved chat tool calls."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import yaml

from backend.app.conversation_turns import _local_day_bounds
from backend.app.search import SearchResult
from backend.llm.base import TextDelta, ToolCall, ToolCallEvent
from backend.tests.helpers import MockProvider
from backend.tests.phase6_helpers import phase6_client


class SleepySearchProvider:
    """Fake search provider that records overlap and supports per-query delays."""

    name = "sleepy-search"
    privacy_note = "Synthetic test provider: queries never leave memory."
    configured = True

    def __init__(
        self,
        *,
        delay: float = 0.0,
        delays: dict[str, float] | None = None,
    ) -> None:
        self.delay = delay
        self.delays = dict(delays or {})
        self.calls: list[dict] = []
        self.active = 0
        self.max_active = 0
        self.intervals: list[tuple[float, float]] = []

    @property
    def is_configured(self) -> bool:
        return self.configured

    async def search(self, query: str, *, max_results: int = 5):
        started = time.monotonic()
        self.calls.append({"query": query, "max_results": max_results})
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delays.get(query, self.delay))
        finally:
            self.active -= 1
            self.intervals.append((started, time.monotonic()))
        return [
            SearchResult(
                url=f"https://example.org/{query}",
                title=f"Result for {query}",
                snippet=f"Synthetic snippet for {query}.",
                domain="example.org",
                provider=self.name,
                rank=1,
            )
        ]


def _policy_file(
    tmp_path: Path,
    *,
    auto_approve: list[str] | None = None,
    **limits: float | int,
) -> Path:
    merged_limits = {
        "max_tool_calls_per_turn": 6,
        "max_model_round_trips_per_turn": 5,
        "max_web_searches_per_turn": 3,
        "max_web_searches_per_day": 20,
        "per_tool_timeout_seconds": 30,
        "turn_timeout_seconds": 90,
        "max_tool_result_chars": 8000,
    }
    merged_limits.update(limits)
    path = tmp_path / "tool_policy_parallel.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "auto_approve": (
                    list(auto_approve)
                    if auto_approve is not None
                    else ["web_search", "read_webpage", "web_research"]
                ),
                "limits": merged_limits,
            }
        ),
        encoding="utf-8",
    )
    return path


def _conversation(client) -> str:
    response = client.post("/conversations", json={})
    assert response.status_code == 201
    return response.json()["conversation"]["id"]


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in text.strip().split("\n\n"):
        event_name = None
        data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event_name is not None and data is not None:
            events.append((event_name, data))
    return events


def _tool_payload(message: dict) -> dict:
    content = message["content"]
    opening = "<tool_result>"
    closing = "</tool_result>"
    assert content.startswith(opening) and content.endswith(closing)
    return json.loads(content[len(opening) : -len(closing)])


def _web_call(call_id: str, query: str) -> ToolCallEvent:
    return ToolCallEvent(
        ToolCall(
            id=call_id,
            name="web_search",
            arguments=json.dumps({"query": query}),
        )
    )


def test_parallel_web_search_calls_run_concurrently_and_keep_order(tmp_path):
    delay = 0.25
    search = SleepySearchProvider(delay=delay)
    provider = MockProvider(
        responses=[
            [_web_call("call_1", "alpha"), _web_call("call_2", "beta")],
            [TextDelta("Done.")],
        ]
    )
    with phase6_client(tmp_path, provider=provider, search_provider=search) as client:
        conversation_id = _conversation(client)
        with client.stream(
            "POST",
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the web for alpha and beta.",
                "stream": True,
            },
        ) as response:
            assert response.status_code == 200
            response.read()
            events = _parse_sse(response.text)

        assert search.max_active == 2
        starts = [start for start, _end in search.intervals]
        ends = [end for _start, end in search.intervals]
        assert max(ends) - min(starts) < 2 * delay * 0.85
        assert len(search.calls) == 2

        started_ids = [
            data["tool_call_id"]
            for name, data in events
            if name == "tool_started"
        ]
        finished_ids = [
            data["tool_call_id"]
            for name, data in events
            if name == "tool_finished"
        ]
        assert len(started_ids) == 2
        assert len(set(started_ids)) == 2
        assert started_ids == finished_ids

        assert len(provider.calls) == 2
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        assert [message["tool_call_id"] for message in tool_messages] == [
            "call_1",
            "call_2",
        ]
        payloads = [_tool_payload(message) for message in tool_messages]
        assert [payload["result"]["query"] for payload in payloads] == [
            "alpha",
            "beta",
        ]

        repository = client.app.state.chat_tool_calls
        day_start, day_end = _local_day_bounds(client.test_settings)
        assert repository.count_web_searches_between(day_start, day_end) == 2
        rows = repository.list_for_conversation(conversation_id)
        assert len(rows) == 2
        assert all(row["status"] == "completed" for row in rows)
        assert {row["provider_call_id"] for row in rows} == {
            "call_1",
            "call_2",
        }
        assert set(started_ids) == {row["id"] for row in rows}


def test_parallel_batch_respects_max_tool_calls_and_falls_back_sequential(
    tmp_path,
):
    search = SleepySearchProvider(delay=0.05)
    provider = MockProvider(
        responses=[
            [_web_call("call_1", "alpha"), _web_call("call_2", "beta")],
            [TextDelta("Done.")],
        ]
    )
    policy = _policy_file(tmp_path, max_tool_calls_per_turn=1)
    with phase6_client(
        tmp_path,
        settings_overrides={"tool_policy_file": policy},
        provider=provider,
        search_provider=search,
    ) as client:
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the web for alpha and beta.",
                "stream": False,
            },
        )
        assert response.status_code == 200
        assert search.max_active == 1
        assert len(search.calls) == 1
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        assert [message["tool_call_id"] for message in tool_messages] == [
            "call_1",
            "call_2",
        ]
        first = _tool_payload(tool_messages[0])
        second = _tool_payload(tool_messages[1])
        assert first["result"]["query"] == "alpha"
        assert second["error"]["code"] == "tool_limit_reached"
        rows = client.app.state.chat_tool_calls.list_for_conversation(
            conversation_id
        )
        assert len(rows) == 1


def test_parallel_web_search_batch_respects_turn_limit_sequential_fallback(
    tmp_path,
):
    search = SleepySearchProvider(delay=0.05)
    provider = MockProvider(
        responses=[
            [_web_call("call_1", "alpha"), _web_call("call_2", "beta")],
            [TextDelta("Done.")],
        ]
    )
    policy = _policy_file(tmp_path, max_web_searches_per_turn=1)
    with phase6_client(
        tmp_path,
        settings_overrides={"tool_policy_file": policy},
        provider=provider,
        search_provider=search,
    ) as client:
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the web for alpha and beta.",
                "stream": False,
            },
        )
        assert response.status_code == 200
        assert search.max_active == 1
        assert len(search.calls) == 1
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        first = _tool_payload(tool_messages[0])
        second = _tool_payload(tool_messages[1])
        assert first["result"]["query"] == "alpha"
        assert second["error"]["code"] == "web_search_limit_reached"
        assert "per-turn" in second["error"]["message"].lower()


def test_parallel_batch_respects_daily_web_search_limit(tmp_path):
    search = SleepySearchProvider(delay=0.1)
    provider = MockProvider(
        responses=[
            [_web_call("turn1_a", "alpha"), _web_call("turn1_b", "beta")],
            [TextDelta("First turn done.")],
            [_web_call("turn2_a", "gamma"), _web_call("turn2_b", "delta")],
            [TextDelta("Second turn done.")],
        ]
    )
    policy = _policy_file(tmp_path, max_web_searches_per_day=3)
    with phase6_client(
        tmp_path,
        settings_overrides={"tool_policy_file": policy},
        provider=provider,
        search_provider=search,
    ) as client:
        conversation_id = _conversation(client)
        first = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the web for alpha and beta.",
                "stream": False,
            },
        )
        assert first.status_code == 200
        assert search.max_active == 2
        assert len(search.calls) == 2

        second = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the web for gamma and delta.",
                "stream": False,
            },
        )
        assert second.status_code == 200
        assert len(search.calls) == 3
        second_tool_messages = [
            message
            for message in provider.calls[-1]["messages"]
            if message["role"] == "tool"
            and message["tool_call_id"] in {"turn2_a", "turn2_b"}
        ]
        assert [message["tool_call_id"] for message in second_tool_messages] == [
            "turn2_a",
            "turn2_b",
        ]
        assert _tool_payload(second_tool_messages[0])["result"]["query"] == (
            "gamma"
        )
        second_error = _tool_payload(second_tool_messages[1])["error"]
        assert second_error["code"] == "web_search_limit_reached"
        assert "daily" in second_error["message"].lower()


def test_parallel_free_tool_calls_run_concurrently(tmp_path, monkeypatch):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="free_1",
                        name="search_memories",
                        arguments=json.dumps({"query": "synthetic alpha"}),
                    )
                ),
                ToolCallEvent(
                    ToolCall(
                        id="free_2",
                        name="search_memories",
                        arguments=json.dumps({"query": "synthetic beta"}),
                    )
                ),
            ],
            [TextDelta("Done.")],
        ]
    )
    with phase6_client(tmp_path, provider=provider) as client:
        tool_service = client.app.state.tools
        original = tool_service.execute_chat_tool
        active = {"current": 0, "max": 0}

        async def slow_execute(tool_name, arguments, **kwargs):
            if tool_name == "search_memories":
                active["current"] += 1
                active["max"] = max(active["max"], active["current"])
                try:
                    await asyncio.sleep(0.2)
                finally:
                    active["current"] -= 1
            return await original(tool_name, arguments, **kwargs)

        monkeypatch.setattr(tool_service, "execute_chat_tool", slow_execute)
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search my memories for synthetic alpha and beta.",
                "stream": False,
            },
        )
        assert response.status_code == 200
        assert active["max"] == 2
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        assert [message["tool_call_id"] for message in tool_messages] == [
            "free_1",
            "free_2",
        ]
        assert _tool_payload(tool_messages[0])["tool"] == "search_memories"
        assert _tool_payload(tool_messages[1])["tool"] == "search_memories"


def test_mixed_batch_with_approval_tool_runs_sequentially(tmp_path):
    search = SleepySearchProvider(delay=0.08)
    provider = MockProvider(
        responses=[
            [
                _web_call("call_1", "alpha"),
                _web_call("call_2", "beta"),
                ToolCallEvent(
                    ToolCall(
                        id="call_task",
                        name="create_task",
                        arguments=json.dumps(
                            {"title": "Synthetic approval task"}
                        ),
                    )
                ),
            ],
        ]
    )
    with phase6_client(tmp_path, provider=provider, search_provider=search) as client:
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the web for alpha and beta then create a task.",
                "stream": False,
            },
        )
        assert response.status_code == 200
        assert len(provider.calls) == 1
        assert search.max_active == 1
        assert len(search.calls) == 2
        assistant = response.json()["assistant_message"]
        assert "approval" in assistant["content"].lower()
        approvals = client.get("/tools/approvals").json()
        assert approvals["total"] == 1
        assert approvals["approvals"][0]["tool_name"] == "create_task"
        rows = client.app.state.chat_tool_calls.list_for_conversation(
            conversation_id
        )
        by_name = {row["tool_name"]: row for row in rows}
        assert by_name["web_search"]["status"] == "completed"
        assert by_name["create_task"]["status"] == "pending_approval"


def test_save_memory_batch_stays_sequential_and_respects_write_limit(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="mem_1",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": "Synthetic preference one.",
                                "category": "user_preference",
                            }
                        ),
                    )
                ),
                ToolCallEvent(
                    ToolCall(
                        id="mem_2",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": "Synthetic preference two.",
                                "category": "user_preference",
                            }
                        ),
                    )
                ),
            ],
            [TextDelta("Saved one preference.")],
        ]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        settings_overrides={"memory_auto_write_max_per_turn": 1},
    ) as client:
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Remember these two synthetic preferences.",
                "stream": False,
            },
        )
        assert response.status_code == 200
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        assert [message["tool_call_id"] for message in tool_messages] == [
            "mem_1",
            "mem_2",
        ]
        assert _tool_payload(tool_messages[0])["result"]["stored"] is True
        second_error = _tool_payload(tool_messages[1])["error"]
        assert second_error["code"] == "memory_write_limit_reached"
        memories = client.get("/memories", params={"source": "assistant_inferred"}).json()
        assert memories["total"] == 1


def test_parallel_tool_timeouts_do_not_hang_batch(tmp_path):
    search = SleepySearchProvider(delay=0.5)
    provider = MockProvider(
        responses=[
            [_web_call("call_1", "alpha"), _web_call("call_2", "beta")],
            [TextDelta("Done after timeout.")],
        ]
    )
    policy = _policy_file(tmp_path, per_tool_timeout_seconds=0.1)
    with phase6_client(
        tmp_path,
        settings_overrides={"tool_policy_file": policy},
        provider=provider,
        search_provider=search,
    ) as client:
        conversation_id = _conversation(client)
        started = time.monotonic()
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "Search the web for alpha and beta.",
                "stream": False,
            },
        )
        elapsed = time.monotonic() - started
        assert response.status_code == 200
        assert elapsed < 0.45
        assert search.max_active == 2
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        assert [message["tool_call_id"] for message in tool_messages] == [
            "call_1",
            "call_2",
        ]
        for message in tool_messages:
            assert _tool_payload(message)["error"]["code"] == "tool_timeout"
