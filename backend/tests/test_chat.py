"""Conversation persistence and streaming/non-streaming chat tests."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.llm.base import ProviderAuthenticationError
from backend.tests.helpers import (
    MockProvider,
    PartialThenHangProvider,
    login,
    make_settings,
)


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


def test_conversation_crud_and_streaming_chat(authed_client, provider):
    created = authed_client.post("/conversations", json={"title": "Synthetic chat"})
    assert created.status_code == 201
    conversation_id = created.json()["conversation"]["id"]

    listed = authed_client.get("/conversations")
    assert listed.status_code == 200
    assert any(
        item["id"] == conversation_id for item in listed.json()["conversations"]
    )
    assert authed_client.get(f"/conversations/{conversation_id}").status_code == 200
    assert (
        authed_client.get(f"/conversations/{conversation_id}/messages").json()[
            "messages"
        ]
        == []
    )

    response = authed_client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "Synthetic hello", "stream": True},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(response.text)
    assert [name for name, _ in events] == ["start", "delta", "delta", "done"]
    assert events[1][1]["text"] == "Hello"
    assert events[2][1]["text"] == " world"
    assistant = events[3][1]["assistant_message"]
    assert assistant["content"] == "Hello world"
    assert assistant["status"] == "complete"

    assert len(provider.calls) == 1
    assert provider.calls[0]["messages"][-1] == {
        "role": "user",
        "content": "Synthetic hello",
    }
    messages = authed_client.get(
        f"/conversations/{conversation_id}/messages"
    ).json()["messages"]
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[1]["content"] == "Hello world"
    assert messages[1]["status"] == "complete"


def test_non_streaming_chat_and_system_prompt(tmp_path):
    prompt_file = tmp_path / "system_prompt.md"
    prompt_file.write_text("Synthetic system prompt.", encoding="utf-8")
    settings = make_settings(tmp_path, system_prompt_file=prompt_file)
    provider = MockProvider(["Synthetic ", "reply"])
    app = create_app(settings=settings, provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic question", "stream": False},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["assistant_message"]["content"] == "Synthetic reply"
        assert body["user_message"]["content"] == "Synthetic question"
    assert provider.calls[0]["messages"][0] == {
        "role": "system",
        "content": "Synthetic system prompt.",
    }


def test_messages_persist_across_backend_restart(tmp_path):
    settings = make_settings(tmp_path)
    first_app = create_app(settings=settings, provider=MockProvider(["Persisted"]))
    with TestClient(first_app) as client:
        assert login(client).status_code == 200
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic persisted message", "stream": False},
        )
        assert response.status_code == 200

    second_app = create_app(settings=settings, provider=MockProvider(["Unused"]))
    with TestClient(second_app) as client:
        assert login(client).status_code == 200
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert [message["content"] for message in messages] == [
            "Synthetic persisted message",
            "Persisted",
        ]


def test_provider_not_configured_reports_clear_state_and_does_not_fabricate(tmp_path):
    settings = make_settings(tmp_path, llm_api_key=None)
    app = create_app(settings=settings, provider=None)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["status"] == "not_ready"
        assert ready.json()["checks"]["llm_provider"]["configured"] is False
        assert (
            ready.json()["checks"]["llm_provider"]["reason"]
            == "missing_provider_credentials"
        )

        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic hello", "stream": True},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "provider_not_configured"
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert messages == []


def test_streaming_timeout_saves_partial_error(tmp_path):
    settings = make_settings(tmp_path, llm_timeout_seconds=0.05)
    app = create_app(settings=settings, provider=PartialThenHangProvider())
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic slow question", "stream": True},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == ["start", "delta", "error"]
        assert events[1][1]["text"] == "partial"
        assert events[2][1]["code"] == "provider_timeout"
        assistant_id = events[2][1]["assistant_message_id"]
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assistant = next(m for m in messages if m["id"] == assistant_id)
        assert assistant["content"] == "partial"
        assert assistant["status"] == "error"


def test_provider_errors_return_safe_codes(tmp_path):
    provider = MockProvider(error=ProviderAuthenticationError())
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic failing question", "stream": False},
        )
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "provider_auth_failed"

        stream_response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic failing question", "stream": True},
        )
        assert stream_response.status_code == 200
        events = _parse_sse(stream_response.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "provider_auth_failed"


def test_message_validation_and_not_found(authed_client):
    conversation_id = authed_client.post("/conversations", json={}).json()[
        "conversation"
    ]["id"]
    empty = authed_client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": "   ", "stream": False},
    )
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "invalid_message"
    missing = authed_client.post(
        "/conversations/does-not-exist/messages",
        json={"content": "hello", "stream": False},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "conversation_not_found"


def test_manual_model_cooldown_returns_409_without_partial_messages(tmp_path):
    provider = MockProvider(chunks=["ok"])
    app = create_app(
        settings=make_settings(tmp_path, llm_api_key="x"), provider=provider
    )
    with TestClient(app) as client:
        assert login(client).status_code == 200
        model_key = app.state.model_router.registry.models[0].key
        assert (
            client.put(
                "/intelligence/mode",
                json={"mode": "manual", "manual_model_key": model_key},
            ).status_code
            == 200
        )
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        app.state.routing_repo.record_failure(
            model_key, "provider_rate_limited", 600
        )
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "search the web", "stream": True},
        )
        assert response.status_code == 409
        error = response.json()["error"]
        assert error["code"] == "model_unavailable"
        assert "cooling down" in error["message"]
        assert client.get(f"/conversations/{conversation_id}/messages").json()[
            "messages"
        ] == []
