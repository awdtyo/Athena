"""Phase 1 UX tests: durable jobs, reattach, cancel, idempotency, drafts."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.helpers import MockProvider, login, make_settings


def _parse_events(text: str) -> list[tuple[int | None, str, dict]]:
    events: list[tuple[int | None, str, dict]] = []
    for block in text.strip().split("\n\n"):
        event_id = None
        event_name = None
        data = None
        for line in block.splitlines():
            if line.startswith("id: "):
                event_id = int(line[4:])
            elif line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event_name is not None and data is not None:
            events.append((event_id, event_name, data))
    return events


def _conversation(client: TestClient) -> str:
    return client.post("/conversations", json={}).json()["conversation"]["id"]


def test_stream_events_have_sequence_and_can_be_reattached(tmp_path: Path) -> None:
    app = create_app(settings=make_settings(tmp_path), provider=MockProvider(["Hi"]))
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "hello", "stream": True},
        )
        assert response.status_code == 200
        events = _parse_events(response.text)
        assert [name for _, name, _ in events] == ["start", "delta", "done"]
        assert [eid for eid, _, _ in events] == [1, 2, 3]
        assert [data["seq"] for _, _, data in events] == [1, 2, 3]
        assistant_id = events[-1][2]["assistant_message"]["id"]

        reattached = client.get(
            f"/conversations/{conversation_id}/messages/{assistant_id}/events"
        )
        assert reattached.status_code == 200
        again = _parse_events(reattached.text)
        assert [name for _, name, _ in again] == ["start", "delta", "done"]

        partial = client.get(
            f"/conversations/{conversation_id}/messages/{assistant_id}/events",
            headers={"Last-Event-ID": "1"},
        )
        assert [eid for eid, _, _ in _parse_events(partial.text)] == [2, 3]

        missing = client.get(
            f"/conversations/{conversation_id}/messages/nope/events"
        )
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "message_not_found"


def test_idempotency_key_returns_same_turn_for_non_stream_and_stream(
    tmp_path: Path,
) -> None:
    provider = MockProvider(["Reply"])
    app = create_app(settings=make_settings(tmp_path), provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        first = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "hello",
                "stream": False,
                "idempotency_key": "key-1",
            },
        )
        assert first.status_code == 200
        second = client.post(
            f"/conversations/{conversation_id}/messages",
            json={
                "content": "hello",
                "stream": False,
                "idempotency_key": "key-1",
            },
        )
        assert second.status_code == 200
        assert (
            second.json()["user_message"]["id"]
            == first.json()["user_message"]["id"]
        )
        assert (
            second.json()["assistant_message"]["id"]
            == first.json()["assistant_message"]["id"]
        )
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert len(messages) == 2
        assert len(provider.calls) == 1

        # A streamed duplicate with the same key replays the stored job.
        stream_conv = _conversation(client)
        started = client.post(
            f"/conversations/{stream_conv}/messages",
            json={
                "content": "streamed",
                "stream": True,
                "idempotency_key": "key-2",
            },
        )
        assert started.status_code == 200
        started_events = _parse_events(started.text)
        duplicate = client.post(
            f"/conversations/{stream_conv}/messages",
            json={
                "content": "streamed",
                "stream": True,
                "idempotency_key": "key-2",
            },
        )
        assert duplicate.status_code == 200
        duplicate_events = _parse_events(duplicate.text)
        assert duplicate_events[-1][2]["assistant_message"]["id"] == (
            started_events[-1][2]["assistant_message"]["id"]
        )
        api_messages = client.get(
            f"/conversations/{stream_conv}/messages"
        ).json()["messages"]
        assert len(api_messages) == 2


def test_drafts_and_ui_state_persist_and_clear_on_send(tmp_path: Path) -> None:
    app = create_app(settings=make_settings(tmp_path), provider=MockProvider(["ok"]))
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        assert client.get(f"/conversations/{conversation_id}/draft").json() == {
            "draft": None
        }
        saved = client.put(
            f"/conversations/{conversation_id}/draft",
            json={"content": "unfinished thought"},
        )
        assert saved.status_code == 200
        assert saved.json()["draft"]["content"] == "unfinished thought"
        assert client.get(f"/conversations/{conversation_id}/draft").json()[
            "draft"
        ]["content"] == "unfinished thought"

        client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "send it", "stream": False},
        )
        assert client.get(f"/conversations/{conversation_id}/draft").json() == {
            "draft": None
        }
        cleared = client.put(
            f"/conversations/{conversation_id}/draft", json={"content": ""}
        )
        assert cleared.json() == {"draft": None}

        state = client.put(
            "/ui/state",
            json={
                "last_conversation_id": conversation_id,
                "scroll_offsets": {conversation_id: 120, "other": -5},
            },
        )
        assert state.status_code == 200
        loaded = client.get("/ui/state").json()
        assert loaded["last_conversation_id"] == conversation_id
        assert loaded["scroll_offsets"][conversation_id] == 120
        assert loaded["scroll_offsets"]["other"] == 0
        bad = client.put(
            "/ui/state", json={"last_conversation_id": "missing"}
        )
        assert bad.status_code == 404


def test_concurrency_limit_and_cancel_running_generation(tmp_path: Path) -> None:
    provider = MockProvider(["chunk"] * 20, delay=0.1)
    settings = make_settings(
        tmp_path, chat_max_concurrent_generations=1, llm_timeout_seconds=5.0
    )
    app = create_app(settings=settings, provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)

        async def start_job() -> dict:
            service = app.state.conversation_turns
            ctx = await service.prepare(
                conversation_id,
                "slow",
                task_category="everyday_conversation",
                temporary_model_key=None,
                tools_enabled=False,
            )
            job, started = app.state.chat_jobs.start_job(ctx)
            assert started
            return job

        job = client.portal.call(start_job)
        blocked = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "second", "stream": True},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "generation_limit_reached"

        cancelled = client.post(
            f"/conversations/{conversation_id}/messages/"
            f"{job['assistant_message_id']}/cancel"
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["cancelled"] is True
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assistant = next(
            m for m in messages if m["id"] == job["assistant_message_id"]
        )
        assert assistant["status"] == "cancelled"
        events = client.get(
            f"/conversations/{conversation_id}/messages/"
            f"{job['assistant_message_id']}/events"
        )
        assert events.status_code == 200
        parsed = _parse_events(events.text)
        assert parsed[-1][1] == "cancelled"
        assert "seq" in parsed[-1][2]

        # Capacity is released after cancellation.
        allowed = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "now", "stream": True},
        )
        assert allowed.status_code == 200
        assert _parse_events(allowed.text)[-1][1] in {"done", "error"}


def test_startup_marks_stale_jobs_failed_with_error_event(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings=settings, provider=MockProvider(["unused"]))
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)
        _user, assistant = app.state.conversations.start_user_and_assistant_turn(
            conversation_id, "interrupted"
        )
        job = app.state.chat_jobs_repo.create_job(
            conversation_id=conversation_id,
            user_message_id="u",
            assistant_message_id=assistant["id"],
        )

    second = create_app(settings=settings, provider=MockProvider(["unused"]))
    with TestClient(second) as client:
        assert login(client).status_code == 200
        recovered = second.state.chat_jobs_repo.get_job(job["id"])
        assert recovered is not None
        assert recovered["status"] == "failed"
        assert recovered["error_code"] == "generation_interrupted"
        events = client.get(
            f"/conversations/{conversation_id}/messages/{assistant['id']}/events"
        )
        parsed = _parse_events(events.text)
        assert parsed[-1][1] == "error"
        assert parsed[-1][2]["code"] == "generation_interrupted"
        message = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"][-1]
        assert message["status"] == "error"


def test_incremental_partial_text_is_persisted_while_running(
    tmp_path: Path,
) -> None:
    provider = MockProvider(["part1", "part2"], delay=0.2)
    settings = make_settings(tmp_path, llm_timeout_seconds=5.0)
    app = create_app(settings=settings, provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = _conversation(client)

        async def start_job() -> dict:
            service = app.state.conversation_turns
            ctx = await service.prepare(
                conversation_id,
                "slow text",
                task_category="everyday_conversation",
                temporary_model_key=None,
                tools_enabled=False,
            )
            job, _ = app.state.chat_jobs.start_job(ctx)
            return job

        job = client.portal.call(start_job)
        deadline = time.time() + 3
        partial = ""
        while time.time() < deadline:
            current = app.state.conversations.get_message(
                job["assistant_message_id"]
            )
            if current and current["content"]:
                partial = current["content"]
                break
            time.sleep(0.05)
        assert partial == "part1"
        # Wait for completion so the job does not leak into teardown.
        deadline = time.time() + 5
        while time.time() < deadline:
            current_job = app.state.chat_jobs_repo.get_job(job["id"])
            if current_job and current_job["status"] != "running":
                break
            time.sleep(0.05)
        assert app.state.chat_jobs_repo.get_job(job["id"])["status"] == "complete"
