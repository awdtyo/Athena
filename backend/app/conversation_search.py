"""Searchable past conversations: chunking, indexing and hybrid retrieval.

Completed user/assistant exchanges are chunked into bounded windows with a
small overlap, indexed into FTS5 and optionally embedded with the configured
local embedding provider. All indexing and retrieval are failure-tolerant and
degrade to FTS5/keyword search when embeddings are unavailable.
"""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Sequence

from backend.app.db import Database
from backend.app.memory_repository import tokenize_query
from backend.app.time_utils import utc_now_iso
from backend.app.vectors import (
    content_hash,
    pack_vector,
    top_k_similarity,
    unpack_vector,
)

logger = logging.getLogger("athena")

_NOISE_CONTENT = frozenset({"...", "…", "-", "—", "[cancelled]", "(cancelled)"})
_WS_RE = re.compile(r"\s+")


class ConversationSearchError(ValueError):
    """Raised for invalid conversation search arguments."""


def _content_tokens(text: str) -> set[str]:
    return {
        token.lower()
        for token in re.findall(r"[A-Za-z0-9_]+", text)
        if len(token) >= 2
    }


def _token_matches(query_token: str, content_tokens: set[str]) -> bool:
    if query_token in content_tokens:
        return True
    if len(query_token) < 4:
        return False
    return any(
        len(item) >= 4
        and (item.startswith(query_token) or query_token.startswith(item))
        for item in content_tokens
    )


def estimate_tokens(text: str) -> int:
    compact = str(text or "").strip()
    if not compact:
        return 0
    return max(1, (len(compact) + 3) // 4)


def _is_indexable_message(message: dict[str, Any]) -> bool:
    if message.get("role") not in {"user", "assistant"}:
        return False
    if message.get("status") != "complete":
        return False
    content = str(message.get("content") or "").strip()
    if len(content) < 2 or content in _NOISE_CONTENT:
        return False
    return True


def _split_long_text(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    if estimate_tokens(text) <= max_tokens:
        return [text]
    max_chars = max(200, int(max_tokens) * 4)
    overlap_chars = max(0, int(overlap_tokens) * 4)
    step = max(1, max_chars - overlap_chars)
    pieces: list[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(length, start + max_chars)
        if end < length:
            cut = text.rfind(" ", start, end)
            if cut > start + max_chars // 2:
                end = cut
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= length:
            break
        start = max(start + 1, end - overlap_chars)
    return pieces or [text]


def chunk_conversation(
    messages: Sequence[dict[str, Any]],
    *,
    target_tokens: int = 400,
    overlap_tokens: int = 50,
) -> list[dict[str, Any]]:
    """Group completed user/assistant turns into overlapping bounded chunks."""
    target = max(60, int(target_tokens))
    overlap = max(0, min(int(overlap_tokens), target // 2))
    max_tokens = max(target + 1, int(target * 1.15))
    min_flush_tokens = max(1, int(target * 0.5))

    segments: list[dict[str, Any]] = []
    for message in messages:
        if not _is_indexable_message(message):
            continue
        role = "User" if message.get("role") == "user" else "Assistant"
        message_id = str(message.get("id") or "")
        content = str(message.get("content") or "").strip()
        for piece in _split_long_text(content, target, overlap):
            segments.append(
                {
                    "role": role,
                    "message_id": message_id,
                    "content": piece,
                    "tokens": estimate_tokens(piece),
                }
            )
    if not segments:
        return []

    chunks: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    current_tokens = 0

    def make_chunk(parts: list[dict[str, Any]]) -> dict[str, Any]:
        content = "\n\n".join(
            f"{part['role']}: {part['content']}" for part in parts
        )
        roles = {part["role"] for part in parts if part["role"] != "Earlier"}
        if roles == {"User"}:
            role_label = "user"
        elif roles == {"Assistant"}:
            role_label = "assistant"
        else:
            role_label = "mixed"
        message_ids: list[str] = []
        for part in parts:
            if part["role"] == "Earlier":
                continue
            message_id = part["message_id"]
            if message_id and message_id not in message_ids:
                message_ids.append(message_id)
        anchor = next(
            (
                part["message_id"]
                for part in parts
                if part["role"] != "Earlier" and part["message_id"]
            ),
            parts[0].get("message_id"),
        )
        return {
            "seq": len(chunks),
            "role_label": role_label,
            "content": content,
            "token_estimate": estimate_tokens(content),
            "anchor_message_id": anchor,
            "message_ids": message_ids,
        }

    def flush() -> dict[str, Any] | None:
        nonlocal current, current_tokens
        if not current:
            return None
        chunk = make_chunk(current)
        chunks.append(chunk)
        overlap_segment: dict[str, Any] | None = None
        if overlap > 0:
            tail = chunk["content"][-overlap * 4 :].strip()
            if tail:
                last_message = next(
                    (
                        part["message_id"]
                        for part in reversed(current)
                        if part["role"] != "Earlier" and part["message_id"]
                    ),
                    current[-1].get("message_id"),
                )
                overlap_segment = {
                    "role": "Earlier",
                    "message_id": last_message,
                    "content": tail,
                    "tokens": estimate_tokens(tail),
                }
        current = []
        current_tokens = 0
        return overlap_segment

    for segment in segments:
        if (
            current
            and current_tokens >= min_flush_tokens
            and current_tokens + segment["tokens"] > max_tokens
        ):
            overlap_segment = flush()
            if overlap_segment is not None:
                current.append(overlap_segment)
                current_tokens += overlap_segment["tokens"]
        current.append(segment)
        current_tokens += segment["tokens"]
    if current:
        flush()
    return chunks


class ConversationChunkRepository:
    """Persistence, FTS5 search and vector candidates for conversation chunks."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT id, title, space_id, created_at, updated_at
                FROM conversations WHERE id = ?
                """,
                (conversation_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def get_messages_for_indexing(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, status, created_at
                FROM messages
                WHERE conversation_id = ?
                  AND role IN ('user', 'assistant')
                  AND status = 'complete'
                  AND content <> ''
                ORDER BY created_at ASC, rowid ASC
                """,
                (conversation_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def replace_chunks(
        self,
        conversation_id: str,
        chunks: Sequence[dict[str, Any]],
        *,
        space_id: str | None,
    ) -> None:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    "DELETE FROM conversation_chunks WHERE conversation_id = ?",
                    (conversation_id,),
                )
                for chunk in chunks:
                    conn.execute(
                        """
                        INSERT INTO conversation_chunks
                            (id, conversation_id, seq, role_label, content,
                             token_estimate, space_id, anchor_message_id,
                             message_ids_json, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"{conversation_id}:{chunk['seq']}",
                            conversation_id,
                            int(chunk["seq"]),
                            str(chunk.get("role_label") or "mixed"),
                            str(chunk.get("content") or ""),
                            int(chunk.get("token_estimate") or 0),
                            space_id,
                            chunk.get("anchor_message_id"),
                            json.dumps(chunk.get("message_ids") or []),
                            now,
                            now,
                        ),
                    )

    def list_conversation_chunks(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM conversation_chunks
                WHERE conversation_id = ?
                ORDER BY seq ASC
                """,
                (conversation_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_conversations_needing_index(self, limit: int = 8) -> list[str]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id
                FROM conversations c
                WHERE EXISTS (
                    SELECT 1 FROM messages m
                    WHERE m.conversation_id = c.id
                      AND m.role IN ('user', 'assistant')
                      AND m.status = 'complete'
                      AND m.content <> ''
                )
                AND NOT EXISTS (
                    SELECT 1 FROM conversation_chunks cc
                    WHERE cc.conversation_id = c.id
                      AND cc.updated_at >= c.updated_at
                )
                ORDER BY c.updated_at ASC, c.rowid ASC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
        return [str(row["id"]) for row in rows]

    def list_chunks_needing_embedding(
        self, model_id: str, *, limit: int = 32
    ) -> list[dict[str, str]]:
        """Chunks missing a current-model embedding or with a stale hash."""
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT cc.id, cc.content, e.model_id AS embedding_model_id,
                       e.content_hash AS embedding_hash
                FROM conversation_chunks cc
                LEFT JOIN conversation_chunk_embeddings e
                    ON e.chunk_id = cc.id
                ORDER BY cc.updated_at ASC, cc.rowid ASC
                """
            ).fetchall()
        missing: list[dict[str, str]] = []
        for row in rows:
            content = str(row["content"] or "")
            digest = content_hash(content)
            if (
                row["embedding_model_id"] == model_id
                and row["embedding_hash"] == digest
            ):
                continue
            missing.append(
                {"id": str(row["id"]), "content": content, "hash": digest}
            )
            if len(missing) >= max(1, int(limit)):
                break
        return missing

    def get_chunk_vectors(
        self, conversation_id: str, *, model_id: str
    ) -> dict[str, list[float]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT cc.content, e.dim, e.vector, e.content_hash
                FROM conversation_chunk_embeddings e
                JOIN conversation_chunks cc ON cc.id = e.chunk_id
                WHERE cc.conversation_id = ? AND e.model_id = ?
                """,
                (conversation_id, model_id),
            ).fetchall()
        cached: dict[str, list[float]] = {}
        for row in rows:
            digest = content_hash(str(row["content"]))
            if str(row["content_hash"]) != digest:
                continue
            vector = unpack_vector(row["vector"], int(row["dim"]))
            if vector:
                cached[digest] = vector
        return cached

    def save_chunk_embedding(
        self,
        chunk_id: str,
        *,
        model_id: str,
        vector: list[float],
        text_hash: str,
    ) -> None:
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO conversation_chunk_embeddings
                        (chunk_id, model_id, dim, vector, content_hash, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chunk_id) DO UPDATE SET
                        model_id = excluded.model_id,
                        dim = excluded.dim,
                        vector = excluded.vector,
                        content_hash = excluded.content_hash,
                        updated_at = excluded.updated_at
                    """,
                    (
                        chunk_id,
                        model_id,
                        len(vector),
                        pack_vector(vector),
                        text_hash,
                        utc_now_iso(),
                    ),
                )

    def fts_search(
        self,
        tokens: Sequence[str],
        *,
        space_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        if not tokens:
            return []
        match_query = " OR ".join(f'"{token}"' for token in tokens)
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT cc.*, c.title AS conversation_title,
                       c.created_at AS conversation_created_at,
                       c.updated_at AS conversation_updated_at,
                       bm25(conversation_chunks_fts) AS _rank
                FROM conversation_chunks_fts f
                JOIN conversation_chunks cc ON cc.id = f.chunk_id
                JOIN conversations c ON c.id = cc.conversation_id
                WHERE conversation_chunks_fts MATCH ?
                  AND (cc.space_id IS NULL OR cc.space_id = ?)
                ORDER BY _rank ASC, c.updated_at DESC
                LIMIT ?
                """,
                (match_query, space_id, max(1, int(limit))),
            ).fetchall()
        return [dict(row) for row in rows]

    def vector_candidates(
        self,
        query_vector: list[float],
        *,
        model_id: str,
        space_id: str | None = None,
        limit: int = 50,
    ) -> list[tuple[dict[str, Any], float]]:
        if not query_vector:
            return []
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT cc.*, c.title AS conversation_title,
                       c.created_at AS conversation_created_at,
                       c.updated_at AS conversation_updated_at,
                       e.dim AS _embedding_dim, e.vector AS _embedding_vector,
                       e.content_hash AS _embedding_hash
                FROM conversation_chunk_embeddings e
                JOIN conversation_chunks cc ON cc.id = e.chunk_id
                JOIN conversations c ON c.id = cc.conversation_id
                WHERE e.model_id = ?
                  AND (cc.space_id IS NULL OR cc.space_id = ?)
                """,
                (model_id, space_id),
            ).fetchall()
        vectors: list[tuple[str, list[float]]] = []
        metadata: dict[str, dict[str, Any]] = {}
        for row in rows:
            chunk = dict(row)
            dim = int(chunk.pop("_embedding_dim", 0) or 0)
            raw = chunk.pop("_embedding_vector", None)
            stored_hash = chunk.pop("_embedding_hash", None)
            if stored_hash != content_hash(str(chunk.get("content") or "")):
                continue
            vector = unpack_vector(raw, dim)
            if len(vector) != len(query_vector):
                continue
            chunk_id = str(chunk["id"])
            vectors.append((chunk_id, vector))
            metadata[chunk_id] = chunk
        ranked = top_k_similarity(vectors, query_vector, limit=limit)
        return [
            (metadata[chunk_id], score)
            for chunk_id, score in ranked
            if chunk_id in metadata
        ]

    def embedding_stats(self, model_id: str) -> dict[str, int]:
        with self.database.connect() as conn:
            chunk_row = conn.execute(
                "SELECT COUNT(*) AS total FROM conversation_chunks"
            ).fetchone()
            embedded_row = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM conversation_chunk_embeddings e
                JOIN conversation_chunks cc ON cc.id = e.chunk_id
                WHERE e.model_id = ?
                """,
                (model_id,),
            ).fetchone()
        total = int(chunk_row["total"]) if chunk_row else 0
        embedded = int(embedded_row["total"]) if embedded_row else 0
        return {"chunks": total, "embedded": embedded}


class ConversationIndexer:
    """Builds and refreshes conversation chunks and their embeddings."""

    def __init__(
        self,
        repository: ConversationChunkRepository,
        *,
        settings: Any,
        embedding_provider: Any | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.embedding_provider = embedding_provider

    def _semantic_ready(self) -> bool:
        provider = self.embedding_provider
        if provider is None:
            return False
        try:
            return bool(
                getattr(provider, "enabled", False)
                and provider.available
                and provider.is_ready
            )
        except Exception:
            return False

    def index_conversation(self, conversation_id: str) -> bool:
        if not bool(getattr(self.settings, "conversation_index_enabled", True)):
            return False
        conversation = self.repository.get_conversation(conversation_id)
        if conversation is None:
            return False
        target = int(
            getattr(self.settings, "conversation_chunk_target_tokens", 400) or 400
        )
        overlap = int(
            getattr(self.settings, "conversation_chunk_overlap_tokens", 50) or 50
        )
        messages = self.repository.get_messages_for_indexing(conversation_id)
        chunks = chunk_conversation(
            messages, target_tokens=target, overlap_tokens=overlap
        )
        provider = self.embedding_provider
        model_id = (
            str(getattr(provider, "model_id", "") or "")
            if self._semantic_ready() and provider is not None
            else ""
        )
        cached = (
            self.repository.get_chunk_vectors(conversation_id, model_id=model_id)
            if model_id
            else {}
        )
        self.repository.replace_chunks(
            conversation_id, chunks, space_id=conversation.get("space_id")
        )
        if not model_id or not chunks or provider is None:
            return True
        reused: list[tuple[str, list[float], str]] = []
        missing: list[tuple[str, str, str]] = []
        for chunk in chunks:
            chunk_id = f"{conversation_id}:{chunk['seq']}"
            digest = content_hash(str(chunk["content"]))
            vector = cached.get(digest)
            if vector:
                reused.append((chunk_id, vector, digest))
            else:
                missing.append((chunk_id, str(chunk["content"]), digest))
        try:
            for chunk_id, vector, digest in reused:
                self.repository.save_chunk_embedding(
                    chunk_id,
                    model_id=model_id,
                    vector=vector,
                    text_hash=digest,
                )
            batch_size = max(
                1, int(getattr(self.settings, "embeddings_batch_size", 32) or 32)
            )
            for start in range(0, len(missing), batch_size):
                batch = missing[start : start + batch_size]
                vectors = provider.embed(
                    [item[1] for item in batch], allow_load=False
                )
                if not vectors or len(vectors) != len(batch):
                    break
                for (chunk_id, _content, digest), vector in zip(batch, vectors):
                    if not vector:
                        continue
                    self.repository.save_chunk_embedding(
                        chunk_id,
                        model_id=model_id,
                        vector=vector,
                        text_hash=digest,
                    )
        except Exception as exc:
            logger.warning(
                "conversation_chunk_embedding_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
        return True

    def index_conversation_safe(self, conversation_id: str) -> bool:
        try:
            return self.index_conversation(conversation_id)
        except Exception as exc:
            logger.warning(
                "conversation_index_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return False

    def backfill_conversations(self, *, limit: int | None = None) -> int:
        if not bool(getattr(self.settings, "conversation_index_enabled", True)):
            return 0
        batch = int(
            limit
            if limit is not None
            else getattr(self.settings, "conversation_index_batch_size", 8)
        )
        try:
            conversation_ids = self.repository.list_conversations_needing_index(
                max(1, batch)
            )
        except Exception as exc:
            logger.warning(
                "conversation_backfill_query_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return 0
        indexed = 0
        for conversation_id in conversation_ids:
            if self.index_conversation_safe(conversation_id):
                indexed += 1
        embedded = self.backfill_missing_chunk_embeddings()
        return indexed + embedded

    def backfill_missing_chunk_embeddings(
        self, *, limit: int | None = None
    ) -> int:
        """Embed already-indexed chunks that lack vectors for the active model."""
        if not bool(getattr(self.settings, "conversation_index_enabled", True)):
            return 0
        provider = self.embedding_provider
        if provider is None or not self._semantic_ready():
            return 0
        model_id = str(getattr(provider, "model_id", "") or "")
        if not model_id:
            return 0
        batch_size = max(
            1, int(getattr(self.settings, "embeddings_batch_size", 32) or 32)
        )
        chunk_limit = max(
            1, int(limit) if limit is not None else batch_size
        )
        try:
            chunks = self.repository.list_chunks_needing_embedding(
                model_id, limit=chunk_limit
            )
        except Exception as exc:
            logger.warning(
                "conversation_backfill_query_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return 0
        saved = 0
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            try:
                vectors = provider.embed(
                    [item["content"] for item in batch], allow_load=False
                )
            except Exception as exc:
                logger.warning(
                    "conversation_chunk_embedding_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
                return saved
            if not vectors or len(vectors) != len(batch):
                break
            for item, vector in zip(batch, vectors):
                if not vector:
                    continue
                try:
                    self.repository.save_chunk_embedding(
                        item["id"],
                        model_id=model_id,
                        vector=vector,
                        text_hash=item["hash"],
                    )
                except Exception as exc:
                    logger.warning(
                        "conversation_chunk_embedding_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
                    return saved
                saved += 1
        return saved

    def embedding_stats(self) -> dict[str, Any]:
        provider = self.embedding_provider
        status = (
            provider.status()
            if provider is not None
            else {"provider": "off", "enabled": False, "ready": False}
        )
        model_id = str(getattr(provider, "model_id", "") or "") if provider else ""
        if not model_id or not self._semantic_ready():
            return {**status, "chunks": 0, "embedded": 0}
        try:
            stats = self.repository.embedding_stats(model_id)
        except Exception:
            stats = {"chunks": 0, "embedded": 0}
        return {**status, **stats}


def _parse_date_bound(value: str | None, *, end: bool) -> datetime | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) == 10:
        try:
            day = datetime.strptime(cleaned, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise ConversationSearchError("Invalid date filter.") from exc
        if end:
            return day + timedelta(days=1) - timedelta(microseconds=1)
        return day
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ConversationSearchError("Invalid date filter.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _timestamp(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _lexical_score(tokens: Sequence[str], content: str) -> float:
    if not tokens:
        return 0.0
    content_tokens = _content_tokens(content)
    matched = sum(1 for token in tokens if _token_matches(token, content_tokens))
    return matched / len(tokens)


def _recency_nudge(value: Any) -> float:
    stamp = _timestamp(value)
    if stamp is None:
        return 0.0
    age_days = max(0.0, (datetime.now(timezone.utc) - stamp).total_seconds() / 86400.0)
    return 0.01 * math.exp(-age_days / 90.0)


def _make_snippet(content: str, tokens: Sequence[str], *, max_chars: int = 220) -> str:
    compact = _WS_RE.sub(" ", str(content or "")).strip()
    if len(compact) <= max_chars:
        return compact
    lowered = compact.lower()
    position = -1
    for token in tokens:
        index = lowered.find(token.lower())
        if index >= 0 and (position < 0 or index < position):
            position = index
    if position < 0:
        start = 0
    else:
        start = max(0, position - max_chars // 3)
    end = min(len(compact), start + max_chars)
    snippet = compact[start:end].strip()
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(compact) else ""
    return f"{prefix}{snippet}{suffix}"


class ConversationSearchService:
    """Hybrid FTS5 + vector search over past completed conversation chunks."""

    def __init__(
        self,
        repository: ConversationChunkRepository,
        *,
        settings: Any,
        embedding_provider: Any | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings
        self.embedding_provider = embedding_provider

    def _semantic_ready(self) -> bool:
        provider = self.embedding_provider
        if provider is None:
            return False
        try:
            return bool(
                getattr(provider, "enabled", False)
                and provider.available
                and provider.is_ready
            )
        except Exception:
            return False

    def search(
        self,
        query: Any,
        *,
        limit: Any = None,
        space_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(query, str):
            raise ConversationSearchError("Conversation search query must be text.")
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ConversationSearchError("Conversation search query is required.")
        if len(cleaned_query) > 200:
            raise ConversationSearchError(
                "Conversation search query must be 200 characters or fewer."
            )
        max_results = int(
            getattr(self.settings, "conversation_search_max_results", 5) or 5
        )
        if limit is None:
            effective_limit = max_results
        else:
            if isinstance(limit, bool) or not isinstance(limit, int):
                raise ConversationSearchError(
                    "Conversation search limit must be an integer."
                )
            if limit < 1 or limit > 10:
                raise ConversationSearchError(
                    "Conversation search limit must be between 1 and 10."
                )
            effective_limit = min(limit, 10)
        start = _parse_date_bound(date_from, end=False)
        end = _parse_date_bound(date_to, end=True)
        if start is not None and end is not None and start > end:
            raise ConversationSearchError("date_from must not be after date_to.")
        cleaned_space = space_id.strip() if isinstance(space_id, str) else None
        if cleaned_space == "":
            cleaned_space = None

        tokens = tokenize_query(cleaned_query)
        candidate_limit = max(20, effective_limit * 10)
        candidates: dict[str, dict[str, Any]] = {}
        vector_scores: dict[str, float] = {}
        semantic_ready = self._semantic_ready()
        provider = self.embedding_provider
        model_id = str(getattr(provider, "model_id", "") or "") if provider else ""
        if tokens:
            try:
                for row in self.repository.fts_search(
                    tokens, space_id=cleaned_space, limit=candidate_limit
                ):
                    candidates[str(row["id"])] = row
            except Exception as exc:
                logger.warning(
                    "conversation_fts_failed",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
        if semantic_ready and provider is not None and model_id:
            try:
                query_vector = provider.embed_one(cleaned_query, allow_load=False)
            except Exception:
                query_vector = None
            if query_vector:
                try:
                    for row, score in self.repository.vector_candidates(
                        query_vector,
                        model_id=model_id,
                        space_id=cleaned_space,
                        limit=candidate_limit,
                    ):
                        chunk_id = str(row["id"])
                        candidates.setdefault(chunk_id, row)
                        vector_scores[chunk_id] = max(0.0, min(1.0, float(score)))
                except Exception as exc:
                    logger.warning(
                        "conversation_vector_failed",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )

        weight = max(
            0.0,
            min(
                1.0,
                float(getattr(self.settings, "memory_vector_weight", 0.5) or 0.5),
            ),
        )
        min_score = float(
            getattr(self.settings, "conversation_search_min_score", 0.25) or 0.25
        )
        scored: list[tuple[float, dict[str, Any]]] = []
        for chunk_id, row in candidates.items():
            content = str(row.get("content") or "")
            keyword_score = _lexical_score(tokens, content)
            vector_score = vector_scores.get(chunk_id, 0.0)
            score = (1.0 - weight) * keyword_score + weight * vector_score
            score += _recency_nudge(row.get("conversation_updated_at"))
            score = max(0.0, min(1.0, score))
            if score < min_score:
                continue
            stamp = _timestamp(row.get("conversation_updated_at")) or _timestamp(
                row.get("conversation_created_at")
            )
            if start is not None and (stamp is None or stamp < start):
                continue
            if end is not None and (stamp is None or stamp > end):
                continue
            scored.append((score, row))
        scored.sort(
            key=lambda item: (
                -item[0],
                str(item[1].get("conversation_updated_at") or ""),
            ),
            reverse=False,
        )
        best_per_conversation: dict[str, tuple[float, dict[str, Any]]] = {}
        for score, row in scored:
            conversation_id = str(row.get("conversation_id") or "")
            if not conversation_id:
                continue
            existing = best_per_conversation.get(conversation_id)
            if existing is None or score > existing[0]:
                best_per_conversation[conversation_id] = (score, row)
        ordered = sorted(
            best_per_conversation.values(),
            key=lambda item: (
                -item[0],
                str(item[1].get("conversation_updated_at") or ""),
            ),
        )
        total = len(ordered)
        results: list[dict[str, Any]] = []
        for score, row in ordered[:effective_limit]:
            results.append(
                {
                    "conversation_id": row.get("conversation_id"),
                    "conversation_title": row.get("conversation_title")
                    or "Conversation",
                    "snippet": _make_snippet(
                        str(row.get("content") or ""), tokens
                    ),
                    "anchor_message_id": row.get("anchor_message_id"),
                    "role_label": row.get("role_label"),
                    "seq": row.get("seq"),
                    "score": round(float(score), 4),
                    "created_at": row.get("conversation_created_at"),
                    "updated_at": row.get("conversation_updated_at"),
                }
            )
        return {
            "query": cleaned_query,
            "results": results,
            "total": total,
            "returned": len(results),
            "has_more": total > len(results),
            "search_mode": "hybrid" if semantic_ready else "keyword",
        }
