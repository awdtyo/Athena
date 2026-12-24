"""SQLite migration and persistence tests."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from backend.app.db import MIGRATIONS, Database
from backend.app.repositories import (
    AppSettingsRepository,
    ConversationRepository,
    SessionRepository,
)
from backend.app.routing_repository import RoutingRepository


def test_initialize_migrations_are_versioned_and_idempotent(tmp_path):
    db_path = tmp_path / "data" / "athena.db"
    database = Database(db_path)
    database.initialize()
    assert database.schema_version() == 15
    assert database.ping() is True
    database.initialize()
    assert database.schema_version() == 15

    with database.connect() as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        conversation_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(conversations)")
        }
        message_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(messages)")
        }
        memory_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(memories)")
        }
    assert {
        "schema_migrations",
        "conversations",
        "messages",
        "app_settings",
        "sessions",
        "routing_state",
        "task_routes",
        "model_health",
        "memories",
        "memory_history",
        "memories_fts",
        "tasks",
        "reminders",
        "reminder_deliveries",
        "research_sources",
        "research_runs",
        "documents",
        "tool_approvals",
        "chat_tool_calls",
        "google_oauth_states",
        "google_audit_log",
        "spaces",
        "inbox_items",
        "inbox_processed",
        "briefings",
        "notifications",
    } <= tables
    assert "override_model_key" in conversation_columns
    assert "space_id" in conversation_columns
    assert "space_id" in memory_columns
    assert {
        "model_key",
        "provider_id",
        "model_id",
        "route_mode",
        "task_category",
        "fallback_used",
    } <= message_columns
    assert oct(db_path.stat().st_mode & 0o777) == "0o600"


def test_v1_database_upgrades_additively(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    for statement in MIGRATIONS[0].statements:
        conn.execute(statement)
    conn.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (1, ?, ?)",
        ("initial_chat_schema", "2026-01-01T00:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
        ("c1", "Legacy", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
    )
    conn.execute(
        """
        INSERT INTO messages
            (id, conversation_id, role, content, status, created_at, updated_at)
        VALUES (?, ?, 'assistant', ?, 'complete', ?, ?)
        """,
        (
            "m1",
            "c1",
            "Legacy reply",
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()

    database = Database(db_path)
    database.initialize()
    assert database.schema_version() == 15
    repo = ConversationRepository(database)
    conversation = repo.get_conversation("c1")
    assert conversation["title"] == "Legacy"
    assert conversation["override_model_key"] is None
    messages = repo.get_messages("c1")
    assert len(messages) == 1
    assert messages[0]["content"] == "Legacy reply"
    assert messages[0]["model_key"] is None
    assert messages[0]["fallback_used"] is False


def test_assistant_inferred_migration_preserves_memories_history_and_fts(tmp_path):
    db_path = tmp_path / "legacy-v5.db"
    database = Database(db_path)
    with database.connect() as conn:
        conn.execute(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )
        for migration in MIGRATIONS[:5]:
            for statement in migration.statements:
                conn.execute(statement)
            conn.execute(
                """
                INSERT INTO schema_migrations (version, name, applied_at)
                VALUES (?, ?, ?)
                """,
                (migration.version, migration.name, "2026-01-01T00:00:00+00:00"),
            )
        conn.execute(
            """
            INSERT INTO conversations (id, title, created_at, updated_at)
            VALUES ('c1', 'Synthetic', '2026-01-01T00:00:00+00:00',
                    '2026-01-01T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO memories
                (id, category, content, subject, source, source_ref, confidence,
                 status, conversation_id, created_at, updated_at)
            VALUES
                ('m1', 'user_fact', 'Synthetic saved fact.', 'fact',
                 'user_explicit', 'manual', 0.9, 'active', 'c1',
                 '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO memory_history
                (memory_id, action, previous_content, new_content, actor,
                 created_at)
            VALUES ('m1', 'created', NULL, 'Synthetic saved fact.', 'user',
                    '2026-01-01T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO memories_fts (memory_id, content, subject)
            VALUES ('m1', 'Synthetic saved fact.', 'fact')
            """
        )
        conn.commit()

    database.initialize()
    assert database.schema_version() == 15
    with database.connect() as conn:
        memory = conn.execute("SELECT * FROM memories WHERE id = 'm1'").fetchone()
        assert memory["content"] == "Synthetic saved fact."
        assert memory["source"] == "user_explicit"
        history = conn.execute(
            "SELECT * FROM memory_history WHERE memory_id = 'm1'"
        ).fetchall()
        assert len(history) == 1
        assert history[0]["new_content"] == "Synthetic saved fact."
        fts = conn.execute(
            "SELECT * FROM memories_fts WHERE memory_id = 'm1'"
        ).fetchone()
        assert fts is not None
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        conn.execute(
            """
            INSERT INTO memories
                (id, category, content, subject, source, source_ref, confidence,
                 status, conversation_id, created_at, updated_at)
            VALUES
                ('m2', 'user_preference', 'Synthetic inferred preference.',
                 'preference', 'assistant_inferred', 'msg-1', 0.7, 'active', 'c1',
                 '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
        )
        conn.commit()
        inferred = conn.execute(
            "SELECT * FROM memories WHERE id = 'm2'"
        ).fetchone()
        assert inferred["source"] == "assistant_inferred"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_chat_tool_calls_migration_is_additive_from_v6(tmp_path):
    db_path = tmp_path / "v6.db"
    database = Database(db_path)
    with database.connect() as conn:
        conn.execute(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )
        for migration in MIGRATIONS[:6]:
            for statement in migration.statements:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (?, ?, ?)",
                (migration.version, migration.name, "2026-01-01T00:00:00+00:00"),
            )
        conn.execute(
            """
            INSERT INTO conversations (id, title, created_at, updated_at)
            VALUES ('c1', 'Legacy', '2026-01-01T00:00:00+00:00',
                    '2026-01-01T00:00:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO messages
                (id, conversation_id, role, content, status, created_at, updated_at)
            VALUES ('m1', 'c1', 'assistant', 'Legacy reply', 'complete',
                    '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
            """
        )
        conn.commit()

    database.initialize()
    assert database.schema_version() == 15
    with database.connect() as conn:
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(chat_tool_calls)")
        }
        message = conn.execute("SELECT * FROM messages WHERE id = 'm1'").fetchone()
        indexes = {
            row["name"]
            for row in conn.execute("PRAGMA index_list(chat_tool_calls)")
        }
    assert {
        "id",
        "conversation_id",
        "user_message_id",
        "assistant_message_id",
        "provider_call_id",
        "round_index",
        "tool_name",
        "tier",
        "arguments_json",
        "status",
        "result_json",
        "result_summary",
        "error_code",
        "approval_id",
        "sources_json",
        "created_at",
        "updated_at",
    } <= columns
    assert {"chat_tool_calls_conversation_idx", "chat_tool_calls_message_idx",
            "chat_tool_calls_approval_idx", "chat_tool_calls_tool_created_idx"} <= indexes
    assert message["content"] == "Legacy reply"
    with database.connect() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_conversation_and_message_persistence(tmp_path):
    db_path = tmp_path / "athena.db"
    database = Database(db_path)
    database.initialize()
    repo = ConversationRepository(database)

    conversation = repo.create_conversation("Synthetic conversation")
    assert conversation["title"] == "Synthetic conversation"
    assert repo.get_conversation(conversation["id"]) is not None
    assert len(repo.list_conversations()) == 1

    user_message, assistant = repo.start_user_and_assistant_turn(
        conversation["id"], "Synthetic hello"
    )
    assert user_message["role"] == "user"
    assert assistant["status"] == "streaming"
    updated = repo.update_message(
        assistant["id"], content="Synthetic reply", status="complete"
    )
    assert updated["content"] == "Synthetic reply"

    # A fresh Database instance simulates a backend restart.
    reopened = ConversationRepository(Database(db_path))
    messages = reopened.get_messages(conversation["id"])
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["content"] == "Synthetic reply"
    assert reopened.get_completed_messages(conversation["id"], limit=10) == messages


def test_completed_history_excludes_incomplete_messages(tmp_path):
    database = Database(tmp_path / "athena.db")
    database.initialize()
    repo = ConversationRepository(database)
    conversation = repo.create_conversation()
    repo.add_message(conversation["id"], role="user", content="kept")
    repo.add_message(
        conversation["id"], role="assistant", content="partial", status="cancelled"
    )
    repo.add_message(
        conversation["id"], role="assistant", content="failed", status="error"
    )
    repo.add_message(conversation["id"], role="assistant", content="done")
    history = repo.get_completed_messages(conversation["id"], limit=10)
    assert [message["content"] for message in history] == ["kept", "done"]


def test_interrupted_streaming_messages_marked_error(tmp_path):
    database = Database(tmp_path / "athena.db")
    database.initialize()
    repo = ConversationRepository(database)
    conversation = repo.create_conversation()
    placeholder = repo.add_message(
        conversation["id"], role="assistant", content="", status="streaming"
    )
    assert repo.recover_interrupted_messages() == 1
    messages = repo.get_messages(conversation["id"])
    assert messages[0]["id"] == placeholder["id"]
    assert messages[0]["status"] == "error"


def test_app_settings_and_sessions_persist(tmp_path):
    db_path = tmp_path / "athena.db"
    database = Database(db_path)
    database.initialize()
    settings_repo = AppSettingsRepository(database)
    settings_repo.set("onboarding", "pending")
    assert AppSettingsRepository(Database(db_path)).get("onboarding") == "pending"

    sessions = SessionRepository(database)
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    sessions.create_session("valid-hash", future)
    sessions.create_session("expired-hash", past)
    assert sessions.get_valid_session("valid-hash") is not None
    assert sessions.get_valid_session("expired-hash") is None
    sessions.delete_session("valid-hash")
    assert sessions.get_valid_session("valid-hash") is None


def test_routing_state_task_order_and_health_persist(tmp_path):
    db_path = tmp_path / "athena.db"
    database = Database(db_path)
    database.initialize()
    routing = RoutingRepository(database)
    assert routing.get_mode() == {
        "mode": "auto",
        "manual_model_key": None,
        "updated_at": None,
    }
    routing.set_mode("manual", "alpha")
    routing.set_task_route("coding", ["beta", "alpha"])
    failed = routing.record_failure("alpha", "provider_timeout", 60)
    assert failed["last_result"] == "error"
    assert failed["consecutive_failures"] == 1
    assert failed["cooldown_until"] is not None
    success = routing.record_success("beta", 123)
    assert success["last_result"] == "success"
    assert success["last_latency_ms"] == 123
    assert success["cooldown_until"] is None

    reopened = RoutingRepository(Database(db_path))
    assert reopened.get_mode()["mode"] == "manual"
    assert reopened.get_mode()["manual_model_key"] == "alpha"
    assert reopened.get_task_route("coding") == ["beta", "alpha"]
    assert reopened.get_health("alpha")["last_error_code"] == "provider_timeout"
    assert reopened.get_health("beta")["last_result"] == "success"
    reopened.set_task_route("coding", [])
    assert reopened.get_task_route("coding") is None
