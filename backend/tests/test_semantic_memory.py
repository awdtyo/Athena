"""Offline tests for local semantic memory recall and graceful fallback."""

from __future__ import annotations

import re
from pathlib import Path

from backend.app.db import Database
from backend.app.embeddings import (
    EmbeddingProvider,
    UnavailableEmbeddingProvider,
)
from backend.app.memory import MemoryService
from backend.app.memory_repository import MemoryRepository

_FREE_MEETING = {
    "night",
    "nights",
    "work",
    "free",
    "meeting",
    "meetings",
    "schedule",
    "available",
    "shift",
    "shifts",
    "evening",
}
_PROGRAMMING = {"python", "backend", "code", "programming", "editor"}
_OUTDOORS = {"hiking", "mountain", "mountains", "trail", "weekend", "weekends"}


class ConceptEmbeddingProvider(EmbeddingProvider):
    """Deterministic bag-of-concepts provider used purely for tests."""

    provider_id = "fake"
    model_id = "fake:concepts"
    dim = 3

    def __init__(self, *, fail: bool = False, return_none: bool = False) -> None:
        self.fail = fail
        self.return_none = return_none
        self.calls = 0

    def embed(self, texts, *, allow_load: bool = False):
        self.calls += 1
        if self.fail:
            raise RuntimeError("synthetic embedding failure")
        if self.return_none:
            return None
        vectors = []
        for text in texts:
            tokens = set(re.findall(r"[a-z0-9_]+", str(text).lower()))
            vector = [0.0, 0.0, 0.0]
            if tokens & _FREE_MEETING:
                vector[0] = 1.0
            if tokens & _PROGRAMMING:
                vector[1] = 1.0
            if tokens & _OUTDOORS:
                vector[2] = 1.0
            vectors.append(vector)
        return vectors


def _service(tmp_path: Path, provider=None, **kwargs) -> MemoryService:
    database = Database(tmp_path / "semantic.db")
    database.initialize()
    return MemoryService(
        MemoryRepository(database),
        embedding_provider=provider,
        **kwargs,
    )


def test_semantic_memory_recall_paraphrase_and_tool_search(tmp_path):
    provider = ConceptEmbeddingProvider()
    service = _service(tmp_path, provider)
    working_nights = service.create(
        category="user_fact",
        content="I work nights at the hospital.",
        subject="schedule",
    )
    hiking = service.create(
        category="user_preference",
        content="I enjoy hiking in the mountains on weekends.",
    )
    stats = service.embedding_stats()
    assert stats["embedded"] == 2
    assert stats["stale"] == 0
    assert stats["ready"] is True

    query = "when am I free for a meeting?"
    results = service.retrieve_for_prompt(query)
    assert [item["id"] for item in results] == [working_nights["id"]]
    assert results[0]["relevance"] >= service.min_score
    assert all("hiking" not in item["content"].lower() for item in results)

    context = service.build_memory_context(results)
    assert context is not None
    assert "nights" in context
    assert len(context) <= service.max_prompt_chars

    tool_result = service.search_for_tool(query=query, limit=5)
    assert tool_result["total"] >= 1
    assert tool_result["memories"][0]["id"] == working_nights["id"]
    assert all(item["id"] != hiking["id"] for item in tool_result["memories"])


def test_embedding_updates_refresh_and_unrelated_query_stays_empty(tmp_path):
    provider = ConceptEmbeddingProvider()
    service = _service(tmp_path, provider)
    memory = service.create(
        category="user_fact",
        content="I work nights at the hospital.",
    )
    updated = service.update(
        memory["id"], content="I prefer Python for backend services."
    )
    assert service.get(memory["id"])["content"] == updated["content"]
    assert service.embedding_stats()["stale"] == 0
    programming = service.retrieve_for_prompt("Which Python backend tooling?")
    assert programming and programming[0]["id"] == memory["id"]
    # The old night-shift semantic neighborhood no longer matches.
    assert service.retrieve_for_prompt("when am I free for a meeting?") == []

    assert service.retrieve_for_prompt("quantum physics orbit") == []


def test_embeddings_disabled_or_failing_fall_back_to_fts(tmp_path):
    off_service = _service(tmp_path / "off", UnavailableEmbeddingProvider())
    memory = off_service.create(
        category="user_fact",
        content="I work nights at the hospital.",
    )
    assert off_service.embedding_stats()["embedded"] == 0
    assert off_service.backfill_embeddings(limit=10) == 0
    fallback = off_service.retrieve_for_prompt("work nights hospital")
    assert fallback and fallback[0]["id"] == memory["id"]
    assert off_service.search_for_tool(query="work nights")["memories"]

    failing_service = _service(
        tmp_path / "failing", ConceptEmbeddingProvider(fail=True)
    )
    failing_memory = failing_service.create(
        category="user_fact",
        content="I work nights at the hospital.",
    )
    assert failing_service.embedding_stats()["embedded"] == 0
    assert failing_service.retrieve_for_prompt("work nights")[0]["id"] == (
        failing_memory["id"]
    )

    none_service = _service(
        tmp_path / "none", ConceptEmbeddingProvider(return_none=True)
    )
    none_memory = none_service.create(
        category="user_fact",
        content="I work nights at the hospital.",
    )
    assert none_service.retrieve_for_prompt("work nights")[0]["id"] == (
        none_memory["id"]
    )


def test_memory_backfill_is_idempotent_after_late_provider(tmp_path):
    database = Database(tmp_path / "backfill.db")
    database.initialize()
    repo = MemoryRepository(database)
    service = MemoryService(repo, embedding_provider=None)
    service.create(category="user_fact", content="I work nights at the hospital.")
    service.create(
        category="user_preference",
        content="I enjoy hiking in the mountains on weekends.",
    )
    assert service.embedding_stats()["embedded"] == 0

    provider = ConceptEmbeddingProvider()
    service.embedding_provider = provider
    assert service.backfill_embeddings(limit=1) == 1
    assert service.backfill_embeddings(limit=10) == 1
    assert service.backfill_embeddings(limit=10) == 0
    assert service.embedding_stats()["stale"] == 0
    results = service.retrieve_for_prompt("when am I free for a meeting?")
    assert results and "nights" in results[0]["content"]
