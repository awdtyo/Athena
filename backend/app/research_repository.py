"""SQLite persistence for research sources and their fetch status."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso

SOURCE_STATUSES: tuple[str, ...] = ("unverified", "fetched", "failed")


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


class ResearchRepository:
    """Parameterized storage for source snippets and extracted page text."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get_source(self, source_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM research_sources WHERE id = ?", (source_id,)
            ).fetchone()
        return _row(row)

    def get_source_by_url(self, url: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM research_sources WHERE url = ?", (url,)
            ).fetchone()
        return _row(row)

    def list_sources(
        self,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM research_sources {where}",
                params,
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT * FROM research_sources
                {where}
                ORDER BY
                    CASE status
                        WHEN 'fetched' THEN 0
                        WHEN 'unverified' THEN 1
                        ELSE 2
                    END,
                    updated_at DESC,
                    rowid DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return (
            [dict(row) for row in rows],
            int(total_row["total"]) if total_row else 0,
        )

    def upsert_search_result(
        self,
        *,
        url: str,
        title: str,
        domain: str,
        snippet: str,
        provider: str = "",
        published_date: str | None = None,
    ) -> dict[str, Any]:
        """Store a search hit as an unverified source without downgrading reads."""
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT * FROM research_sources WHERE url = ?", (url,)
                ).fetchone()
                if existing is None:
                    source_id = str(uuid4())
                    conn.execute(
                        """
                        INSERT INTO research_sources
                            (id, url, title, domain, snippet, status,
                             provider, published_date,
                             fetched_at, content_type, extracted_text,
                             word_count, error_code, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 'unverified',
                                ?, ?,
                                NULL, '', '', 0, NULL, ?, ?)
                        """,
                        (
                            source_id,
                            url,
                            title,
                            domain,
                            snippet,
                            provider,
                            published_date,
                            now,
                            now,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE research_sources
                        SET title = ?, domain = ?, snippet = ?,
                            provider = ?, published_date = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            title or existing["title"],
                            domain or existing["domain"],
                            snippet or existing["snippet"],
                            provider
                            or (
                                existing["provider"]
                                if "provider" in existing.keys()
                                else ""
                            )
                            or "",
                            published_date
                            or (
                                existing["published_date"]
                                if "published_date" in existing.keys()
                                else None
                            ),
                            now,
                            existing["id"],
                        ),
                    )
        source = self.get_source_by_url(url)
        if source is None:  # pragma: no cover - defensive
            raise RuntimeError("research source was not persisted")
        return source

    def mark_fetched(
        self,
        *,
        url: str,
        title: str,
        domain: str,
        snippet: str,
        content_type: str,
        extracted_text: str,
        word_count: int,
        fetched_at: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT * FROM research_sources WHERE url = ?", (url,)
                ).fetchone()
                if existing is None:
                    source_id = str(uuid4())
                    conn.execute(
                        """
                        INSERT INTO research_sources
                            (id, url, title, domain, snippet, status,
                             fetched_at, content_type, extracted_text,
                             word_count, error_code, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 'fetched',
                                ?, ?, ?, ?, NULL, ?, ?)
                        """,
                        (
                            source_id,
                            url,
                            title,
                            domain,
                            snippet,
                            fetched_at,
                            content_type,
                            extracted_text,
                            word_count,
                            now,
                            now,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE research_sources
                        SET title = ?, domain = ?, snippet = ?,
                            status = 'fetched', fetched_at = ?,
                            content_type = ?, extracted_text = ?,
                            word_count = ?, error_code = NULL,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            title or existing["title"],
                            domain or existing["domain"],
                            snippet or existing["snippet"],
                            fetched_at,
                            content_type,
                            extracted_text,
                            word_count,
                            now,
                            existing["id"],
                        ),
                    )
        source = self.get_source_by_url(url)
        if source is None:  # pragma: no cover - defensive
            raise RuntimeError("research source was not persisted")
        return source

    def mark_failed(
        self,
        *,
        url: str,
        error_code: str,
        title: str = "",
        domain: str = "",
        snippet: str = "",
    ) -> dict[str, Any]:
        """Record a failed fetch; previously extracted text is cleared."""
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT * FROM research_sources WHERE url = ?", (url,)
                ).fetchone()
                if existing is None:
                    source_id = str(uuid4())
                    conn.execute(
                        """
                        INSERT INTO research_sources
                            (id, url, title, domain, snippet, status,
                             fetched_at, content_type, extracted_text,
                             word_count, error_code, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 'failed',
                                NULL, '', '', 0, ?, ?, ?)
                        """,
                        (
                            source_id,
                            url,
                            title,
                            domain,
                            snippet,
                            error_code,
                            now,
                            now,
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE research_sources
                        SET title = ?, domain = ?, snippet = ?,
                            status = 'failed', fetched_at = NULL,
                            content_type = '', extracted_text = '',
                            word_count = 0, error_code = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            title or existing["title"],
                            domain or existing["domain"],
                            snippet or existing["snippet"],
                            error_code,
                            now,
                            existing["id"],
                        ),
                    )
        source = self.get_source_by_url(url)
        if source is None:  # pragma: no cover - defensive
            raise RuntimeError("research source was not persisted")
        return source

    def counts_by_status(self) -> dict[str, int]:
        counts = {status: 0 for status in SOURCE_STATUSES}
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT status, COUNT(*) AS total
                FROM research_sources
                GROUP BY status
                """
            ).fetchall()
        for row in rows:
            if row["status"] in counts:
                counts[row["status"]] = int(row["total"])
        return counts

    def create_run(self, *, question: str, mode: str) -> dict[str, Any]:
        """Create a running ask record before the SSE pipeline starts."""
        run_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO research_runs
                        (id, question, mode, status, created_at, updated_at)
                    VALUES (?, ?, ?, 'running', ?, ?)
                    """,
                    (run_id, question, mode, now, now),
                )
        record = self.get_run(run_id)
        if record is None:  # pragma: no cover - defensive
            raise RuntimeError("research run was not persisted")
        return record

    def finish_run(
        self,
        run_id: str,
        *,
        provider: str,
        payload: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Persist the safe final payload of a completed research run."""
        now = utc_now_iso()
        plan = payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
        queries = plan.get("queries") if isinstance(plan.get("queries"), list) else []
        sources = (
            payload.get("sources") if isinstance(payload.get("sources"), list) else []
        )
        citations = (
            payload.get("citations")
            if isinstance(payload.get("citations"), list)
            else []
        )
        invalid = (
            payload.get("invalid_citations")
            if isinstance(payload.get("invalid_citations"), list)
            else []
        )
        warnings = (
            payload.get("warnings") if isinstance(payload.get("warnings"), list) else []
        )
        grounding = (
            payload.get("grounding")
            if isinstance(payload.get("grounding"), dict)
            else {}
        )
        attribution = (
            payload.get("attribution")
            if isinstance(payload.get("attribution"), dict)
            else {}
        )
        usage = (
            payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
        )
        answer = payload.get("answer") if isinstance(payload.get("answer"), str) else ""
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE research_runs
                    SET status = 'completed', provider = ?, answer = ?,
                        plan_json = ?, queries_json = ?, sources_json = ?,
                        citations_json = ?, invalid_citations_json = ?,
                        warnings_json = ?, grounding_json = ?,
                        attribution_json = ?, usage_json = ?,
                        error_code = NULL, error_message = NULL,
                        updated_at = ?, completed_at = ?
                    WHERE id = ?
                    """,
                    (
                        provider,
                        answer,
                        json.dumps(plan, ensure_ascii=False),
                        json.dumps(queries, ensure_ascii=False),
                        json.dumps(sources, ensure_ascii=False),
                        json.dumps(citations, ensure_ascii=False),
                        json.dumps(invalid, ensure_ascii=False),
                        json.dumps(warnings, ensure_ascii=False),
                        json.dumps(grounding, ensure_ascii=False),
                        json.dumps(attribution, ensure_ascii=False),
                        json.dumps(usage, ensure_ascii=False),
                        now,
                        now,
                        run_id,
                    ),
                )
        return self.get_run(run_id)

    def fail_run(
        self,
        run_id: str,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        """Mark a run failed using only caller-provided safe error text."""
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE research_runs
                    SET status = 'failed', error_code = ?, error_message = ?,
                        updated_at = ?, completed_at = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (error_code, error_message, now, now, run_id),
                )

    def cancel_run(self, run_id: str) -> None:
        """Mark a still-running ask record cancelled (e.g. client disconnect)."""
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    UPDATE research_runs
                    SET status = 'cancelled', updated_at = ?, completed_at = ?
                    WHERE id = ? AND status = 'running'
                    """,
                    (now, now, run_id),
                )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM research_runs WHERE id = ?", (run_id,)
            ).fetchone()
        return _row(row)

    def list_runs(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        with self.database.connect() as conn:
            total_row = conn.execute(
                "SELECT COUNT(*) AS total FROM research_runs"
            ).fetchone()
            rows = conn.execute(
                """
                SELECT id, question, mode, status, provider,
                       sources_json, citations_json,
                       error_code, error_message,
                       created_at, updated_at, completed_at
                FROM research_runs
                ORDER BY created_at DESC, rowid DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return (
            [dict(row) for row in rows],
            int(total_row["total"]) if total_row else 0,
        )
