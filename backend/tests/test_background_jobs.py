"""Focused tests for explicit durable background chat tasks."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from backend.llm.base import ToolCall, ToolCallEvent
from backend.tests.helpers import MockProvider, login
from backend.tests.phase6_helpers import phase6_client


def _conversation(client: Any) -> str:
    response = client.post("/conversations", json={})
    assert response.status_code in {200, 201}, response.text
    return response.json()["conversation"]["id"]


def _send(client: Any, conversation_id: str, content: str, *, stream: bool = False):
    return client.post(
        f"/conversations/{conversation_id}/messages",
        json={"content": content, "stream": stream},
    )


def _start(client: Any, conversation_id: str, goal: str) -> dict[str, Any]:
    response = _send(client, conversation_id, f"/background {goal}")
    assert response.status_code == 200, response.text
    jobs = response.json()["background_jobs"]
    assert len(jobs) == 1
    return jobs[0]


def _call_event(name: str, arguments: dict[str, Any], call_id: str = "call_bg_1"):
    return ToolCallEvent(
        ToolCall(id=call_id, name=name, arguments=json.dumps(arguments))
    )


def _job(client: Any, job_id: str) -> dict[str, Any] | None:
    return client.app.state.background_jobs.jobs.get(job_id)


def _wait_for_status(
    client: Any,
    job_id: str,
    statuses: set[str] | tuple[str, ...],
    *,
    timeout: float = 5.0,
) -> dict[str, Any]:
    expected = set(statuses)
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        last = _job(client, job_id)
        if last is not None and last["status"] in expected:
            return last
        time.sleep(0.02)
    raise AssertionError(
        f"Background job {job_id} did not reach {expected}; "
        f"last status={last and last.get('status')}"
    )


def _parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.strip().split("\n\n"):
        event_name: str | None = None
        data: str | None = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = line[len("data: ") :]
        if event_name is not None and data is not None:
            events.append((event_name, json.loads(data)))
    return events


def _notifications(client: Any) -> list[dict[str, Any]]:
    response = client.get("/notifications")
    assert response.status_code == 200, response.text
    return response.json()["notifications"]


def _background_notifications(
    client: Any, kind: str | None = None
) -> list[dict[str, Any]]:
    items = [
        item
        for item in _notifications(client)
        if str(item.get("kind") or "").startswith("background_")
    ]
    if kind is not None:
        items = [item for item in items if item.get("kind") == kind]
    return items


def _set_job(path: Path, job_id: str, **fields: Any) -> None:
    sets = ", ".join(f"{key} = ?" for key in fields)
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute(
                f"UPDATE background_jobs SET {sets} WHERE id = ?",
                (*fields.values(), job_id),
            )
    finally:
        conn.close()


def test_background_task_completes_results_notifications_and_privacy(tmp_path):
    provider = MockProvider(
        responses=[["Synthetic background completion SECRET_RESULT_MARKER."]]
    )
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        created = _start(
            client, conversation_id, "Summarize SECRET_GOAL_MARKER notes"
        )
        job_id = created["id"]
        assert created["goal"] == "Summarize SECRET_GOAL_MARKER notes"
        assert created["status"] in {"queued", "running", "completed"}

        completed = _wait_for_status(client, job_id, {"completed", "failed"})
        assert completed["status"] == "completed"
        assert completed["result"] == (
            "Synthetic background completion SECRET_RESULT_MARKER."
        )

        status = _send(client, conversation_id, "/background status")
        assert status.status_code == 200
        status_jobs = status.json()["background_jobs"]
        assert status_jobs[0]["id"] == job_id
        assert status_jobs[0]["status"] == "completed"
        assert status_jobs[0]["result"] == completed["result"]

        # The final assistant placeholder is updated in place.
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        final_message = next(
            message
            for message in messages
            if message["id"] == completed["assistant_message_id"]
        )
        assert final_message["role"] == "assistant"
        assert final_message["content"] == completed["result"]

        # Provider saw the task goal, not the slash command wrapper.
        assert len(provider.calls) == 1
        user_messages = [
            message
            for message in provider.calls[0]["messages"]
            if message.get("role") == "user"
        ]
        assert user_messages[-1]["content"] == "Summarize SECRET_GOAL_MARKER notes"

        notifications = _background_notifications(client)
        kinds = {item["kind"] for item in notifications}
        assert "background_started" in kinds
        assert "background_completed" in kinds
        started = _background_notifications(client, "background_started")[0]
        completed_note = _background_notifications(client, "background_completed")[0]
        assert started["channel_state"] == "skipped"
        assert completed_note["channel_state"] != "skipped"
        assert completed_note["action_target"] == "chat"
        assert completed_note["action_label"] == "Open chat"
        for item in notifications:
            text = f"{item.get('title') or ''} {item.get('body') or ''}"
            assert "SECRET_GOAL_MARKER" not in text
            assert "SECRET_RESULT_MARKER" not in text
            assert "Summarize" not in text

        # Internal agent state and credentials are not exposed by the API.
        serialized = json.dumps(status.json())
        for forbidden in (
            "messages_json",
            "state_json",
            "pending_json",
            "gsk_testkey_1234567890",
        ):
            assert forbidden not in serialized


def test_background_command_validation_auth_and_scope(tmp_path):
    provider = MockProvider(chunks=["Delayed completion"], delay=0.5)
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        other_conversation = _conversation(client)

        empty = _send(client, conversation_id, "/background")
        assert empty.status_code == 422
        assert empty.json()["error"]["code"] == "invalid_background_command"
        assert "/background <task>" in empty.json()["error"]["message"]

        overlong = _send(
            client, conversation_id, "/background " + ("x" * 9000)
        )
        assert overlong.status_code == 422
        assert overlong.json()["error"]["code"] == "message_too_long"

        invalid_id = _send(
            client, conversation_id, "/background status not-a-job-id"
        )
        assert invalid_id.status_code == 422
        assert invalid_id.json()["error"]["code"] == "invalid_job_id"

        missing_retry_id = _send(
            client, conversation_id, "/background retry"
        )
        assert missing_retry_id.status_code == 422
        assert (
            missing_retry_id.json()["error"]["code"]
            == "invalid_background_command"
        )

        no_jobs = _send(client, conversation_id, "/background status")
        assert no_jobs.status_code == 200
        assert no_jobs.json()["background_jobs"] == []
        assert "No background tasks" in no_jobs.json()["assistant_message"]["content"]

        no_cancel = _send(client, conversation_id, "/background cancel")
        assert no_cancel.status_code == 409
        assert no_cancel.json()["error"]["code"] == "no_active_background_job"

        missing_job = _send(
            client, conversation_id, f"/background retry {uuid4()}"
        )
        assert missing_job.status_code == 404
        assert missing_job.json()["error"]["code"] == "background_job_not_found"

        # Auth is required for background commands.
        client.cookies.clear()
        unauthenticated = _send(client, conversation_id, "/background hello")
        assert unauthenticated.status_code == 401
        assert login(client).status_code == 200

        created = _start(client, conversation_id, "First active task")
        job_id = created["id"]
        _wait_for_status(client, job_id, {"running", "queued"})

        conflict = _send(client, conversation_id, "/background second task")
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "background_job_exists"

        # Cross-conversation job ids are hidden.
        cross_status = _send(
            client, other_conversation, f"/background status {job_id}"
        )
        assert cross_status.status_code == 404
        assert (
            cross_status.json()["error"]["code"] == "background_job_not_found"
        )
        cross_cancel = _send(
            client, other_conversation, f"/background cancel {job_id}"
        )
        assert cross_cancel.status_code == 404
        cross_retry = _send(
            client, other_conversation, f"/background retry {job_id}"
        )
        assert cross_retry.status_code == 404

        cancelled = _send(client, conversation_id, "/background cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["background_jobs"][0]["status"] == "cancelled"

        # Explicit cancellation of a terminal job is a conflict.
        terminal_cancel = _send(
            client, conversation_id, f"/background cancel {job_id}"
        )
        assert terminal_cancel.status_code == 409
        assert terminal_cancel.json()["error"]["code"] == "background_job_not_active"


def test_background_approval_pause_ttl_approve_and_execute(tmp_path):
    provider = MockProvider(
        responses=[
            [
                _call_event(
                    "create_task",
                    {"title": "Synthetic background approved task"},
                )
            ],
            ["Synthetic completion after approval."],
        ]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        settings_overrides={
            "background_approval_ttl_seconds": 7200,
            "tool_approval_ttl_seconds": 600,
        },
    ) as client:
        conversation_id = _conversation(client)
        created = _start(
            client,
            conversation_id,
            "Create task SECRET_APPROVAL_GOAL for the project.",
        )
        job_id = created["id"]
        waiting = _wait_for_status(
            client, job_id, {"waiting_approval", "failed"}
        )
        assert waiting["status"] == "waiting_approval"
        approval_id = waiting["approval_id"]
        assert approval_id
        assert len(provider.calls) == 1
        assert client.get("/tasks").json()["total"] == 0

        approval = client.get(
            f"/tools/approvals/{approval_id}"
        ).json()["approval"]
        created_at = datetime.fromisoformat(
            approval["created_at"].replace("Z", "+00:00")
        )
        expires_at = datetime.fromisoformat(
            approval["expires_at"].replace("Z", "+00:00")
        )
        ttl = (expires_at - created_at).total_seconds()
        assert 7190 <= ttl <= 7210
        assert ttl > client.test_settings.tool_approval_ttl_seconds

        approval_notes = _background_notifications(
            client, "background_approval"
        )
        assert len(approval_notes) == 1
        note = approval_notes[0]
        assert note["channel_state"] != "skipped"
        assert note["action_target"] == "chat"
        for text in (note["title"], note["body"]):
            assert "SECRET_APPROVAL_GOAL" not in text
            assert "Synthetic background approved task" not in text
            assert "Create task" not in text

        approved = client.post(f"/tools/approvals/{approval_id}/approve")
        assert approved.status_code == 200
        assert approved.json()["approval"]["status"] == "approved"
        assert _job(client, job_id)["status"] == "waiting_approval"

        executed = client.post(f"/tools/approvals/{approval_id}/execute")
        assert executed.status_code == 200, executed.text
        body = executed.json()
        assert body["background_job"]["status"] in {"queued", "running"}
        assert body["approval"]["status"] == "approved"

        completed = _wait_for_status(client, job_id, {"completed", "failed"})
        assert completed["status"] == "completed"
        assert completed["result"] == "Synthetic completion after approval."
        assert len(provider.calls) == 2
        tasks = client.get("/tasks").json()
        assert tasks["total"] == 1
        assert tasks["tasks"][0]["title"] == "Synthetic background approved task"

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        final_message = next(
            message
            for message in messages
            if message["id"] == completed["assistant_message_id"]
        )
        assert final_message["content"] == "Synthetic completion after approval."

        # A completed approval cannot be executed twice.
        repeat = client.post(f"/tools/approvals/{approval_id}/execute")
        assert repeat.status_code == 409
        assert repeat.json()["error"]["code"] == "tool_approval_already_used"


def test_background_approval_reject_cancels_entire_job(tmp_path):
    provider = MockProvider(
        responses=[
            [
                _call_event(
                    "create_task",
                    {"title": "Synthetic background rejected task"},
                )
            ]
        ]
    )
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Create a rejected task")
        job_id = created["id"]
        waiting = _wait_for_status(client, job_id, {"waiting_approval"})
        approval_id = waiting["approval_id"]

        rejected = client.post(f"/tools/approvals/{approval_id}/reject")
        assert rejected.status_code == 200, rejected.text
        body = rejected.json()
        assert body["approval"]["status"] == "rejected"
        assert body["background_job"]["status"] == "cancelled"
        assert body["background_job"]["error_code"] == "approval_rejected"

        current = _job(client, job_id)
        assert current["status"] == "cancelled"
        assert current["error_code"] == "approval_rejected"
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        placeholder = next(
            message
            for message in messages
            if message["id"] == current["assistant_message_id"]
        )
        assert placeholder["content"] == (
            "Background task cancelled because the approval was rejected."
        )
        assert len(provider.calls) == 1
        assert client.get("/tasks").json()["total"] == 0
        notes = _background_notifications(client, "background_failed")
        assert len(notes) == 1
        assert notes[0]["channel_state"] != "skipped"


def test_background_approval_expiry_stops_job_without_continuing(tmp_path):
    provider = MockProvider(
        responses=[
            [
                _call_event(
                    "create_task",
                    {"title": "Synthetic expiring background task"},
                )
            ]
        ]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        settings_overrides={"background_approval_ttl_seconds": 30},
    ) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Create an expiring task")
        job_id = created["id"]
        waiting = _wait_for_status(client, job_id, {"waiting_approval"})
        approval_id = waiting["approval_id"]

        future = datetime.now(timezone.utc) + timedelta(minutes=5)
        client.app.state.tools._now_fn = lambda: future
        expired_count = client.app.state.background_jobs.expire_waiting_approvals()
        assert expired_count == 1

        current = _job(client, job_id)
        assert current["status"] == "failed"
        assert current["error_code"] == "approval_expired"
        assert current["approval_id"] == approval_id
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        placeholder = next(
            message
            for message in messages
            if message["id"] == current["assistant_message_id"]
        )
        assert placeholder["content"] == (
            "Background task stopped because the approval request expired."
        )
        assert len(provider.calls) == 1
        assert client.get("/tasks").json()["total"] == 0
        notes = _background_notifications(client, "background_failed")
        assert len(notes) == 1
        assert notes[0]["channel_state"] != "skipped"

        # Expired approval can no longer be approved/executed or resume the job.
        approve = client.post(f"/tools/approvals/{approval_id}/approve")
        assert approve.status_code == 410
        assert approve.json()["error"]["code"] == "tool_approval_expired"
        execute = client.post(f"/tools/approvals/{approval_id}/execute")
        assert execute.status_code == 410
        assert execute.json()["error"]["code"] == "tool_approval_expired"
        assert _job(client, job_id)["status"] == "failed"
        assert len(provider.calls) == 1


def test_background_free_form_question_pause_answer_and_resume(tmp_path):
    question = "Which folder holds SECRET_QUESTION_MARKER data?"
    provider = MockProvider(
        responses=[
            [
                _call_event(
                    "ask_user",
                    {"question": question},
                    call_id="call_bg_question",
                )
            ],
            ["Synthetic completion after user answer."],
        ]
    )
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        created = _start(
            client, conversation_id, "Process private SECRET_GOAL data"
        )
        job_id = created["id"]
        waiting = _wait_for_status(
            client, job_id, {"waiting_user", "failed"}
        )
        assert waiting["status"] == "waiting_user"
        assert waiting["question"] == question
        assert len(provider.calls) == 1

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert any(
            message["role"] == "assistant" and question in message["content"]
            for message in messages
        )
        notes = _background_notifications(client, "background_question")
        assert len(notes) == 1
        assert notes[0]["channel_state"] != "skipped"
        for text in (notes[0]["title"], notes[0]["body"]):
            assert "SECRET_QUESTION_MARKER" not in text
            assert "SECRET_GOAL" not in text

        # Slash commands still take precedence over answering a question.
        status = _send(client, conversation_id, "/background status")
        assert status.status_code == 200
        assert status.json()["background_jobs"][0]["status"] == "waiting_user"
        assert _job(client, job_id)["status"] == "waiting_user"
        assert len(provider.calls) == 1

        # The next normal user message answers the pending question.
        answer = _send(
            client,
            conversation_id,
            "SECRET_ANSWER_MARKER is in the finance folder",
        )
        assert answer.status_code == 200, answer.text
        assert answer.json()["background_jobs"][0]["status"] in {
            "queued",
            "running",
        }
        completed = _wait_for_status(client, job_id, {"completed", "failed"})
        assert completed["status"] == "completed"
        assert completed["result"] == "Synthetic completion after user answer."
        assert completed["question"] is None
        assert len(provider.calls) == 2

        tool_messages = [
            message
            for message in provider.calls[1]["messages"]
            if message.get("role") == "tool"
            and message.get("name") == "ask_user"
        ]
        assert len(tool_messages) == 1
        assert "SECRET_ANSWER_MARKER" in tool_messages[0]["content"]

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        answer_users = [
            message
            for message in messages
            if message["role"] == "user"
            and message["content"]
            == "SECRET_ANSWER_MARKER is in the finance folder"
        ]
        assert len(answer_users) == 1
        assert any(
            message["role"] == "assistant"
            and "Answer received" in message["content"]
            for message in messages
        )
        final_message = next(
            message
            for message in messages
            if message["id"] == completed["assistant_message_id"]
        )
        assert final_message["content"] == "Synthetic completion after user answer."


def test_background_cancel_stops_running_job_and_is_idempotent_safe(tmp_path):
    provider = MockProvider(chunks=["Delayed synthetic completion"], delay=0.6)
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Cancel this running task")
        job_id = created["id"]
        _wait_for_status(client, job_id, {"running"})

        cancelled = _send(client, conversation_id, "/background cancel")
        assert cancelled.status_code == 200
        cancelled_job = cancelled.json()["background_jobs"][0]
        assert cancelled_job["status"] == "cancelled"
        assert cancelled_job["error_code"] == "cancelled_by_user"

        time.sleep(0.1)
        current = _job(client, job_id)
        assert current["status"] == "cancelled"
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        placeholder = next(
            message
            for message in messages
            if message["id"] == current["assistant_message_id"]
        )
        assert placeholder["content"] == "Background task cancelled."

        again = _send(client, conversation_id, "/background cancel")
        assert again.status_code == 409
        assert again.json()["error"]["code"] == "no_active_background_job"


def test_background_retry_failed_job_and_reject_invalid_retry(tmp_path):
    provider = MockProvider(
        responses=[
            [RuntimeError("Synthetic provider failure")],
            ["Synthetic retry success."],
        ]
    )
    with phase6_client(
        tmp_path,
        provider=provider,
        settings_overrides={"background_max_retries": 0},
    ) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Retry this failed task")
        job_id = created["id"]
        failed = _wait_for_status(client, job_id, {"failed"})
        assert failed["status"] == "failed"
        assert failed["error_code"] == "internal_error"
        assert len(provider.calls) == 1
        assert len(_background_notifications(client, "background_failed")) == 1

        retried = _send(
            client, conversation_id, f"/background retry {job_id}"
        )
        assert retried.status_code == 200, retried.text
        assert retried.json()["background_jobs"][0]["status"] in {
            "queued",
            "running",
        }
        completed = _wait_for_status(client, job_id, {"completed", "failed"})
        assert completed["status"] == "completed"
        assert completed["result"] == "Synthetic retry success."
        assert len(provider.calls) == 2
        assert len(_background_notifications(client, "background_completed")) == 1

        not_retryable = _send(
            client, conversation_id, f"/background retry {job_id}"
        )
        assert not_retryable.status_code == 409
        assert (
            not_retryable.json()["error"]["code"]
            == "background_job_not_retryable"
        )


@pytest.mark.parametrize("safe_phase", ["model", "tool_read"])
def test_background_restart_resumes_safe_running_job(tmp_path, safe_phase):
    job_id: str
    with phase6_client(
        tmp_path,
        provider=MockProvider(chunks=["Late synthetic result"], delay=5.0),
    ) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Resume safe background task")
        job_id = created["id"]
        _wait_for_status(client, job_id, {"running"})

    database_path = tmp_path / "data" / "athena.db"
    now = datetime.now(timezone.utc)
    _set_job(
        database_path,
        job_id,
        status="running",
        phase=safe_phase,
        pending_json=None,
        run_started_at=now.isoformat(),
        deadline_at=(now + timedelta(seconds=60)).isoformat(),
        elapsed_seconds=0.0,
        completed_at=None,
    )

    resumed_provider = MockProvider(
        responses=[["Synthetic result resumed after restart."]]
    )
    with phase6_client(tmp_path, provider=resumed_provider) as client:
        completed = _wait_for_status(
            client, job_id, {"completed", "failed", "needs_attention"}
        )
        assert completed["status"] == "completed"
        assert completed["result"] == "Synthetic result resumed after restart."
        assert len(resumed_provider.calls) == 1


def test_background_restart_keeps_waiting_paused_and_write_needs_attention(
    tmp_path,
):
    provider = MockProvider(
        responses=[
            [
                _call_event(
                    "create_task",
                    {"title": "Synthetic restart write task"},
                )
            ]
        ]
    )
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        created = _start(
            client, conversation_id, "Restart SECRET_WRITE_GOAL task"
        )
        job_id = created["id"]
        waiting = _wait_for_status(client, job_id, {"waiting_approval"})
        approval_id = waiting["approval_id"]

    # A waiting approval stays paused across restart; nothing runs.
    paused_provider = MockProvider(responses=[])
    with phase6_client(tmp_path, provider=paused_provider) as client:
        time.sleep(0.1)
        still_waiting = _job(client, job_id)
        assert still_waiting["status"] == "waiting_approval"
        assert still_waiting["approval_id"] == approval_id
        assert paused_provider.calls == []

    # Simulate a crash while a write action may have started but is uncertain.
    database_path = tmp_path / "data" / "athena.db"
    now = datetime.now(timezone.utc)
    _set_job(
        database_path,
        job_id,
        status="running",
        phase="tool_write",
        run_started_at=now.isoformat(),
        deadline_at=(now + timedelta(seconds=60)).isoformat(),
    )

    recovery_provider = MockProvider(responses=[])
    with phase6_client(tmp_path, provider=recovery_provider) as client:
        recovered = _wait_for_status(client, job_id, {"needs_attention"})
        assert recovered["status"] == "needs_attention"
        assert recovered["error_code"] == "interrupted_during_write"
        assert recovered["phase"] == "tool_write"
        assert recovered["pending_json"] is not None
        assert recovery_provider.calls == []
        assert client.get("/tasks").json()["total"] == 0

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        placeholder = next(
            message
            for message in messages
            if message["id"] == recovered["assistant_message_id"]
        )
        assert "interrupted during a write action" in placeholder["content"]

        notes = _background_notifications(
            client, "background_needs_attention"
        )
        assert len(notes) == 1
        # The notification is inserted durably with recovery; on this startup
        # the scheduler may mark it skipped because no push channel is set up.
        assert notes[0]["channel_state"] in {"pending", "skipped"}
        for text in (notes[0]["title"], notes[0]["body"]):
            assert "SECRET_WRITE_GOAL" not in text
            assert "Synthetic restart write task" not in text


def test_background_restart_waiting_question_paused_then_answers(tmp_path):
    question = "Which project should I summarize?"
    provider = MockProvider(
        responses=[
            [_call_event("ask_user", {"question": question}, call_id="call_q")]
        ]
    )
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Ask before summarizing")
        job_id = created["id"]
        _wait_for_status(client, job_id, {"waiting_user"})

    after_provider = MockProvider(
        responses=[["Synthetic completed after restart answer."]]
    )
    with phase6_client(tmp_path, provider=after_provider) as client:
        time.sleep(0.1)
        assert _job(client, job_id)["status"] == "waiting_user"
        assert after_provider.calls == []

        answer = _send(client, conversation_id, "Use the Athena project")
        assert answer.status_code == 200, answer.text
        completed = _wait_for_status(client, job_id, {"completed", "failed"})
        assert completed["status"] == "completed"
        assert completed["result"] == "Synthetic completed after restart answer."
        assert len(after_provider.calls) == 1


def test_background_concurrency_limit_and_conversation_exclusivity(tmp_path):
    provider = MockProvider(chunks=["Synthetic slow completion"], delay=0.25)
    with phase6_client(
        tmp_path,
        provider=provider,
        settings_overrides={"background_max_concurrent_jobs": 1},
    ) as client:
        first_conversation = _conversation(client)
        second_conversation = _conversation(client)

        first = _start(client, first_conversation, "First concurrency task")
        _wait_for_status(client, first["id"], {"running"})

        conflict = _send(
            client, first_conversation, "/background second same conversation"
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "background_job_exists"

        second = _start(client, second_conversation, "Second concurrency task")
        time.sleep(0.05)
        second_waiting = _job(client, second["id"])
        assert second_waiting["status"] == "queued"

        _wait_for_status(client, first["id"], {"completed"}, timeout=4.0)
        _wait_for_status(client, second["id"], {"completed"}, timeout=4.0)
        assert len(provider.calls) == 2


def test_background_step_and_runtime_limits_stop_cleanly(tmp_path):
    step_provider = MockProvider(
        responses=[
            [_call_event("list_tasks", {}, call_id="call_step_limit")],
        ]
    )
    with phase6_client(
        tmp_path / "steps",
        provider=step_provider,
        settings_overrides={
            "background_max_steps": 2,
            "background_max_retries": 0,
        },
    ) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Hit the step limit")
        stopped = _wait_for_status(client, created["id"], {"failed"})
        assert stopped["status"] == "failed"
        assert stopped["error_code"] == "step_limit_reached"
        assert stopped["steps_used"] >= stopped["max_steps"]
        assert len(step_provider.calls) == 1
        assert len(_background_notifications(client, "background_failed")) == 1

    runtime_provider = MockProvider(chunks=["Too slow"], delay=0.2)
    with phase6_client(
        tmp_path / "runtime",
        provider=runtime_provider,
        settings_overrides={
            "background_max_runtime_seconds": 0.05,
            "background_max_retries": 0,
        },
    ) as client:
        conversation_id = _conversation(client)
        created = _start(client, conversation_id, "Hit the runtime limit")
        stopped = _wait_for_status(
            client, created["id"], {"failed"}, timeout=4.0
        )
        assert stopped["status"] == "failed"
        assert stopped["error_code"] in {
            "background_timeout",
            "provider_timeout",
        }
        assert stopped["error_message"]
        assert len(_background_notifications(client, "background_failed")) == 1


def test_background_commands_stream_sse_response_with_jobs(tmp_path):
    provider = MockProvider(responses=[["Synthetic SSE completion."]])
    with phase6_client(tmp_path, provider=provider) as client:
        conversation_id = _conversation(client)
        response = _send(
            client, conversation_id, "/background SSE task", stream=True
        )
        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == ["start", "delta", "done"]
        start = events[0][1]
        delta = events[1][1]
        done = events[2][1]
        assert start["conversation_id"] == conversation_id
        assert "Background task started" in delta["text"]
        assert done["assistant_message"]["content"] == delta["text"]
        jobs = done["background_jobs"]
        assert len(jobs) == 1
        job_id = jobs[0]["id"]
        assert jobs[0]["goal"] == "SSE task"

        completed = _wait_for_status(client, job_id, {"completed", "failed"})
        assert completed["status"] == "completed"

        status_response = _send(
            client, conversation_id, "/background status", stream=True
        )
        assert status_response.status_code == 200
        status_events = _parse_sse(status_response.text)
        assert [name for name, _ in status_events] == ["start", "delta", "done"]
        status_done = status_events[2][1]
        assert status_done["background_jobs"][0]["id"] == job_id
        assert status_done["background_jobs"][0]["status"] == "completed"
