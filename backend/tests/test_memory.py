"""Persistent memory service, API, extraction, retrieval and summary tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.app.db import Database
from backend.app.main import create_app
from backend.app.memory import (
    MemorySensitiveError,
    MemoryService,
    MemoryValidationError,
    extract_explicit_memory_intent,
    summarize_messages,
)
from backend.app.memory_repository import MemoryRepository
from backend.app.repositories import ConversationRepository
from backend.llm.registry import ModelRegistry
from backend.tests.helpers import (
    DEFAULT_API_KEY,
    MockProvider,
    login,
    make_settings,
)


def _service(tmp_path: Path, **kwargs: Any) -> MemoryService:
    database = Database(tmp_path / "athena.db")
    database.initialize()
    return MemoryService(
        MemoryRepository(database),
        secret_values=kwargs.pop("secret_values", [DEFAULT_API_KEY]),
        **kwargs,
    )


def _provider_defs() -> dict[str, dict[str, Any]]:
    return {
        "groq": {
            "label": "Groq Test",
            "adapter": "openai_compatible",
            "base_url": "https://groq.example.invalid/v1",
            "credential": "groq_api_key",
            "enabled": True,
            "data_policy": "Synthetic test policy.",
            "warnings": [],
        },
        "gemini": {
            "label": "Gemini Test",
            "adapter": "openai_compatible",
            "base_url": "https://gemini.example.invalid/v1",
            "credential": "gemini_api_key",
            "enabled": True,
            "data_policy": "Synthetic test policy.",
            "warnings": ["Synthetic free-tier warning."],
        },
    }


def _write_registry(tmp_path: Path) -> Path:
    models = []
    for key, provider, priority in [
        ("alpha", "groq", 20),
        ("beta", "gemini", 10),
    ]:
        models.append(
            {
                "key": key,
                "provider": provider,
                "model_id": f"vendor/{key}",
                "label": f"Model {key}",
                "description": "Synthetic identity/memory test model.",
                "enabled": True,
                "billing": "free",
                "priority": priority,
                "timeout_seconds": 1.0,
                "capabilities": ["text", "streaming", "tool_calling"],
                "tasks": ["everyday_conversation"],
                "warnings": [],
            }
        )
    path = tmp_path / "models-test.yaml"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "providers": _provider_defs(),
                "models": models,
            }
        ),
        encoding="utf-8",
    )
    return path


def _authenticated(client: TestClient) -> None:
    assert login(client).status_code == 200


def _create_conversation(client: TestClient) -> str:
    return client.post("/conversations", json={}).json()["conversation"]["id"]


def _send(
    client: TestClient,
    conversation_id: str,
    content: str,
    *,
    stream: bool = False,
) -> Any:
    return client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": content, "stream": stream},
    )


def test_memory_crud_provenance_search_update_history_delete_export(tmp_path):
    service = _service(tmp_path)
    memory = service.create(
        category="user_preference",
        content="I prefer Neovim as my editor.",
        source="user_explicit",
        source_ref="manual-entry-1",
        confidence=0.95,
        subject="preferred_editor",
    )
    assert memory["category"] == "user_preference"
    assert memory["source"] == "user_explicit"
    assert memory["source_ref"] == "manual-entry-1"
    assert memory["confidence"] == 0.95
    assert memory["status"] == "active"
    assert memory["created_at"]
    assert memory["updated_at"]

    memories, total = service.list(query="Neovim")
    assert total == 1
    assert memories[0]["id"] == memory["id"]

    updated = service.update(
        memory["id"],
        content="I prefer Neovim with a minimal configuration.",
        source="memory_correction",
        action="corrected",
    )
    assert updated["content"] == "I prefer Neovim with a minimal configuration."
    assert updated["source"] == "memory_correction"
    history = service.history(memory["id"])
    assert [item["action"] for item in history] == ["created", "corrected"]
    assert history[1]["previous_content"] == "I prefer Neovim as my editor."
    assert history[1]["new_content"] == updated["content"]

    exported = service.export()
    assert exported["version"] == 1
    assert exported["exported_at"]
    assert exported["memories"][0]["id"] == memory["id"]
    assert len(exported["history"]) == 2

    service.delete(memory["id"])
    assert service.list()[1] == 0
    assert service.export()["memories"] == []
    assert service.export()["history"] == []


def test_subject_conflict_supersedes_previous_and_keeps_history(tmp_path):
    service = _service(tmp_path)
    first = service.create(
        category="user_preference",
        content="I prefer tabs for indentation.",
        subject="indentation",
    )
    second = service.create(
        category="user_preference",
        content="I prefer spaces for indentation.",
        subject="indentation",
    )
    assert second["id"] != first["id"]
    assert second["supersedes_id"] == first["id"]
    old = service.get(first["id"])
    assert old["status"] == "superseded"
    assert old["superseded_by"] == second["id"]

    active, active_total = service.list(status="active")
    assert active_total == 1
    assert active[0]["id"] == second["id"]
    superseded, superseded_total = service.list(status="superseded")
    assert superseded_total == 1
    assert superseded[0]["id"] == first["id"]

    old_history = service.history(first["id"])
    assert [item["action"] for item in old_history] == ["created", "superseded"]
    assert old_history[-1]["previous_content"] == first["content"]
    assert old_history[-1]["new_content"] == second["content"]

    duplicate = service.create(
        category="user_preference",
        content="I prefer spaces for indentation.",
        subject="indentation",
    )
    assert duplicate["id"] == second["id"]


def test_retrieval_is_relevant_bounded_and_excludes_unrelated(tmp_path):
    service = _service(tmp_path, max_prompt_items=2, max_prompt_chars=600)
    relevant = service.create(
        category="user_preference",
        content="I prefer Python for backend services.",
    )
    service.create(
        category="user_preference",
        content="I enjoy hiking in the mountains on weekends.",
    )
    for index in range(5):
        service.create(
            category="user_fact",
            content=f"Python project note number {index} about backend tooling.",
            subject=f"python-note-{index}",
        )

    results = service.retrieve_for_prompt(
        "Which Python backend tooling do I prefer?"
    )
    assert len(results) <= 2
    assert results
    assert all("python" in item["content"].lower() for item in results)
    assert all(item["relevance"] >= service.min_score for item in results)
    assert all("hiking" not in item["content"].lower() for item in results)
    assert any(item["id"] == relevant["id"] for item in results)

    context = service.build_memory_context(results)
    assert context is not None
    assert "[user_preference]" in context
    assert "source: user_explicit" in context
    assert "hiking" not in context

    assert service.retrieve_for_prompt("quantum physics orbit") == []
    excluded = service.retrieve_for_prompt(
        "Which Python backend tooling do I prefer?",
        exclude_subjects={"python-note-0"},
    )
    assert excluded
    assert all(item.get("subject") != "python-note-0" for item in excluded)


def test_tool_search_is_active_only_bounded_and_supports_recent_listing(tmp_path):
    service = _service(tmp_path, max_prompt_items=2, max_prompt_chars=300)
    first = service.create(
        category="user_fact",
        content="I live in a synthetic city.",
        subject="location",
    )
    old = service.create(
        category="user_preference",
        content="I prefer tabs for indentation.",
        subject="indentation",
    )
    service.create(
        category="user_preference",
        content="I prefer spaces for indentation.",
        subject="indentation",
    )
    long_memory = service.create(
        category="user_fact",
        content="Synthetic long note " + ("x" * 300),
        subject="long-note",
    )

    recent = service.search_for_tool()
    assert recent["total"] >= 2
    assert len(recent["memories"]) <= 2
    assert recent["has_more"] is True
    assert all("status" not in item for item in recent["memories"])
    assert all("source_ref" not in item for item in recent["memories"])

    found = service.search_for_tool(query="indentation")
    assert found["total"] == 1
    assert found["memories"][0]["content"] == "I prefer spaces for indentation."
    assert found["memories"][0]["id"] != old["id"]

    filtered = service.search_for_tool(category="user_fact")
    assert filtered["total"] == 2
    assert {item["id"] for item in filtered["memories"]} <= {
        first["id"],
        long_memory["id"],
    }

    bounded = service.search_for_tool(query="long")
    assert bounded["memories"]
    assert bounded["truncated"] is True
    assert len(bounded["memories"][0]["content"]) <= service.max_prompt_chars

    missing = service.search_for_tool(query="no-such-memory-term")
    assert missing == {
        "memories": [],
        "total": 0,
        "returned": 0,
        "has_more": False,
        "truncated": False,
    }

    for kwargs in [
        {"query": 123},
        {"limit": 0},
        {"limit": 21},
        {"limit": True},
        {"category": "invalid"},
    ]:
        try:
            service.search_for_tool(**kwargs)
        except Exception as exc:
            assert exc.__class__.__name__ == "MemoryValidationError"
        else:
            raise AssertionError(f"Invalid search arguments accepted: {kwargs}")


def test_secret_like_memory_is_rejected_and_not_echoed(tmp_path):
    service = _service(tmp_path)
    for content in [
        f"my api key is {DEFAULT_API_KEY}",
        "password is synthetic-password-123",
        "Bearer abcdefghijklmnopqrstuvwxyz",
        "-----BEGIN PRIVATE KEY-----",
    ]:
        try:
            service.create(category="user_fact", content=content)
        except MemorySensitiveError:
            pass
        else:
            raise AssertionError("Sensitive content was stored")
    assert service.list()[1] == 0


def test_autonomous_chat_memory_validation_provenance_and_supersede(tmp_path):
    service = _service(tmp_path, max_auto_write_chars=200)
    conversation = ConversationRepository(
        service.repository.database
    ).create_conversation("Synthetic autonomous memory test")
    conversation_id = conversation["id"]

    stored = service.store_autonomous_chat_memory(
        content="Synthetic fact: the test user studies computer science.",
        category="user_fact",
        subject="Study",
        confidence=0.72,
        conversation_id=conversation_id,
        message_id="msg-1",
    )
    assert stored["source"] == "assistant_inferred"
    assert stored["source_ref"] == "msg-1"
    assert stored["subject"] == "study"
    assert stored["confidence"] == 0.72
    assert stored["conversation_id"] == conversation_id
    assert stored["status"] == "active"
    assert service.history(stored["id"])[0]["actor"] == "assistant"

    duplicate = service.store_autonomous_chat_memory(
        content="Synthetic fact: the test user studies computer science.",
        category="user_fact",
        subject="study",
        confidence=0.7,
        conversation_id=conversation_id,
        message_id="msg-1",
    )
    assert duplicate["id"] == stored["id"]

    replacement = service.store_autonomous_chat_memory(
        content="Synthetic update: the test user studies data science.",
        category="user_fact",
        subject="study",
        confidence=0.8,
        conversation_id=conversation_id,
        message_id="msg-2",
    )
    assert replacement["id"] != stored["id"]
    assert replacement["supersedes_id"] == stored["id"]
    assert service.get(stored["id"])["status"] == "superseded"
    assert service.get(stored["id"])["superseded_by"] == replacement["id"]
    old_history = service.history(stored["id"])
    assert [entry["action"] for entry in old_history] == ["created", "superseded"]

    for kwargs, error_type in [
        (
            {"category": "episodic_summary", "content": "Synthetic summary."},
            MemoryValidationError,
        ),
        ({"category": "user_fact", "content": "x" * 201}, MemoryValidationError),
        (
            {
                "category": "user_fact",
                "content": f"my api key is {DEFAULT_API_KEY}",
            },
            MemorySensitiveError,
        ),
        ({"category": "user_fact", "content": "   "}, MemoryValidationError),
    ]:
        try:
            service.store_autonomous_chat_memory(
                subject=None,
                confidence=0.7,
                conversation_id=conversation_id,
                message_id="msg-invalid",
                **kwargs,
            )
        except error_type:
            pass
        else:
            raise AssertionError(f"Invalid autonomous memory accepted: {kwargs}")

    active = service.list(source="assistant_inferred", status="active")[0]
    assert {item["id"] for item in active} == {replacement["id"]}


def test_explicit_chat_intent_is_conservative_and_categorized(tmp_path):
    assert extract_explicit_memory_intent("I prefer dark mode.") is None
    assert extract_explicit_memory_intent("What do I like?") is None
    draft = extract_explicit_memory_intent("Remember that I prefer dark mode.")
    assert draft == {
        "category": "user_preference",
        "content": "I prefer dark mode.",
    }
    procedural = extract_explicit_memory_intent(
        "Don't forget: when I ask for code, always include tests."
    )
    assert procedural is not None
    assert procedural["category"] == "procedural_preference"
    project = extract_explicit_memory_intent(
        "Note to self: my project is called ATHENA."
    )
    assert project is not None
    assert project["category"] == "project_goal"
    assert extract_explicit_memory_intent(
        "Save this to memory: synthetic fact about a test user."
    ) == {
        "category": "user_fact",
        "content": "synthetic fact about a test user.",
    }


def test_memory_api_auth_validation_correction_conflict_delete_export(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings=settings, provider=MockProvider())
    with TestClient(app) as client:
        assert client.get("/memories").status_code == 401
        assert client.get("/memories/export").status_code == 401
        assert (
            client.post(
                "/memories",
                json={"category": "user_fact", "content": "Synthetic fact"},
            ).status_code
            == 401
        )
        _authenticated(client)

        created = client.post(
            "/memories",
            json={
                "category": "user_fact",
                "content": "Synthetic city is Pune.",
                "subject": "city",
                "confidence": 0.9,
            },
        )
        assert created.status_code == 201
        first = created.json()["memory"]
        assert first["source"] == "user_explicit"
        assert first["created_at"]

        corrected = client.put(
            f"/memories/{first['id']}",
            json={"content": "Synthetic city is Mumbai."},
        )
        assert corrected.status_code == 200
        corrected_body = corrected.json()["memory"]
        assert corrected_body["content"] == "Synthetic city is Mumbai."
        assert corrected_body["source"] == "memory_correction"

        fetched = client.get(f"/memories/{first['id']}")
        assert fetched.status_code == 200
        assert [item["action"] for item in fetched.json()["history"]] == [
            "created",
            "corrected",
        ]

        replacement = client.post(
            "/memories",
            json={
                "category": "user_fact",
                "content": "Synthetic city is Delhi.",
                "subject": "city",
            },
        )
        assert replacement.status_code == 201
        replacement_id = replacement.json()["memory"]["id"]
        old = client.get(f"/memories/{first['id']}").json()["memory"]
        assert old["status"] == "superseded"
        assert old["superseded_by"] == replacement_id

        listed = client.get("/memories", params={"query": "Delhi"}).json()
        assert listed["total"] == 1
        assert listed["memories"][0]["id"] == replacement_id
        assert client.get(
            "/memories", params={"category": "unknown"}
        ).json()["error"]["code"] == "invalid_memory"

        rejected = client.post(
            "/memories",
            json={
                "category": "user_fact",
                "content": f"My API key is {DEFAULT_API_KEY}",
            },
        )
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "sensitive_memory_rejected"
        assert DEFAULT_API_KEY not in rejected.text

        exported = client.get("/memories/export")
        assert exported.status_code == 200
        assert "attachment" in exported.headers["content-disposition"]
        export_body = exported.json()
        assert len(export_body["memories"]) == 2
        assert export_body["history"]

        deleted = client.delete(f"/memories/{first['id']}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True
        assert client.get(f"/memories/{first['id']}").status_code == 404
        assert client.delete(f"/memories/{first['id']}").status_code == 404

        missing_update = client.put(
            "/memories/missing", json={"content": "Synthetic"}
        )
        assert missing_update.status_code == 404
        assert missing_update.json()["error"]["code"] == "memory_not_found"

        invalid = client.post(
            "/memories",
            json={"category": "invalid", "content": "Synthetic"},
        )
        assert invalid.status_code == 422

        blocked_delete = client.delete(
            f"/memories/{replacement_id}",
            headers={"Origin": "https://evil.example"},
        )
        assert blocked_delete.status_code == 403


def test_memory_persists_across_restart_and_model_switch_identity_consistent(
    tmp_path,
):
    settings = make_settings(tmp_path)
    registry_path = _write_registry(tmp_path)
    registry = ModelRegistry.load(registry_path)
    providers = {
        "alpha": MockProvider(name="groq", model="alpha-model", chunks=["alpha"]),
        "beta": MockProvider(name="gemini", model="beta-model", chunks=["beta"]),
    }
    app = create_app(
        settings=settings, model_registry=registry, providers=providers
    )
    with TestClient(app) as client:
        _authenticated(client)
        conversation_id = _create_conversation(client)

        created = client.post(
            "/memories",
            json={
                "category": "user_preference",
                "content": "I prefer Neovim as my coding editor.",
            },
        )
        assert created.status_code == 201

        first = _send(
            client,
            conversation_id,
            "Which coding editor do I prefer?",
        )
        assert first.status_code == 200
        assert first.json()["assistant_message"]["model_key"] == "alpha"

        switched = client.put(
            f"/conversations/{conversation_id}/override",
            json={"model_key": "beta"},
        )
        assert switched.status_code == 200
        second = _send(
            client,
            conversation_id,
            "Which coding editor do I prefer?",
        )
        assert second.status_code == 200
        assert second.json()["assistant_message"]["model_key"] == "beta"

        alpha_messages = providers["alpha"].calls[0]["messages"]
        beta_messages = providers["beta"].calls[0]["messages"]
        alpha_identity = [
            message["content"]
            for message in alpha_messages
            if message["role"] == "system"
            and "regardless of the model or provider" in message["content"]
        ]
        beta_identity = [
            message["content"]
            for message in beta_messages
            if message["role"] == "system"
            and "regardless of the model or provider" in message["content"]
        ]
        assert len(alpha_identity) == 1
        assert alpha_identity == beta_identity
        assert "Neovim" in "\n".join(
            message["content"]
            for message in beta_messages
            if message["role"] == "system"
        )

        # Explicit memory request is extracted only for clear intent.
        explicit = _send(
            client,
            conversation_id,
            "Remember that I prefer concise answers.",
        )
        assert explicit.status_code == 200
        extracted = client.get(
            "/memories", params={"source": "chat_explicit"}
        ).json()
        assert extracted["total"] == 1
        assert extracted["memories"][0]["content"] == "I prefer concise answers."

        secret = _send(
            client,
            conversation_id,
            f"Remember that my API key is {DEFAULT_API_KEY}",
        )
        assert secret.status_code == 200
        assert client.get(
            "/memories", params={"query": DEFAULT_API_KEY}
        ).json()["total"] == 0

    # Restart with a fresh provider/model and verify memory and identity remain.
    reopened_providers = {
        "alpha": MockProvider(
            name="groq", model="restarted-alpha", chunks=["restarted"]
        ),
        "beta": MockProvider(
            name="gemini", model="restarted-beta", chunks=["restarted"]
        ),
    }
    reopened_registry = ModelRegistry.load(registry_path)
    reopened_app = create_app(
        settings=settings,
        model_registry=reopened_registry,
        providers=reopened_providers,
    )
    with TestClient(reopened_app) as client:
        _authenticated(client)
        listed = client.get("/memories", params={"query": "Neovim"}).json()
        assert listed["total"] == 1
        copy_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = _send(client, copy_id, "Which coding editor do I prefer?")
        assert response.status_code == 200
        messages = reopened_providers["alpha"].calls[0]["messages"]
        assert any(
            "regardless of the model or provider" in message["content"]
            for message in messages
            if message["role"] == "system"
        )
        assert any(
            "Neovim" in message["content"]
            for message in messages
            if message["role"] == "system"
        )


def test_long_conversation_stores_compact_summary_and_bounds_history(tmp_path):
    settings = make_settings(tmp_path, chat_max_history_messages=2)
    provider = MockProvider(["Synthetic reply"])
    app = create_app(settings=settings, provider=provider)
    with TestClient(app) as client:
        _authenticated(client)
        conversation_id = _create_conversation(client)
        for index in range(3):
            response = _send(
                client,
                conversation_id,
                f"Synthetic message number {index}",
            )
            assert response.status_code == 200

        summaries = client.get(
            "/memories", params={"category": "episodic_summary"}
        ).json()
        assert summaries["total"] == 1
        summary = summaries["memories"][0]
        assert summary["source"] == "conversation_summary"
        assert summary["subject"] == f"conversation_summary:{conversation_id}"
        assert "Compact summary" in summary["content"]

        final_messages = provider.calls[-1]["messages"]
        summary_messages = [
            message["content"]
            for message in final_messages
            if message["role"] == "system"
            and "Compact summary of earlier messages" in message["content"]
        ]
        assert len(summary_messages) == 1
        memory_messages = [
            message["content"]
            for message in final_messages
            if message["role"] == "system"
            and "Relevant saved user memories" in message["content"]
        ]
        # The current conversation summary is injected once, not duplicated by
        # relevant-memory retrieval.
        assert memory_messages == []
        history_messages = [
            message
            for message in final_messages
            if message["role"] in {"user", "assistant"}
        ]
        # Two recent history messages plus the current user message.
        assert len(history_messages) == 3
        assert history_messages[-1]["content"] == "Synthetic message number 2"

        # Deleting the stored summary does not delete conversation history.
        deleted = client.delete(f"/memories/{summary['id']}")
        assert deleted.status_code == 200
        conversation_messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert len(conversation_messages) == 6


def test_summary_is_deterministic_and_bounded():
    messages = [
        {"role": "user", "content": "Synthetic question " + ("x" * 500)},
        {"role": "assistant", "content": "Synthetic answer"},
    ]
    summary = summarize_messages(messages, total_older_count=12, max_chars=300)
    assert "12 earlier completed message(s)" in summary
    assert len(summary) <= 300
    assert summarize_messages([]) == ""
