"""Model-driven memory tool loop tests (offline, synthetic data only)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.prompt import MEMORY_TOOL_INSTRUCTIONS
from backend.llm.base import (
    ProviderRateLimitError,
    TextDelta,
    ToolCall,
    ToolCallEvent,
)
from backend.llm.registry import ModelRegistry
from backend.tests.helpers import DEFAULT_API_KEY, MockProvider, login, make_settings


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


def _conversation(client: TestClient) -> str:
    response = client.post("/conversations", json={})
    assert response.status_code == 201
    return response.json()["conversation"]["id"]


def _seed_memory(client: TestClient) -> None:
    response = client.post(
        "/memories",
        json={
            "category": "user_fact",
            "content": "Synthetic biodata fact: test user studies computer science.",
            "subject": "short biodata",
        },
    )
    assert response.status_code == 201


def _send(
    client: TestClient,
    conversation_id: str,
    content: str,
    *,
    stream: bool = False,
):
    return client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": content, "stream": stream},
    )


def test_chat_model_autonomously_searches_memory_non_streaming(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="search_memories",
                        arguments="{}",
                    )
                )
            ],
            [TextDelta("Yes. I found a saved memory about your biodata.")],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        _seed_memory(client)
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "do u have persistent memory",
        )
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert (
            assistant["content"]
            == "Yes. I found a saved memory about your biodata."
        )
        assert assistant["status"] == "complete"

        assert len(provider.calls) == 2
        first = provider.calls[0]
        tool_names = [tool["function"]["name"] for tool in first["tools"]]
        assert "save_memory" in tool_names
        assert "search_memories" in tool_names
        assert "web_search" not in tool_names
        assert "shell_command" not in tool_names
        system_text = "\n".join(
            message["content"]
            for message in first["messages"]
            if message["role"] == "system"
        )
        assert MEMORY_TOOL_INSTRUCTIONS in system_text
        assert "Synthetic biodata fact" not in system_text

        second = provider.calls[1]
        tool_messages = [
            message
            for message in second["messages"]
            if message["role"] == "tool"
        ]
        assert len(tool_messages) == 1
        tool_payload = _tool_payload(tool_messages[0])
        assert tool_payload["tool"] == "search_memories"
        memories = tool_payload["result"]["memories"]
        assert len(memories) == 1
        assert (
            memories[0]["content"]
            == "Synthetic biodata fact: test user studies computer science."
        )
        assert memories[0]["subject"] == "short biodata"
        assert "source_ref" not in memories[0]

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert [message["role"] for message in messages] == [
            "user",
            "assistant",
        ]
        assert messages[1]["content"] == assistant["content"]


def test_chat_model_autonomously_searches_memory_streaming(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="search_memories",
                        arguments='{"query": "biodata"}',
                    )
                )
            ],
            [TextDelta("I have a saved "), TextDelta("biodata note.")],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        _seed_memory(client)
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "what have you saved about me",
            stream=True,
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == [
            "start",
            "tool_started",
            "tool_finished",
            "delta",
            "delta",
            "done",
        ]
        assert "".join(
            data["text"]
            for name, data in events
            if name == "delta"
        ) == "I have a saved biodata note."
        assert events[-1][1]["assistant_message"]["content"] == (
            "I have a saved biodata note."
        )
        assert len(provider.calls) == 2
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        payload = _tool_payload(tool_messages[0])
        assert payload["result"]["memories"][0]["subject"] == "short biodata"


def test_chat_retries_tool_round_after_short_rate_limit_with_retry_after(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="search_memories",
                        arguments='{"query": "biodata"}',
                    )
                )
            ],
            [ProviderRateLimitError(retry_after=0)],
            [TextDelta("Recovered after the tool round.")],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        _seed_memory(client)
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "what have you saved about me",
        )
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] == "Recovered after the tool round."
        assert assistant["status"] == "complete"
        assert len(provider.calls) == 3
        assert [
            message
            for message in provider.calls[2]["messages"]
            if message["role"] == "tool"
        ]


def test_chat_does_not_block_on_long_rate_limit_wait(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="search_memories",
                        arguments='{"query": "biodata"}',
                    )
                )
            ],
            [ProviderRateLimitError(retry_after=300)],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        _seed_memory(client)
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "what have you saved about me",
            stream=True,
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "provider_rate_limited"
        assert len(provider.calls) == 2


def test_chat_ordinary_message_does_not_force_a_tool_call(tmp_path):
    provider = MockProvider(responses=[[TextDelta("Hello!")]])
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        response = _send(client, conversation_id, "hello")
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "Hello!"
        assert len(provider.calls) == 1
        assert provider.calls[0]["tools"]
        assert all(
            message["role"] != "tool"
            for message in provider.calls[0]["messages"]
        )


def test_chat_refuses_disallowed_and_blocked_tool_calls(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="shell_command",
                        arguments='{"command": "echo synthetic"}',
                    )
                ),
                ToolCallEvent(
                    ToolCall(
                        id="call_2",
                        name="create_task",
                        arguments='{"title": "Synthetic approval task"}',
                    )
                ),
            ],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "please use a disallowed tool and propose a task",
        )
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert "approval" in assistant["content"].lower()
        assert len(provider.calls) == 1
        assert provider.calls[0]["tools"]
        assert client.get("/tasks").json()["total"] == 0
        approvals = client.get("/tools/approvals").json()
        assert approvals["total"] == 1
        pending = approvals["approvals"][0]
        assert pending["status"] == "pending"
        assert pending["tool_name"] == "create_task"
        assert pending["arguments"] == {"title": "Synthetic approval task"}

        calls = assistant["tool_calls"]
        assert [call["tool_name"] for call in calls] == ["create_task"]
        assert calls[0]["status"] == "pending_approval"
        assert calls[0]["approval"]["id"] == pending["id"]
        assert "shell_command" not in assistant["content"]


def test_chat_tool_arguments_are_validated_and_loop_is_bounded(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="search_memories",
                        arguments='{"limit": 0}',
                    )
                )
            ],
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_2",
                        name="search_memories",
                        arguments='{"query": "missing"}',
                    )
                )
            ],
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_3",
                        name="search_memories",
                        arguments="{}",
                    )
                )
            ],
            [TextDelta("Bounded final answer.")],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "search repeatedly",
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == (
            "Bounded final answer."
        )
        assert len(provider.calls) == 4
        first_tool_message = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ][-1]
        assert (
            _tool_payload(first_tool_message)["error"]["code"]
            == "invalid_tool_arguments"
        )
        assert provider.calls[0]["tools"]
        assert provider.calls[1]["tools"]
        assert provider.calls[2]["tools"]
        assert provider.calls[3]["tools"]


def test_non_tool_capable_model_falls_back_to_pre_retrieval(tmp_path):
    registry_path = tmp_path / "models-test.yaml"
    registry_path.write_text(
        json.dumps(
            {
                "version": 1,
                "providers": {
                    "groq": {
                        "label": "Groq Test",
                        "adapter": "openai_compatible",
                        "base_url": "https://groq.example.invalid/v1",
                        "credential": "groq_api_key",
                        "enabled": True,
                        "data_policy": "Synthetic test policy.",
                        "warnings": [],
                    }
                },
                "models": [
                    {
                        "key": "alpha",
                        "provider": "groq",
                        "model_id": "vendor/alpha",
                        "label": "Model alpha",
                        "description": "Synthetic non-tool model.",
                        "enabled": True,
                        "billing": "free",
                        "priority": 10,
                        "timeout_seconds": 1.0,
                        "capabilities": ["text", "streaming"],
                        "tasks": ["everyday_conversation"],
                        "warnings": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    provider = MockProvider(
        name="groq",
        model="alpha-model",
        chunks=["Fallback answer"],
    )
    app = create_app(
        settings=make_settings(
            tmp_path, models_config_file=registry_path
        ),
        model_registry=ModelRegistry.load(registry_path),
        providers={"alpha": provider},
    )
    with TestClient(app) as client:
        assert login(client).status_code == 200
        response = client.post(
            "/memories",
            json={
                "category": "user_preference",
                "content": "I prefer Neovim as my coding editor.",
            },
        )
        assert response.status_code == 201
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "Which coding editor do I prefer?",
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "Fallback answer"
        assert provider.calls[0]["tools"] is None
        system_text = "\n".join(
            message["content"]
            for message in provider.calls[0]["messages"]
            if message["role"] == "system"
        )
        assert MEMORY_TOOL_INSTRUCTIONS not in system_text
        assert "Neovim" in system_text


def test_chat_model_autonomously_saves_memory_streaming(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": "Synthetic user prefers dark mode.",
                                "category": "user_preference",
                                "subject": "theme",
                            }
                        ),
                    )
                )
            ],
            [TextDelta("I'll remember that.")],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        response = _send(
            client,
            conversation_id,
            "I prefer dark mode for my apps.",
            stream=True,
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == [
            "start",
            "tool_started",
            "tool_finished",
            "delta",
            "done",
        ]
        assert events[-1][1]["assistant_message"]["content"] == (
            "I'll remember that."
        )
        assert len(provider.calls) == 2
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        assert len(tool_messages) == 1
        payload = _tool_payload(tool_messages[0])
        assert payload["tool"] == "save_memory"
        assert payload["result"]["stored"] is True

        listed = client.get(
            "/memories", params={"source": "assistant_inferred"}
        ).json()
        assert listed["total"] == 1
        memory = listed["memories"][0]
        assert memory["content"] == "Synthetic user prefers dark mode."
        assert memory["source"] == "assistant_inferred"
        assert memory["category"] == "user_preference"
        assert memory["subject"] == "theme"
        assert memory["confidence"] == 0.7
        assert memory["conversation_id"] == conversation_id
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        user_message = next(
            message for message in messages if message["role"] == "user"
        )
        assert memory["source_ref"] == user_message["id"]
        assert memory["source_ref"] != memory["id"]

        detail = client.get(f"/memories/{memory['id']}").json()
        assert detail["history"][0]["actor"] == "assistant"
        assert detail["history"][0]["action"] == "created"


def test_chat_memory_writes_are_capped_per_turn(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": "Synthetic first autosaved fact.",
                                "category": "user_fact",
                                "subject": "first",
                            }
                        ),
                    )
                ),
                ToolCallEvent(
                    ToolCall(
                        id="call_2",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": "Synthetic second autosaved fact.",
                                "category": "user_fact",
                                "subject": "second",
                            }
                        ),
                    )
                ),
            ],
            [TextDelta("Done.")],
        ]
    )
    app = create_app(
        settings=make_settings(
            tmp_path, memory_auto_write_max_per_turn=1
        ),
        provider=provider,
    )
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        response = _send(
            client, conversation_id, "Here are two synthetic facts."
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "Done."
        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        ]
        assert len(tool_messages) == 2
        first = _tool_payload(tool_messages[0])
        second = _tool_payload(tool_messages[1])
        assert first["result"]["stored"] is True
        assert second["error"]["code"] == "memory_write_limit_reached"
        listed = client.get("/memories").json()
        assert listed["total"] == 1
        assert listed["memories"][0]["subject"] == "first"


def test_chat_memory_write_can_be_disabled(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": "Synthetic disabled write.",
                                "category": "user_fact",
                            }
                        ),
                    )
                )
            ],
            [TextDelta("Memory saving is off.")],
        ]
    )
    app = create_app(
        settings=make_settings(
            tmp_path, memory_auto_write_enabled=False
        ),
        provider=provider,
    )
    with TestClient(app) as client:
        assert login(client).status_code == 200
        catalog = client.get("/tools").json()
        tools = {item["name"]: item for item in catalog["tools"]}
        assert "save_memory" not in tools
        conversation_id = _conversation(client)
        response = _send(
            client, conversation_id, "Please save this synthetic fact."
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == (
            "Memory saving is off."
        )
        tool_names = [
            tool["function"]["name"] for tool in provider.calls[0]["tools"]
        ]
        assert "save_memory" not in tool_names
        assert "search_memories" in tool_names
        assert "shell_command" not in tool_names
        tool_message = next(
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        )
        payload = _tool_payload(tool_message)
        assert payload["error"]["code"] == "tool_not_allowed"
        assert client.get("/memories").json()["total"] == 0


def test_chat_memory_write_rejects_secrets_without_echo(tmp_path):
    secret_content = f"Synthetic user api key is {DEFAULT_API_KEY}"
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": secret_content,
                                "category": "user_fact",
                            }
                        ),
                    )
                )
            ],
            [TextDelta("I could not save that.")],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        response = _send(client, conversation_id, "My key is synthetic.")
        assert response.status_code == 200
        tool_message = next(
            message
            for message in provider.calls[1]["messages"]
            if message["role"] == "tool"
        )
        payload = _tool_payload(tool_message)
        assert payload["error"]["code"] == "memory_rejected"
        assert DEFAULT_API_KEY not in payload["error"]["message"]
        assert client.get("/memories").json()["total"] == 0


def test_chat_memory_write_supersedes_with_reviewable_history(tmp_path):
    provider = MockProvider(
        responses=[
            [
                ToolCallEvent(
                    ToolCall(
                        id="call_1",
                        name="save_memory",
                        arguments=json.dumps(
                            {
                                "content": "Synthetic user prefers Neovim.",
                                "category": "user_preference",
                                "subject": "editor",
                            }
                        ),
                    )
                )
            ],
            [TextDelta("Updated.")],
        ]
    )
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        seeded = client.post(
            "/memories",
            json={
                "category": "user_preference",
                "content": "Synthetic user prefers Vim.",
                "subject": "editor",
            },
        )
        assert seeded.status_code == 201
        old_id = seeded.json()["memory"]["id"]
        conversation_id = _conversation(client)
        response = _send(
            client, conversation_id, "Actually I prefer Neovim now."
        )
        assert response.status_code == 200
        active = client.get("/memories").json()
        assert active["total"] == 1
        new_memory = active["memories"][0]
        assert new_memory["source"] == "assistant_inferred"
        assert new_memory["content"] == "Synthetic user prefers Neovim."
        assert new_memory["supersedes_id"] == old_id
        old = client.get(f"/memories/{old_id}").json()
        assert old["memory"]["status"] == "superseded"
        assert old["memory"]["superseded_by"] == new_memory["id"]
        assert [entry["action"] for entry in old["history"]] == [
            "created",
            "superseded",
        ]
        new_detail = client.get(f"/memories/{new_memory['id']}").json()
        assert new_detail["history"][0]["actor"] == "assistant"
        assert new_detail["history"][0]["action"] == "corrected"
