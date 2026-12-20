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
        clauses: list[str] = []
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
                "SELECT COUNT(*) AS total FROM documents"
            ).fetchone()
        return int(row["total"]) if row else 0
