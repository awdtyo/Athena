"""SQLite connection management and versioned schema migrations."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from backend.app.time_utils import utc_now_iso


@dataclass(frozen=True)
class Migration:
    """One ordered, named schema migration."""

    version: int
    name: str
    statements: tuple[str, ...]


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_chat_schema",
        statements=(
            """
            CREATE TABLE conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK (role IN ('system', 'user', 'assistant')),
                content TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK (status IN ('streaming', 'complete', 'cancelled', 'error')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX messages_conversation_order_idx
                ON messages (conversation_id, created_at)
            """,
            """
            CREATE TABLE app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE sessions (
                token_hash TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX sessions_expires_idx ON sessions (expires_at)
            """,
        ),
    ),
    Migration(
        version=2,
        name="model_routing_and_attribution",
        statements=(
            "ALTER TABLE conversations ADD COLUMN override_model_key TEXT",
            "ALTER TABLE messages ADD COLUMN model_key TEXT",
            "ALTER TABLE messages ADD COLUMN provider_id TEXT",
            "ALTER TABLE messages ADD COLUMN model_id TEXT",
            "ALTER TABLE messages ADD COLUMN route_mode TEXT",
            "ALTER TABLE messages ADD COLUMN task_category TEXT",
            (
                "ALTER TABLE messages "
                "ADD COLUMN fallback_used INTEGER NOT NULL DEFAULT 0"
            ),
            """
            CREATE TABLE routing_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                mode TEXT NOT NULL CHECK (mode IN ('auto', 'manual')),
                manual_model_key TEXT,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE task_routes (
                task_category TEXT PRIMARY KEY,
                model_keys TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE model_health (
                model_key TEXT PRIMARY KEY,
                last_result TEXT,
                last_latency_ms INTEGER,
                last_success_at TEXT,
                last_failure_at TEXT,
                last_error_code TEXT,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                cooldown_until TEXT
            )
            """,
        ),
    ),
    Migration(
        version=3,
        name="identity_memory_and_summaries",
        statements=(
            """
            CREATE TABLE memories (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL CHECK (category IN (
                    'user_fact',
                    'user_preference',
                    'project_goal',
                    'episodic_summary',
                    'active_context',
                    'procedural_preference'
                )),
                content TEXT NOT NULL,
                subject TEXT,
                source TEXT NOT NULL CHECK (source IN (
                    'user_explicit',
                    'chat_explicit',
                    'conversation_summary',
                    'memory_correction'
                )),
                source_ref TEXT,
                confidence REAL NOT NULL DEFAULT 1.0
                    CHECK (confidence >= 0.0 AND confidence <= 1.0),
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'superseded')),
                supersedes_id TEXT REFERENCES memories(id) ON DELETE SET NULL,
                superseded_by TEXT REFERENCES memories(id) ON DELETE SET NULL,
                conversation_id TEXT REFERENCES conversations(id)
                    ON DELETE SET NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX memories_status_category_idx
                ON memories (status, category, updated_at)
            """,
            """
            CREATE INDEX memories_source_idx ON memories (source)
            """,
            """
            CREATE INDEX memories_subject_idx
                ON memories (category, subject, status)
            """,
            """
            CREATE TABLE memory_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                memory_id TEXT NOT NULL
                    REFERENCES memories(id) ON DELETE CASCADE,
                action TEXT NOT NULL CHECK (action IN (
                    'created', 'updated', 'corrected', 'superseded'
                )),
                previous_content TEXT,
                new_content TEXT NOT NULL,
                actor TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX memory_history_memory_idx
                ON memory_history (memory_id, created_at)
            """,
            """
            CREATE VIRTUAL TABLE memories_fts USING fts5(
                memory_id UNINDEXED,
                content,
                subject,
                tokenize = 'porter unicode61'
            )
            """,
        ),
    ),
)


class Database:
    """Small SQLite wrapper using one short-lived connection per operation."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create the database directory/file and apply pending migrations."""
        parent_existed = self.path.parent.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not parent_existed:
            try:
                os.chmod(self.path.parent, 0o700)
            except OSError:
                pass

        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
            conn.commit()
            applied = {
                int(row["version"])
                for row in conn.execute("SELECT version FROM schema_migrations")
            }
            for migration in MIGRATIONS:
                if migration.version in applied:
                    continue
                try:
                    for statement in migration.statements:
                        conn.execute(statement)
                    conn.execute(
                        """
                        INSERT INTO schema_migrations (version, name, applied_at)
                        VALUES (?, ?, ?)
                        """,
                        (migration.version, migration.name, utc_now_iso()),
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise

        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def schema_version(self) -> int:
        """Return the highest applied migration version, or 0 if uninitialized."""
        try:
            with self.connect() as conn:
                row = conn.execute(
                    "SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations"
                ).fetchone()
                return int(row["version"]) if row else 0
        except sqlite3.Error:
            return 0

    def ping(self) -> bool:
        """Return True when a simple query succeeds."""
        try:
            with self.connect() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False
