"""SQLite repository for long-term memories, FTS search and correction history."""

from __future__ import annotations

import re
import sqlite3
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso

MEMORY_CATEGORIES: tuple[str, ...] = (
    "user_fact",
    "user_preference",
    "project_goal",
    "episodic_summary",
    "active_context",
    "procedural_preference",
)
MEMORY_SOURCES: tuple[str, ...] = (
    "user_explicit",
    "chat_explicit",
    "conversation_summary",
    "memory_correction",
    "assistant_inferred",
)
MEMORY_STATUSES: tuple[str, ...] = ("active", "superseded")

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can",
        "could", "did", "do", "does", "for", "from", "had", "has", "have", "he",
        "her", "him", "his", "how", "i", "if", "in", "into", "is", "it", "its",
        "me", "my", "of", "on", "or", "our", "out", "she", "should", "so",
        "that", "the", "their", "them", "there", "they", "this", "to", "was",
        "we", "were", "what", "when", "where", "which", "who", "will", "with",
        "would", "you", "your", "about", "please", "tell",
    }
)


def tokenize_query(query: str) -> list[str]:
    """Extract bounded, safe search terms from a user query."""
    tokens: list[str] = []
    seen: set[str] = set()
    for raw in _TOKEN_RE.findall(query.lower()):
        if len(raw) < 2 or raw in _STOPWORDS:
            continue
        if raw in seen:
            continue
        seen.add(raw)
        tokens.append(raw[:64])
        if len(tokens) >= 12:
            break
    return tokens


def _row_to_memory(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def _fts_query(tokens: list[str]) -> str:
    return " OR ".join(f'"{token}"' for token in tokens)


class MemoryRepository:
    """Parameterized persistence for memories with FTS5 and audit history."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def _sync_fts(
        self, conn: sqlite3.Connection, memory_id: str, content: str, subject: str | None
    ) -> None:
        conn.execute("DELETE FROM memories_fts WHERE memory_id = ?", (memory_id,))
        conn.execute(
            """
            INSERT INTO memories_fts (memory_id, content, subject)
            VALUES (?, ?, ?)
            """,
            (memory_id, content, subject or ""),
        )

    def _record_history(
        self,
        conn: sqlite3.Connection,
        *,
        memory_id: str,
        action: str,
        previous_content: str | None,
        new_content: str,
        actor: str,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO memory_history
                (memory_id, action, previous_content, new_content, actor, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                memory_id,
                action,
                previous_content,
                new_content,
                actor,
                created_at,
            ),
        )

    def find_active_by_subject(
        self, category: str, subject: str, *, space_id: str | None = None
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM memories
                WHERE category = ? AND subject = ? AND status = 'active'
                  AND space_id IS ?
                ORDER BY updated_at DESC
                LIMIT 1
                """,
                (category, subject, space_id),
            ).fetchone()
        return _row_to_memory(row)

    def find_exact_active(
        self, category: str, content: str, *, space_id: str | None = None
    ) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM memories
                WHERE category = ? AND content = ? AND status = 'active'
                  AND space_id IS ?
                ORDER BY updated_at DESC
                LIMIT 1
                """,
                (category, content, space_id),
            ).fetchone()
        return _row_to_memory(row)

    def create_memory(
        self,
        *,
        category: str,
        content: str,
        source: str,
        source_ref: str | None,
        confidence: float,
        subject: str | None,
        conversation_id: str | None,
        actor: str,
        supersede_id: str | None = None,
        space_id: str | None = None,
    ) -> dict[str, Any]:
        memory_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                previous = None
                if supersede_id is not None:
                    previous = conn.execute(
                        "SELECT content FROM memories WHERE id = ?",
                        (supersede_id,),
                    ).fetchone()
                conn.execute(
                    """
                    INSERT INTO memories
                        (id, category, content, subject, source, source_ref,
                         confidence, status, supersedes_id, superseded_by,
                         conversation_id, space_id, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, NULL, ?, ?, ?, ?)
                    """,
                    (
                        memory_id,
                        category,
                        content,
                        subject,
                        source,
                        source_ref,
                        confidence,
                        supersede_id,
                        conversation_id,
                        space_id,
                        now,
                        now,
                    ),
                )
                self._sync_fts(conn, memory_id, content, subject)
                self._record_history(
                    conn,
                    memory_id=memory_id,
                    action="corrected" if supersede_id else "created",
                    previous_content=None,
                    new_content=content,
                    actor=actor,
                    created_at=now,
                )
                if supersede_id is not None:
                    conn.execute(
                        """
                        UPDATE memories
                        SET status = 'superseded', superseded_by = ?, updated_at = ?
                        WHERE id = ? AND status = 'active'
                        """,
                        (memory_id, now, supersede_id),
                    )
                    if previous is not None:
                        self._record_history(
                            conn,
                            memory_id=supersede_id,
                            action="superseded",
                            previous_content=str(previous["content"]),
                            new_content=content,
                            actor=actor,
                            created_at=now,
                        )
        return self.get_memory(memory_id) or {}

    def get_memory(self, memory_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
        return _row_to_memory(row)

    def get_history(self, memory_id: str) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, memory_id, action, previous_content, new_content,
                       actor, created_at
                FROM memory_history
                WHERE memory_id = ?
                ORDER BY created_at ASC, id ASC
                """,
                (memory_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def update_memory(
        self,
        memory_id: str,
        *,
        content: str,
        category: str,
        subject: str | None,
        confidence: float,
        source: str,
        actor: str,
        action: str = "updated",
        space_id: str | None = None,
    ) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                previous = conn.execute(
                    "SELECT content FROM memories WHERE id = ?", (memory_id,)
                ).fetchone()
                if previous is None:
                    return None
                conn.execute(
                    """
                    UPDATE memories
                    SET content = ?, category = ?, subject = ?, confidence = ?,
                        source = ?, space_id = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        content,
                        category,
                        subject,
                        confidence,
                        source,
                        space_id,
                        now,
                        memory_id,
                    ),
                )
                self._sync_fts(conn, memory_id, content, subject)
                self._record_history(
                    conn,
                    memory_id=memory_id,
                    action=action,
                    previous_content=str(previous["content"]),
                    new_content=content,
                    actor=actor,
                    created_at=now,
                )
        return self.get_memory(memory_id)

    def supersede_other(
        self,
        other_id: str,
        *,
        superseded_by: str,
        new_content: str,
        actor: str,
    ) -> None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                previous = conn.execute(
                    "SELECT content FROM memories WHERE id = ?", (other_id,)
                ).fetchone()
                if previous is None:
                    return
                conn.execute(
                    """
                    UPDATE memories
                    SET status = 'superseded', superseded_by = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (superseded_by, now, other_id),
                )
                self._record_history(
                    conn,
                    memory_id=other_id,
                    action="superseded",
                    previous_content=str(previous["content"]),
                    new_content=new_content,
                    actor=actor,
                    created_at=now,
                )

    def delete_memory(self, memory_id: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM memories WHERE id = ?", (memory_id,)
                )
                conn.execute(
                    "DELETE FROM memories_fts WHERE memory_id = ?", (memory_id,)
                )
        return cursor.rowcount > 0

    def restore_memory(self, snapshot: dict[str, Any]) -> dict[str, Any] | None:
        """Restore a memory snapshot for undo, including deleted records."""
        memory_id = snapshot.get("id")
        if not isinstance(memory_id, str) or not memory_id:
            return None
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT 1 FROM memories WHERE id = ?", (memory_id,)
                ).fetchone()
                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO memories
                            (id, category, content, subject, source, source_ref,
                             confidence, status, supersedes_id, superseded_by,
                             conversation_id, space_id, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            memory_id,
                            str(snapshot.get("category") or "user_fact"),
                            str(snapshot.get("content") or ""),
                            snapshot.get("subject"),
                            str(snapshot.get("source") or "user_explicit"),
                            snapshot.get("source_ref"),
                            float(snapshot.get("confidence", 1.0)),
                            str(snapshot.get("status") or "active"),
                            snapshot.get("supersedes_id"),
                            snapshot.get("superseded_by"),
                            snapshot.get("conversation_id"),
                            snapshot.get("space_id"),
                            str(snapshot.get("created_at") or now),
                            now,
                        ),
                    )
                    self._record_history(
                        conn,
                        memory_id=memory_id,
                        action="created",
                        previous_content=None,
                        new_content=str(snapshot.get("content") or ""),
                        actor="user",
                        created_at=now,
                    )
                else:
                    conn.execute(
                        """
                        UPDATE memories
                        SET category = ?, content = ?, subject = ?, source = ?,
                            source_ref = ?, confidence = ?, status = ?,
                            supersedes_id = ?, superseded_by = ?,
                            conversation_id = ?, space_id = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            str(snapshot.get("category") or "user_fact"),
                            str(snapshot.get("content") or ""),
                            snapshot.get("subject"),
                            str(snapshot.get("source") or "user_explicit"),
                            snapshot.get("source_ref"),
                            float(snapshot.get("confidence", 1.0)),
                            str(snapshot.get("status") or "active"),
                            snapshot.get("supersedes_id"),
                            snapshot.get("superseded_by"),
                            snapshot.get("conversation_id"),
                            snapshot.get("space_id"),
                            now,
                            memory_id,
                        ),
                    )
                    self._record_history(
                        conn,
                        memory_id=memory_id,
                        action="updated",
                        previous_content=str(snapshot.get("content") or ""),
                        new_content=str(snapshot.get("content") or ""),
                        actor="user",
                        created_at=now,
                    )
                self._sync_fts(
                    conn,
                    memory_id,
                    str(snapshot.get("content") or ""),
                    snapshot.get("subject"),
                )
        return self.get_memory(memory_id)

    def set_memory_status(
        self, memory_id: str, *, status: str, superseded_by: str | None = None
    ) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE memories
                    SET status = ?, superseded_by = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (status, superseded_by, utc_now_iso(), memory_id),
                )

    def _build_filters(
        self,
        *,
        category: str | None,
        source: str | None,
        status: str | None,
        space_id: str | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if category:
            clauses.append("m.category = ?")
            params.append(category)
        if source:
            clauses.append("m.source = ?")
            params.append(source)
        if status:
            clauses.append("m.status = ?")
            params.append(status)
        if space_id:
            clauses.append("m.space_id = ?")
            params.append(space_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    def list_memories(
        self,
        *,
        query: str | None = None,
        category: str | None = None,
        source: str | None = None,
        status: str | None = None,
        space_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        where, params = self._build_filters(
            category=category, source=source, status=status, space_id=space_id
        )
        tokens = tokenize_query(query or "")
        with self.database.connect() as conn:
            if tokens:
                match_query = _fts_query(tokens)
                base = """
                    FROM memories_fts f
                    JOIN memories m ON m.id = f.memory_id
                    WHERE memories_fts MATCH ?
                """
                if where:
                    base += f" AND {where[len('WHERE '):]}"
                match_params = [match_query, *params]
                total_row = conn.execute(
                    f"SELECT COUNT(*) AS total {base}", match_params
                ).fetchone()
                rows = conn.execute(
                    f"""
                    SELECT m.*, bm25(memories_fts) AS rank
                    {base}
                    ORDER BY rank ASC, m.updated_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    [*match_params, limit, offset],
                ).fetchall()
            else:
                total_row = conn.execute(
                    f"SELECT COUNT(*) AS total FROM memories m {where}", params
                ).fetchone()
                rows = conn.execute(
                    f"""
                    SELECT m.*
                    FROM memories m
                    {where}
                    ORDER BY m.updated_at DESC, m.created_at DESC
                    LIMIT ? OFFSET ?
                    """,
                    [*params, limit, offset],
                ).fetchall()
        return [dict(row) for row in rows], int(total_row["total"]) if total_row else 0

    def search_active(
        self,
        query: str,
        *,
        limit: int = 40,
        space_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return bounded active FTS candidates for relevance scoring.

        Retrieval is scoped to the active space plus global (space_id NULL)
        memories and never includes memories from other spaces.
        """
        tokens = tokenize_query(query)
        if not tokens:
            return []
        match_query = _fts_query(tokens)
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT m.*, bm25(memories_fts) AS _rank
                FROM memories_fts f
                JOIN memories m ON m.id = f.memory_id
                WHERE memories_fts MATCH ? AND m.status = 'active'
                  AND (m.space_id IS NULL OR m.space_id = ?)
                ORDER BY _rank ASC, m.updated_at DESC
                LIMIT ?
                """,
                (match_query, space_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def export_all(self) -> dict[str, Any]:
        with self.database.connect() as conn:
            memory_rows = conn.execute(
                "SELECT * FROM memories ORDER BY created_at ASC, id ASC"
            ).fetchall()
            history_rows = conn.execute(
                """
                SELECT id, memory_id, action, previous_content, new_content,
                       actor, created_at
                FROM memory_history
                ORDER BY created_at ASC, id ASC
                """
            ).fetchall()
        return {
            "memories": [dict(row) for row in memory_rows],
            "history": [dict(row) for row in history_rows],
        }

    def active_count(self) -> int:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total FROM memories WHERE status = 'active'"
            ).fetchone()
        return int(row["total"]) if row else 0
