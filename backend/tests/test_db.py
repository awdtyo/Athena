"""SQLite migration and persistence tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.app.db import Database
from backend.app.repositories import (
    AppSettingsRepository,
    ConversationRepository,
    SessionRepository,
)


def test_initialize_migrations_are_versioned_and_idempotent(tmp_path):
    db_path = tmp_path / "data" / "athena.db"
    database = Database(db_path)
    database.initialize()
    assert database.schema_version() == 1
    assert database.ping() is True
    database.initialize()
    assert database.schema_version() == 1

    with database.connect() as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {"schema_migrations", "conversations", "messages", "app_settings", "sessions"} <= tables
    assert oct(db_path.stat().st_mode & 0o777) == "0o600"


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
