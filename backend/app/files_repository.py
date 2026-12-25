"""SQLite persistence for processed documents."""

from __future__ import annotations

import json
import sqlite3
from typing import Any
from uuid import uuid4

from backend.app.db import Database
from backend.app.time_utils import utc_now_iso


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


class FilesRepository:
    """Parameterized storage for processed document records."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_document(
        self,
        *,
        root_id: str,
        relative_path: str,
        display_name: str,
        extension: str,
        media_type: str,
        size_bytes: int,
        source_modified_at: str | None,
        extracted_text: str,
        metadata: dict[str, Any],
        tables: list[dict[str, Any]],
        warnings: list[str],
        word_count: int,
        char_count: int,
    ) -> dict[str, Any]:
        document_id = str(uuid4())
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO documents
                        (id, root_id, relative_path, display_name, extension,
                         media_type, size_bytes, source_modified_at,
                         extracted_text, metadata_json, tables_json,
                         warnings_json, word_count, char_count, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        root_id,
                        relative_path,
                        display_name,
                        extension,
                        media_type,
                        size_bytes,
                        source_modified_at,
                        extracted_text,
                        json.dumps(metadata, ensure_ascii=False),
                        json.dumps(tables, ensure_ascii=False),
                        json.dumps(warnings, ensure_ascii=False),
                        word_count,
                        char_count,
                        now,
                    ),
                )
        record = self.get_document(document_id)
        if record is None:  # pragma: no cover - defensive
            raise RuntimeError("processed document was not persisted")
        return record

    def get_document(self, document_id: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
        return _row(row)

    def list_documents(
        self,
        *,
        root_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = ["COALESCE(source, 'root') = 'root'"]
        params: list[Any] = []
        if root_id:
            clauses.append("root_id = ?")
            params.append(root_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.database.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM documents {where}", params
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT * FROM documents
                {where}
                ORDER BY created_at DESC, rowid DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return (
            [dict(row) for row in rows],
            int(total_row["total"]) if total_row else 0,
        )

    def delete_document(self, document_id: str) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM documents WHERE id = ?", (document_id,)
                )
                return cursor.rowcount > 0

    def count_documents(self) -> int:
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total FROM documents "
                "WHERE COALESCE(source, 'root') = 'root'"
            ).fetchone()
        return int(row["total"]) if row else 0

    # ------------------------------------------------------------------
    # Managed upload library persistence
    # ------------------------------------------------------------------

    def create_upload_document(
        self,
        *,
        document_id: str,
        storage_id: str,
        display_name: str,
        extension: str,
        media_type: str,
        size_bytes: int,
        content_hash: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO documents
                        (id, root_id, relative_path, display_name, extension,
                         media_type, size_bytes, source_modified_at,
                         extracted_text, metadata_json, tables_json,
                         warnings_json, word_count, char_count, created_at,
                         source, storage_id, content_hash, status,
                         analysis_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        "upload-library",
                        f"uploads/{storage_id}",
                        display_name,
                        extension,
                        media_type,
                        size_bytes,
                        None,
                        "",
                        "{}",
                        "[]",
                        "[]",
                        0,
                        0,
                        now,
                        "upload",
                        storage_id,
                        content_hash,
                        "uploading",
                        "{}",
                        now,
                    ),
                )
        record = self.get_document(document_id)
        if record is None:  # pragma: no cover - defensive
            raise RuntimeError("uploaded document was not persisted")
        return record

    def find_upload_by_hash(self, content_hash: str) -> dict[str, Any] | None:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM documents
                WHERE source = 'upload' AND content_hash = ?
                """,
                (content_hash,),
            ).fetchone()
        return _row(row)

    def set_upload_status(
        self,
        document_id: str,
        status: str,
        *,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> bool:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE documents
                    SET status = ?, error_code = ?, error_message = ?,
                        updated_at = ?
                    WHERE id = ? AND source = 'upload'
                    """,
                    (status, error_code, error_message, utc_now_iso(), document_id),
                )
                return cursor.rowcount > 0

    def fail_interrupted_uploads(self) -> int:
        with self.database.connect() as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE documents
                    SET status = 'failed', error_code = 'upload_interrupted',
                        error_message = 'The upload was interrupted before it finished.',
                        updated_at = ?
                    WHERE source = 'upload' AND status = 'uploading'
                    """,
                    (utc_now_iso(),),
                )
                return cursor.rowcount

    def list_pending_upload_documents(self, limit: int = 10) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                WHERE source = 'upload' AND status IN ('processing', 'uploading')
                ORDER BY created_at ASC, rowid ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_upload_documents(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses = ["source = 'upload'"]
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = "WHERE " + " AND ".join(clauses)
        with self.database.connect() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS total FROM documents {where}", params
            ).fetchone()
            rows = conn.execute(
                f"""
                SELECT * FROM documents
                {where}
                ORDER BY created_at DESC, rowid DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return (
            [dict(row) for row in rows],
            int(total_row["total"]) if total_row else 0,
        )

    def count_upload_usage(self) -> tuple[int, int]:
        with self.database.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total, COALESCE(SUM(size_bytes), 0) AS bytes
                FROM documents WHERE source = 'upload'
                """
            ).fetchone()
        return (int(row["total"]), int(row["bytes"])) if row else (0, 0)

    def finalize_upload(
        self,
        document_id: str,
        *,
        status: str,
        extracted_text: str,
        metadata: dict[str, Any],
        tables: list[dict[str, Any]],
        warnings: list[str],
        word_count: int,
        char_count: int,
        analysis: dict[str, Any],
        chunks: list[dict[str, Any]],
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> dict[str, Any] | None:
        """Persist extraction, analysis and chunks atomically for one upload."""
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT id FROM documents WHERE id = ? AND source = 'upload'",
                    (document_id,),
                ).fetchone()
                if existing is None:
                    return None
                conn.execute(
                    """
                    UPDATE documents
                    SET extracted_text = ?, metadata_json = ?, tables_json = ?,
                        warnings_json = ?, word_count = ?, char_count = ?,
                        analysis_json = ?, status = ?, error_code = ?,
                        error_message = ?, chunk_count = ?, updated_at = ?
                    WHERE id = ? AND source = 'upload'
                    """,
                    (
                        extracted_text,
                        json.dumps(metadata, ensure_ascii=False),
                        json.dumps(tables, ensure_ascii=False),
                        json.dumps(warnings, ensure_ascii=False),
                        word_count,
                        char_count,
                        json.dumps(analysis, ensure_ascii=False),
                        status,
                        error_code,
                        error_message,
                        len(chunks),
                        now,
                        document_id,
                    ),
                )
                conn.execute(
                    "DELETE FROM document_chunks WHERE document_id = ?",
                    (document_id,),
                )
                for seq, chunk in enumerate(chunks):
                    conn.execute(
                        """
                        INSERT INTO document_chunks
                            (id, document_id, seq, content, locator_type,
                             locator, locator_index, section, char_start,
                             char_end, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"{document_id}-c{seq}",
                            document_id,
                            seq,
                            str(chunk.get("content") or ""),
                            str(chunk.get("locator_type") or "text"),
                            str(chunk.get("locator") or ""),
                            chunk.get("locator_index"),
                            chunk.get("section"),
                            int(chunk.get("char_start") or 0),
                            int(chunk.get("char_end") or 0),
                            now,
                        ),
                    )
        return self.get_document(document_id)

    def list_document_chunks(self, document_id: str) -> list[dict[str, Any]]:
        with self.database.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM document_chunks
                WHERE document_id = ?
                ORDER BY seq ASC
                """,
                (document_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def search_upload_chunks(
        self,
        match_query: str,
        *,
        document_ids: list[str] | None = None,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        clauses = ["document_chunks_fts MATCH ?", "d.source = 'upload'"]
        params: list[Any] = [match_query]
        if document_ids:
            placeholders = ", ".join("?" for _ in document_ids)
            clauses.append(f"d.id IN ({placeholders})")
            params.extend(document_ids)
        params.append(limit)
        sql = f"""
            SELECT c.id AS chunk_id, c.document_id, c.seq, c.content,
                   c.locator_type, c.locator, c.locator_index, c.section,
                   c.char_start, c.char_end, d.display_name, d.extension,
                   d.media_type, d.word_count,
                   bm25(document_chunks_fts) AS rank
            FROM document_chunks_fts
            JOIN document_chunks c ON c.id = document_chunks_fts.chunk_id
            JOIN documents d ON d.id = c.document_id
            WHERE {' AND '.join(clauses)}
            ORDER BY rank ASC, c.seq ASC
            LIMIT ?
        """
        try:
            with self.database.connect() as conn:
                rows = conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            return []
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # Cached Google Drive document index and search
    # ------------------------------------------------------------------

    def get_drive_document(self, file_id: str) -> dict[str, Any] | None:
        document_id = f"drive:{file_id}"
        with self.database.connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = ? AND source = 'drive'",
                (document_id,),
            ).fetchone()
        return _row(row)

    def replace_drive_document(
        self,
        *,
        file_id: str,
        display_name: str,
        extension: str,
        media_type: str,
        size_bytes: int,
        source_modified_at: str | None,
        extracted_text: str,
        metadata: dict[str, Any],
        tables: list[dict[str, Any]],
        warnings: list[str],
        word_count: int,
        char_count: int,
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Atomically upsert one cached Drive file and its chunk index."""
        document_id = f"drive:{file_id}"
        now = utc_now_iso()
        with self.database.connect() as conn:
            with conn:
                existing = conn.execute(
                    "SELECT id FROM documents WHERE id = ?",
                    (document_id,),
                ).fetchone()
                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO documents
                            (id, root_id, relative_path, display_name,
                             extension, media_type, size_bytes,
                             source_modified_at, extracted_text,
                             metadata_json, tables_json, warnings_json,
                             word_count, char_count, created_at, source,
                             storage_id, content_hash, status, error_code,
                             error_message, analysis_json, updated_at,
                             chunk_count, duplicate_of)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                                ?, 'drive', NULL, NULL, 'ready', NULL, NULL,
                                ?, ?, ?, NULL)
                        """,
                        (
                            document_id,
                            "google-drive",
                            f"drive/{file_id}",
                            display_name,
                            extension,
                            media_type,
                            size_bytes,
                            source_modified_at,
                            extracted_text,
                            json.dumps(metadata, ensure_ascii=False),
                            json.dumps(tables, ensure_ascii=False),
                            json.dumps(warnings, ensure_ascii=False),
                            word_count,
                            char_count,
                            now,
                            json.dumps(metadata, ensure_ascii=False),
                            now,
                            len(chunks),
                        ),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE documents
                        SET display_name = ?, extension = ?, media_type = ?,
                            size_bytes = ?, source_modified_at = ?,
                            extracted_text = ?, metadata_json = ?,
                            tables_json = ?, warnings_json = ?,
                            word_count = ?, char_count = ?,
                            source = 'drive', status = 'ready',
                            error_code = NULL, error_message = NULL,
                            analysis_json = ?, updated_at = ?,
                            chunk_count = ?, duplicate_of = NULL
                        WHERE id = ?
                        """,
                        (
                            display_name,
                            extension,
                            media_type,
                            size_bytes,
                            source_modified_at,
                            extracted_text,
                            json.dumps(metadata, ensure_ascii=False),
                            json.dumps(tables, ensure_ascii=False),
                            json.dumps(warnings, ensure_ascii=False),
                            word_count,
                            char_count,
                            json.dumps(metadata, ensure_ascii=False),
                            now,
                            len(chunks),
                            document_id,
                        ),
                    )
                conn.execute(
                    "DELETE FROM document_chunks WHERE document_id = ?",
                    (document_id,),
                )
                for seq, chunk in enumerate(chunks):
                    conn.execute(
                        """
                        INSERT INTO document_chunks
                            (id, document_id, seq, content, locator_type,
                             locator, locator_index, section, char_start,
                             char_end, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"{document_id}-c{seq}",
                            document_id,
                            seq,
                            str(chunk.get("content") or ""),
                            str(chunk.get("locator_type") or "text"),
                            str(chunk.get("locator") or ""),
                            chunk.get("locator_index"),
                            chunk.get("section"),
                            int(chunk.get("char_start") or 0),
                            int(chunk.get("char_end") or 0),
                            now,
                        ),
                    )
        record = self.get_drive_document(file_id)
        if record is None:  # pragma: no cover - defensive
            raise RuntimeError("Drive document index was not persisted")
        return record

    def search_drive_chunks(
        self,
        match_query: str,
        *,
        document_id: str,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        """Search chunks for one cached Drive document with offset paging."""
        # FTS5 bm25() cannot run in a query that also has a window function,
        # so the total is counted separately from the ranked page.
        filter_sql = """
            FROM document_chunks_fts
            JOIN document_chunks c ON c.id = document_chunks_fts.chunk_id
            JOIN documents d ON d.id = c.document_id
            WHERE document_chunks_fts MATCH ?
              AND d.source = 'drive'
              AND d.id = ?
        """
        page_sql = f"""
            SELECT c.id AS chunk_id, c.document_id, c.seq, c.content,
                   c.locator_type, c.locator, c.locator_index, c.section,
                   c.char_start, c.char_end, d.display_name, d.extension,
                   d.media_type, d.word_count,
                   bm25(document_chunks_fts) AS rank
            {filter_sql}
            ORDER BY rank ASC, c.seq ASC
            LIMIT ? OFFSET ?
        """
        count_sql = f"SELECT COUNT(*) AS total {filter_sql}"
        try:
            with self.database.connect() as conn:
                total_row = conn.execute(
                    count_sql, (match_query, document_id)
                ).fetchone()
                rows = conn.execute(
                    page_sql,
                    (match_query, document_id, limit, offset),
                ).fetchall()
        except sqlite3.OperationalError:
            return [], 0
        total = int(total_row["total"]) if total_row is not None else 0
        return [dict(row) for row in rows], total
