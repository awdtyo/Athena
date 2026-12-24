"""Streaming latency tests: live fan-out, coalesced persistence, progress."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from backend.app.chat_jobs import (
    EVENT_FLUSH_BATCH_SIZE,
    LIVE_EVENT_BUFFER_LIMIT,
    ChatJobManager,
)
from backend.app.chat_jobs_repository import ChatJobRepository
from backend.app.db import Database
from backend.app.time_utils import utc_now_iso
from backend.tests.helpers import make_settings


class ScriptedService:
    """Fake turn service yielding scripted events with optional gates."""

    def __init__(self, script: list[Any]) -> None:
        self.script = script

    async def stream_turn(self, ctx: Any):
        for item in self.script:
            if isinstance(item, asyncio.Event):
                await item.wait()
            elif callable(item):
                result = item()
                if asyncio.iscoroutine(result):
                    await result
            else:
                yield item

    @staticmethod
    def enrich_message(message: dict[str, Any]) -> dict[str, Any]:
        return message


class MessageRepository:
    """Minimal message repository for manager unit tests."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get_message(self, message_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    def update_message(
        self,
        message_id: str,
        *,
        content: str | None = None,
        status: str | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        current = self.get_message(message_id)
        if current is None:
            return {
                "id": message_id,
                "conversation_id": "conv-1",
                "role": "assistant",
                "content": content or "",
                "status": status or "error",
            }
        updates = {
            "content": content if content is not None else current["content"],
            "status": status if status is not None else current["status"],
            "updated_at": now,
        }
        allowed = {
            "model_key",
            "provider_id",
            "model_id",
            "route_mode",
            "task_category",
            "route_reason",
            "fallback_used",
        }
        for key, value in fields.items():
            if key in allowed:
                updates[key] = value
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    f"""
                    UPDATE messages
                    SET {", ".join(f"{key} = ?" for key in updates)}
                    WHERE id = ?
                    """,
                    (*updates.values(), message_id),
                )
        return self.get_message(message_id) or current


def _setup(tmp_path: Path, script: list[Any]):
    tmp_path.mkdir(parents=True, exist_ok=True)
    database = Database(tmp_path / "jobs.db")
    database.initialize()
    now = utc_now_iso()
    with database.connect() as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO conversations (id, title, created_at, updated_at)
                VALUES ('conv-1', 'Synthetic', ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO messages
                    (id, conversation_id, role, content, status,
                     created_at, updated_at)
                VALUES ('user-1', 'conv-1', 'user', 'hello', 'complete', ?, ?)
                """,
                (now, now),
            )
            conn.execute(
                """
                INSERT INTO messages
                    (id, conversation_id, role, content, status,
                     created_at, updated_at)
                VALUES ('assistant-1', 'conv-1', 'assistant', '',
                        'streaming', ?, ?)
                """,
                (now, now),
            )
    jobs_repo = ChatJobRepository(database)
    messages = MessageRepository(database)
    manager = ChatJobManager(
        settings=make_settings(tmp_path),
        service=ScriptedService(script),
        repository=messages,
        jobs_repository=jobs_repo,
    )
    ctx = SimpleNamespace(
        conversation_id="conv-1",
        assistant_id="assistant-1",
        user_message={"id": "user-1"},
    )
    return database, jobs_repo, messages, manager, ctx


async def _wait_until(predicate, timeout: float = 2.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() >= deadline:
            raise AssertionError("condition not reached before timeout")
        await asyncio.sleep(0.005)


def _done_event(text: str) -> tuple[str, dict[str, Any]]:
    return (
        "done",
        {
            "conversation_id": "conv-1",
            "user_message_id": "user-1",
            "assistant_message": {
                "id": "assistant-1",
                "conversation_id": "conv-1",
                "role": "assistant",
                "content": text,
                "status": "complete",
            },
        },
    )


def test_live_events_are_pushed_without_polling(tmp_path: Path) -> None:
    async def scenario() -> None:
        gate = asyncio.Event()
        script = [
            (
                "start",
                {
                    "conversation_id": "conv-1",
                    "user_message_id": "user-1",
                    "assistant_message_id": "assistant-1",
                },
            ),
            ("delta", {"text": "A"}),
            gate,
            ("delta", {"text": "B"}),
            _done_event("AB"),
        ]
        _database, jobs_repo, _messages, manager, ctx = _setup(tmp_path, script)
        job, started = manager.start_job(ctx)
        assert started
        try:
            list_calls = 0
            original_list = jobs_repo.list_events

            def counting_list(job_id: str, *, after_seq: int = 0):
                nonlocal list_calls
                list_calls += 1
                return original_list(job_id, after_seq=after_seq)

            jobs_repo.list_events = counting_list  # type: ignore[method-assign]

            received: list[tuple[int, str, dict[str, Any]]] = []

            async def consume_stream() -> None:
                async for item in manager.stream_events(job["id"]):
                    received.append(item)

            consumer = asyncio.create_task(consume_stream())
            await _wait_until(lambda: len(received) >= 2)
            assert [name for _, name, _ in received[:2]] == ["start", "delta"]
            assert received[1][2]["text"] == "A"
            assert received[1][2]["seq"] == 2
            # Live delivery did not need any SQLite polling reads.
            assert list_calls == 0

            gate.set()
            await asyncio.wait_for(consumer, timeout=2.0)
            assert [seq for seq, _, _ in received] == [1, 2, 3, 4]
            await _wait_until(
                lambda: (jobs_repo.get_job(job["id"]) or {}).get("status")
                == "complete"
            )
            assert received[3][2]["seq"] == 4
        finally:
            gate.set()
            await manager.shutdown()

    asyncio.run(scenario())


def test_replay_after_seq_then_live_has_no_gaps_or_duplicates(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        gate = asyncio.Event()
        script = [
            ("start", {"conversation_id": "conv-1"}),
            ("delta", {"text": "A"}),
            gate,
            ("delta", {"text": "B"}),
            _done_event("AB"),
        ]
        _database, jobs_repo, _messages, manager, ctx = _setup(tmp_path, script)
        job, started = manager.start_job(ctx)
        assert started
        try:
            channel = manager._channels[job["id"]]
            await _wait_until(lambda: len(channel.recent) >= 2)

            replay_received: list[tuple[int, str, dict[str, Any]]] = []
            all_received: list[tuple[int, str, dict[str, Any]]] = []

            async def consume(items: list, after_seq: int) -> None:
                async for item in manager.stream_events(
                    job["id"], after_seq=after_seq
                ):
                    items.append(item)

            replay_task = asyncio.create_task(consume(replay_received, 1))
            all_task = asyncio.create_task(consume(all_received, 0))
            await _wait_until(lambda: len(replay_received) >= 1)
            assert [seq for seq, _, _ in replay_received] == [2]

            gate.set()
            await asyncio.wait_for(
                asyncio.gather(replay_task, all_task), timeout=2.0
            )
            assert [seq for seq, _, _ in replay_received] == [2, 3, 4]
            assert [seq for seq, _, _ in all_received] == [1, 2, 3, 4]
            assert [name for _, name, _ in replay_received] == [
                "delta",
                "delta",
                "done",
            ]
            assert replay_received[0][2]["text"] == "A"
            assert replay_received[1][2]["text"] == "B"
        finally:
            gate.set()
            await manager.shutdown()

    asyncio.run(scenario())


def test_coalesced_persistence_writes_all_events_in_order_before_terminal(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        delta_count = EVENT_FLUSH_BATCH_SIZE * 3 + 7
        deltas = [
            ("delta", {"text": f"d{index}"}) for index in range(delta_count)
        ]
        script = [
            ("start", {"conversation_id": "conv-1"}),
            *deltas,
            _done_event("all"),
        ]
        _database, jobs_repo, messages, manager, ctx = _setup(tmp_path, script)
        batch_calls: list[tuple[int, tuple[str, str] | None]] = []
        original_batch = jobs_repo.append_event_batch

        def counting_batch(job_id, events, *, progress=None):
            batch_calls.append((len(events), progress))
            return original_batch(job_id, events, progress=progress)

        jobs_repo.append_event_batch = counting_batch  # type: ignore[method-assign]

        # Verify terminal status is never written before events are durable.
        status_order: list[bool] = []
        original_status = jobs_repo.set_job_status

        def checking_status(job_id, status, *, error_code=None):
            if status in {"complete", "failed", "cancelled"}:
                persisted = jobs_repo.list_events(job_id)
                names = [item["event"] for item in persisted]
                status_order.append(
                    bool(names) and names[-1] in {"done", "error", "cancelled"}
                )
            return original_status(job_id, status, error_code=error_code)

        jobs_repo.set_job_status = checking_status  # type: ignore[method-assign]

        job, started = manager.start_job(ctx)
        assert started
        try:
            received: list[tuple[int, str, dict[str, Any]]] = []
            async for item in manager.stream_events(job["id"]):
                received.append(item)

            expected_names = ["start"] + ["delta"] * delta_count + ["done"]
            assert [name for _, name, _ in received] == expected_names
            assert [seq for seq, _, _ in received] == list(
                range(1, delta_count + 3)
            )

            persisted = jobs_repo.list_events(job["id"])
            assert [item["seq"] for item in persisted] == list(
                range(1, delta_count + 3)
            )
            assert [item["event"] for item in persisted] == expected_names
            assert [
                item["data"]["text"]
                for item in persisted
                if item["event"] == "delta"
            ] == [f"d{index}" for index in range(delta_count)]

            # Batched: far fewer commits than the number of delta events.
            assert len(batch_calls) < delta_count // 4
            assert all(call[0] <= EVENT_FLUSH_BATCH_SIZE + 1 for call in batch_calls)
            await _wait_until(
                lambda: (jobs_repo.get_job(job["id"]) or {}).get("status")
                == "complete"
            )
            assert status_order and all(status_order)
            assert messages.get_message("assistant-1")["content"] == "".join(
                f"d{index}" for index in range(delta_count)
            )
            await _wait_until(lambda: job["id"] not in manager._channels)
        finally:
            await manager.shutdown()

    asyncio.run(scenario())


def test_progress_flushed_on_error_and_cancel_and_terminal(tmp_path: Path) -> None:
    async def error_scenario() -> None:
        script = [
            ("start", {"conversation_id": "conv-1"}),
            ("delta", {"text": "partial"}),
        ]

        def fail() -> None:
            raise RuntimeError("synthetic provider failure")

        script.append(fail)
        _database, jobs_repo, messages, manager, ctx = _setup(tmp_path, script)
        job, started = manager.start_job(ctx)
        assert started
        try:
            received = [
                item async for item in manager.stream_events(job["id"])
            ]
            assert [name for _, name, _ in received] == [
                "start",
                "delta",
                "error",
            ]
            await _wait_until(
                lambda: (jobs_repo.get_job(job["id"]) or {}).get("status")
                == "failed"
            )
            message = messages.get_message("assistant-1")
            assert message["content"] == "partial"
            assert message["status"] == "error"
            persisted = jobs_repo.list_events(job["id"])
            assert [item["event"] for item in persisted] == [
                "start",
                "delta",
                "error",
            ]
        finally:
            await manager.shutdown()

    async def cancel_scenario() -> None:
        gate = asyncio.Event()
        script = [
            ("start", {"conversation_id": "conv-1"}),
            ("delta", {"text": "partial"}),
            gate,
        ]
        _database, jobs_repo, messages, manager, ctx = _setup(
            tmp_path / "cancel-scenario", script
        )
        job, started = manager.start_job(ctx)
        assert started
        try:
            channel = manager._channels[job["id"]]
            await _wait_until(lambda: len(channel.recent) >= 2)
            cancelled = await manager.cancel_job(job["id"])
            assert cancelled is not None
            assert cancelled["status"] == "cancelled"
            message = messages.get_message("assistant-1")
            assert message["content"] == "partial"
            assert message["status"] == "cancelled"
            persisted = jobs_repo.list_events(job["id"])
            assert persisted[-1]["event"] == "cancelled"
            assert [item["seq"] for item in persisted] == list(
                range(1, len(persisted) + 1)
            )
        finally:
            gate.set()
            await manager.shutdown()

    asyncio.run(error_scenario())
    asyncio.run(cancel_scenario())


def test_multiple_subscribers_and_cleanup_with_bounded_buffer(tmp_path: Path) -> None:
    async def scenario() -> None:
        gate = asyncio.Event()
        total_deltas = LIVE_EVENT_BUFFER_LIMIT + 60
        script = [
            ("start", {"conversation_id": "conv-1"}),
            *[
                ("delta", {"text": str(index)})
                for index in range(total_deltas)
            ],
            gate,
            _done_event("all"),
        ]
        _database, jobs_repo, _messages, manager, ctx = _setup(tmp_path, script)
        job, started = manager.start_job(ctx)
        assert started
        try:
            channel = manager._channels[job["id"]]
            await _wait_until(
                lambda: len(channel.recent) >= LIVE_EVENT_BUFFER_LIMIT
            )
            assert len(channel.recent) <= LIVE_EVENT_BUFFER_LIMIT

            # A subscriber after_seq far behind the evicted live buffer must
            # catch up from persisted events, then continue live.
            collected: list[tuple[int, str, dict[str, Any]]] = []
            other: list[tuple[int, str, dict[str, Any]]] = []

            async def consume(target: list, after_seq: int) -> None:
                async for item in manager.stream_events(
                    job["id"], after_seq=after_seq
                ):
                    target.append(item)

            first = asyncio.create_task(consume(collected, 1))
            second = asyncio.create_task(consume(other, total_deltas // 2))
            gate.set()
            await asyncio.wait_for(asyncio.gather(first, second), timeout=3.0)

            assert [seq for seq, _, _ in collected] == list(
                range(2, total_deltas + 3)
            )
            assert [seq for seq, _, _ in other] == list(
                range(total_deltas // 2 + 1, total_deltas + 3)
            )
            assert len(collected) == len(set(seq for seq, _, _ in collected))
            assert len(other) == len(set(seq for seq, _, _ in other))
            await _wait_until(lambda: job["id"] not in manager._channels)
            assert job["id"] not in manager._tasks
        finally:
            gate.set()
            await manager.shutdown()

    asyncio.run(scenario())
