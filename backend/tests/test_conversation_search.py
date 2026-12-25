"""Offline tests for searchable past conversations and chunk indexing."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from backend.app.conversation_search import (
    ConversationChunkRepository,
    ConversationIndexer,
    ConversationSearchError,
    ConversationSearchService,
    chunk_conversation,
)
from backend.app.db import MIGRATIONS, Database
from backend.app.repositories import ConversationRepository
from backend.app.spaces import SpaceRepository
from backend.tests.helpers import MockProvider, login, make_settings
from backend.tests.phase6_helpers import phase6_client
from backend.tests.test_semantic_memory import ConceptEmbeddingProvider


def _indexed_database(tmp_path: Path):
    database = Database(tmp_path / "conversations.db")
    database.initialize()
    settings = make_settings(tmp_path)
    repo = ConversationChunkRepository(database)
    indexer = ConversationIndexer(repo, settings=settings)
    search = ConversationSearchService(repo, settings=settings)
    return database, settings, repo, indexer, search


def _add_exchange(
    conversations: ConversationRepository,
    conversation_id: str,
    user_text: str,
    assistant_text: str,
    *,
    statuses: tuple[str, str] = ("complete", "complete"),
):
    user = conversations.add_message(
        conversation_id,
        role="user",
        content=user_text,
        status=statuses[0],
    )
    assistant = conversations.add_message(
        conversation_id,
        role="assistant",
        content=assistant_text,
        status=statuses[1],
    )
    return user, assistant


def test_chunker_groups_turns_with_overlap_and_skips_noise():
    messages = []
    for index in range(8):
        messages.append(
            {
                "id": f"u{index}",
                "role": "user",
                "status": "complete",
                "content": (
                    f"Budget planning discussion turn {index}. "
                    + "synthetic planning detail " * 12
                ),
            }
        )
        messages.append(
            {
                "id": f"a{index}",
                "role": "assistant",
                "status": "complete",
                "content": (
                    f"Assistant reply about the budget spreadsheet {index}. "
                    + "synthetic reply detail " * 12
                ),
            }
        )
    messages.extend(
        [
            {
                "id": "system",
                "role": "system",
                "status": "complete",
                "content": "SYSTEM-PROMPT-SECRET",
            },
            {
                "id": "cancelled",
                "role": "assistant",
                "status": "cancelled",
                "content": "CANCELLED-PARTIAL-TEXT",
            },
            {
                "id": "error",
                "role": "assistant",
                "status": "error",
                "content": "ERROR-PARTIAL-TEXT",
            },
            {
                "id": "noise",
                "role": "assistant",
                "status": "complete",
                "content": "...",
            },
        ]
    )
    chunks = chunk_conversation(messages, target_tokens=400, overlap_tokens=50)
    assert len(chunks) >= 2
    combined = "\n".join(chunk["content"] for chunk in chunks)
    assert "SYSTEM-PROMPT-SECRET" not in combined
    assert "CANCELLED-PARTIAL-TEXT" not in combined
    assert "ERROR-PARTIAL-TEXT" not in combined
    assert "budget planning" in combined.lower()
    tokens = [chunk["token_estimate"] for chunk in chunks]
    assert max(tokens) <= 560
    assert any(value >= 280 for value in tokens)
    assert any(chunk["content"].startswith("Earlier:") for chunk in chunks[1:])
    message_ids = {f"u{i}" for i in range(8)} | {f"a{i}" for i in range(8)}
    for chunk in chunks:
        assert chunk["anchor_message_id"] in message_ids
        assert chunk["role_label"] in {"user", "assistant", "mixed"}
        assert chunk["message_ids"]


def test_chunk_repository_fts_cascade_and_backfill_resume(tmp_path):
    database, settings, repo, indexer, search = _indexed_database(tmp_path)
    conversations = ConversationRepository(database)
    first = conversations.create_conversation("Budget planning")
    _add_exchange(
        conversations,
        first["id"],
        "Where is the quarterly budget spreadsheet stored?",
        "It is stored in the finance folder as budget-q3.xlsx.",
    )
    second = conversations.create_conversation("Garden project")
    _add_exchange(
        conversations,
        second["id"],
        "What should I plant in the garden?",
        "Tomatoes and basil are a good start.",
    )
    with database.connect() as conn:
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id IN (?, ?)",
            ("2025-01-01T00:00:00+00:00", first["id"], second["id"]),
        )
        conn.commit()

    assert indexer.backfill_conversations(limit=1) == 1
    assert indexer.backfill_conversations(limit=1) == 1
    assert indexer.backfill_conversations(limit=1) == 0
    chunks = repo.list_conversation_chunks(first["id"])
    assert chunks
    assert repo.fts_search(["budget"], limit=10)

    result = search.search(
        "quarterly budget spreadsheet",
        limit=5,
        date_from="2024-01-01",
        date_to="2025-12-31",
    )
    assert result["total"] == 1
    assert result["results"][0]["conversation_id"] == first["id"]
    assert result["results"][0]["anchor_message_id"] in {
        item["id"] for item in conversations.get_messages(first["id"])
    }
    assert "budget" in result["results"][0]["snippet"].lower()
    assert search.search("budget", date_from="2026-01-01")["total"] == 0
    other_space_row = SpaceRepository(database).create_space(
        name="Other", instructions="Other space notes."
    )
    other_space = conversations.create_conversation(
        "Other space", space_id=other_space_row["id"]
    )
    _add_exchange(
        conversations,
        other_space["id"],
        "A garden note that belongs to another space.",
        "Synthetic reply.",
    )
    assert indexer.index_conversation_safe(other_space["id"])
    scoped_garden = search.search("garden", space_id=other_space_row["id"])
    assert other_space["id"] in {
        item["conversation_id"] for item in scoped_garden["results"]
    }
    assert second["id"] in {
        item["conversation_id"] for item in scoped_garden["results"]
    }
    assert search.search("garden", space_id="missing-space")["total"] == 1
    assert search.search("garden", space_id="missing-space")["results"][0][
        "conversation_id"
    ] == second["id"]

    try:
        search.search("   ")
    except ConversationSearchError:
        pass
    else:
        raise AssertionError("Blank conversation search query was accepted")

    repo.save_chunk_embedding(
        chunks[0]["id"],
        model_id="fake:model",
        vector=[1.0, 0.0],
        text_hash="synthetic-hash",
    )
    with database.connect() as conn:
        with conn:
            conn.execute("DELETE FROM conversations WHERE id = ?", (first["id"],))
        chunk_count = conn.execute(
            "SELECT COUNT(*) FROM conversation_chunks WHERE conversation_id = ?",
            (first["id"],),
        ).fetchone()[0]
        embedding_count = conn.execute(
            "SELECT COUNT(*) FROM conversation_chunk_embeddings WHERE chunk_id = ?",
            (chunks[0]["id"],),
        ).fetchone()[0]
        fts_count = conn.execute(
            "SELECT COUNT(*) FROM conversation_chunks_fts WHERE chunk_id = ?",
            (chunks[0]["id"],),
        ).fetchone()[0]
    assert chunk_count == 0
    assert embedding_count == 0
    assert fts_count == 0


def test_migration_v18_applies_to_populated_legacy_database(tmp_path):
    path = tmp_path / "legacy.db"
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    for migration in MIGRATIONS:
        if migration.version >= 18:
            break
        for statement in migration.statements:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (migration.version, migration.name, "2025-01-01T00:00:00+00:00"),
        )
    connection.execute(
        """
        INSERT INTO conversations (id, title, created_at, updated_at)
        VALUES ('legacy-chat', 'Legacy chat', '2025-01-01T00:00:00+00:00',
                '2025-01-01T00:00:00+00:00')
        """
    )
    connection.execute(
        """
        INSERT INTO messages
            (id, conversation_id, role, content, status, created_at, updated_at)
        VALUES ('legacy-message', 'legacy-chat', 'user',
                'Legacy budget notes from before the upgrade', 'complete',
                '2025-01-01T00:00:00+00:00', '2025-01-01T00:00:00+00:00')
        """
    )
    connection.commit()
    connection.close()

    database = Database(path)
    database.initialize()
    with database.connect() as conn:
        versions = {
            int(row["version"])
            for row in conn.execute("SELECT version FROM schema_migrations")
        }
        assert 18 in versions
        assert conn.execute(
            "SELECT COUNT(*) FROM conversations WHERE id = 'legacy-chat'"
        ).fetchone()[0] == 1
        assert conn.execute(
            "SELECT COUNT(*) FROM messages WHERE id = 'legacy-message'"
        ).fetchone()[0] == 1
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            )
        }
        assert {
            "memory_embeddings",
            "conversation_chunks",
            "conversation_chunks_fts",
            "conversation_chunk_embeddings",
        } <= tables

    repository = ConversationChunkRepository(database)
    settings = make_settings(tmp_path)
    indexer = ConversationIndexer(repository, settings=settings)
    assert indexer.backfill_conversations() == 1
    assert repository.fts_search(["budget"], limit=5)


def test_conversation_search_api_tool_spaces_and_tool_fallback(tmp_path):
    provider = MockProvider(
        responses=[
            ["The budget spreadsheet is saved in the finance folder."],
            ["Let us talk about the garden instead."],
        ]
    )
    with phase6_client(
        tmp_path,
        settings_overrides={"embeddings_provider": "off"},
        provider=provider,
    ) as client:
        first = client.post(
            "/conversations", json={"title": "Budget planning"}
        ).json()["conversation"]
        sent = client.post(
            f"/conversations/{first['id']}/messages",
            json={"content": "Where is the quarterly budget spreadsheet?", "stream": False},
        )
        assert sent.status_code == 200, sent.text
        messages = client.get(
            f"/conversations/{first['id']}/messages"
        ).json()["messages"]
        message_ids = {message["id"] for message in messages}

        second = client.post(
            "/conversations", json={"title": "Garden project"}
        ).json()["conversation"]
        sent_second = client.post(
            f"/conversations/{second['id']}/messages",
            json={"content": "What should I plant in the garden?", "stream": False},
        )
        assert sent_second.status_code == 200, sent_second.text

        found = client.get(
            "/conversations/search",
            params={"query": "quarterly budget spreadsheet"},
        )
        assert found.status_code == 200
        body = found.json()
        assert body["search_mode"] == "keyword"
        assert body["total"] == 1
        result = body["results"][0]
        assert result["conversation_id"] == first["id"]
        assert result["conversation_title"] == "Budget planning"
        assert result["anchor_message_id"] in message_ids
        assert "budget" in result["snippet"].lower()
        assert result["updated_at"]

        invalid_date = client.get(
            "/conversations/search",
            params={"query": "budget", "date_from": "not-a-date"},
        )
        assert invalid_date.status_code == 422
        assert (
            invalid_date.json()["error"]["code"]
            == "invalid_conversation_search"
        )

        tool_result = client.post(
            "/tools/execute",
            json={
                "tool_name": "search_conversations",
                "arguments": {"query": "budget spreadsheet", "limit": 5},
            },
        )
        assert tool_result.status_code == 200, tool_result.text
        tool_body = tool_result.json()
        assert tool_body["tier"] == "free"
        assert tool_body["result"]["results"][0]["conversation_id"] == first["id"]

        invalid_tool = client.post(
            "/tools/execute",
            json={
                "tool_name": "search_conversations",
                "arguments": {"query": ""},
            },
        )
        assert invalid_tool.status_code == 422
        assert invalid_tool.json()["error"]["code"] == "invalid_tool_arguments"

        space = client.app.state.spaces.create(
            name="Work", instructions="Work notes only."
        )
        scoped = client.post(
            "/conversations",
            json={"title": "Work budget", "space_id": space["id"]},
        ).json()["conversation"]
        # Use the repository directly to add an exchange in the scoped space.
        with client.app.state.db.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status,
                         created_at, updated_at)
                    VALUES ('space-u1', ?, 'user',
                            'Synthetic budget note inside the work space',
                            'complete', '2025-02-01T00:00:00+00:00',
                            '2025-02-01T00:00:00+00:00')
                    """,
                    (scoped["id"],),
                )
        assert client.app.state.conversation_indexer.index_conversation_safe(
            scoped["id"]
        )
        personal_space = client.app.state.spaces.create(
            name="Personal", instructions="Personal notes only."
        )
        personal = client.post(
            "/conversations",
            json={"title": "Personal budget", "space_id": personal_space["id"]},
        ).json()["conversation"]
        with client.app.state.db.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO messages
                        (id, conversation_id, role, content, status,
                         created_at, updated_at)
                    VALUES ('space-u2', ?, 'user',
                            'Synthetic budget note inside the personal space',
                            'complete', '2025-02-02T00:00:00+00:00',
                            '2025-02-02T00:00:00+00:00')
                    """,
                    (personal["id"],),
                )
        assert client.app.state.conversation_indexer.index_conversation_safe(
            personal["id"]
        )
        scoped_hits = client.get(
            "/conversations/search",
            params={"query": "budget", "space_id": space["id"]},
        ).json()
        scoped_ids = {
            item["conversation_id"] for item in scoped_hits["results"]
        }
        assert scoped["id"] in scoped_ids
        assert first["id"] in scoped_ids  # global conversations remain visible
        assert personal["id"] not in scoped_ids
        global_hits = client.get(
            "/conversations/search",
            params={"query": "budget"},
        ).json()
        global_ids = {
            item["conversation_id"] for item in global_hits["results"]
        }
        assert scoped["id"] not in global_ids
        assert personal["id"] not in global_ids
        assert first["id"] in global_ids


def test_conversation_semantic_search_paraphrase_with_fake_provider(tmp_path):
    database, settings, repo, indexer, search = _indexed_database(tmp_path)
    conversations = ConversationRepository(database)
    conversation = conversations.create_conversation("Shift schedule")
    _add_exchange(
        conversations,
        conversation["id"],
        "I work night shifts at the hospital.",
        "I will remember that you work nights.",
    )
    unrelated = conversations.create_conversation("Weekend plans")
    _add_exchange(
        conversations,
        unrelated["id"],
        "I enjoy hiking in the mountains on weekends.",
        "Hiking sounds relaxing.",
    )
    provider = ConceptEmbeddingProvider()
    indexer.embedding_provider = provider
    search.embedding_provider = provider
    assert indexer.backfill_conversations() == 2
    assert custom_embeddings_count(repo) == 2

    result = search.search("when am I free for a meeting?", limit=5)
    assert result["search_mode"] == "hybrid"
    assert result["total"] == 1
    assert result["results"][0]["conversation_id"] == conversation["id"]

    # Unrelated semantic neighborhood does not leak into results.
    assert search.search("quantum physics orbit")["total"] == 0

    # Failure/disablement degrades to keyword search without raising.
    search.embedding_provider = None
    keyword = search.search("hospital", limit=5)
    assert keyword["search_mode"] == "keyword"
    assert keyword["results"][0]["conversation_id"] == conversation["id"]


def custom_embeddings_count(repo: ConversationChunkRepository) -> int:
    with repo.database.connect() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM conversation_chunk_embeddings"
            ).fetchone()[0]
        )


def test_backfill_embeds_existing_chunks_without_reindexing(tmp_path):
    database, settings, repo, indexer, search = _indexed_database(tmp_path)
    conversations = ConversationRepository(database)
    conversation = conversations.create_conversation("Shift schedule")
    _add_exchange(
        conversations,
        conversation["id"],
        "I work night shifts at the hospital.",
        "I will remember that you work nights.",
    )
    # Index before embeddings are available, matching a pre-upgrade database.
    assert indexer.backfill_conversations() == 1
    assert custom_embeddings_count(repo) == 0

    provider = ConceptEmbeddingProvider()
    indexer.embedding_provider = provider
    search.embedding_provider = provider
    assert indexer.backfill_conversations() >= 1
    assert custom_embeddings_count(repo) >= 1
    assert indexer.backfill_conversations() == 0
    result = search.search("when am I free for a meeting?", limit=5)
    assert result["search_mode"] == "hybrid"
    assert result["results"][0]["conversation_id"] == conversation["id"]
