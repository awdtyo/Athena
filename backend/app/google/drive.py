"""Google Drive and Docs adapter (official Drive API v3 and Docs API v1).

Read/search uses metadata and read-only scopes without building a local index.
Writes are separately gated by the `drive_create`, `drive_organize` and
`docs_write` features plus exact approval. File deletion is additionally blocked
unless the operator explicitly enables `google_allow_drive_delete`. The
`drive.file` scope only grants access to files this app creates or opens, so
arbitrary Drive operations may be denied by Google.
"""

from __future__ import annotations

import json
import re
import secrets
from pathlib import Path
from typing import Any, Callable

from backend.app.config import Settings
from backend.app.file_parsers import (
    DocumentParseError,
    ParseLimits,
    format_info,
    parse_document,
)
from backend.app.files_repository import FilesRepository
from backend.app.google.client import GoogleAPIClient
from backend.app.google.errors import (
    GoogleAPIError,
    GoogleConfirmationRequiredError,
    GoogleError,
    GoogleFeatureDisabledError,
    GoogleNotFoundError,
    GoogleValidationError,
)
from backend.app.uploads import build_chunks, citation_for_chunk
from backend.app.google.validators import (
    int_range,
    optional_text,
    require_id,
    require_text,
    truncate,
    url_segment,
)

DRIVE_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
DOCS_BASE = "https://docs.googleapis.com/v1"

_FILE_FIELDS = (
    "id,name,mimeType,size,modifiedTime,createdTime,webViewLink,parents,"
    "owners(emailAddress,displayName),trashed"
)

_GOOGLE_DOCS_MIME = "application/vnd.google-apps.document"
_GOOGLE_SHEETS_MIME = "application/vnd.google-apps.spreadsheet"
_GOOGLE_SLIDES_MIME = "application/vnd.google-apps.presentation"
_FOLDER_MIME = "application/vnd.google-apps.folder"
_GOOGLE_COLAB_MIME = "application/vnd.google.colaboratory"
_NOTEBOOK_MIME_TYPES = {
    "application/x-ipynb+json",
    _GOOGLE_COLAB_MIME,
}

_ALLOWED_UPLOAD_TYPES = {
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
}
_TEXT_MIME_TYPES = {
    "text/plain",
    "text/markdown",
    "text/csv",
    "text/tab-separated-values",
    "application/json",
    "application/xml",
    "text/xml",
    "application/x-yaml",
    "application/yaml",
}

AuditCallback = Callable[..., dict[str, Any]]

_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument."
    "wordprocessingml.document"
)
_XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_PPTX_MIME = (
    "application/vnd.openxmlformats-officedocument.presentationml.presentation"
)
_NATIVE_EXPORTS: dict[str, tuple[str, str]] = {
    _GOOGLE_DOCS_MIME: (_DOCX_MIME, ".docx"),
    _GOOGLE_SHEETS_MIME: (_XLSX_MIME, ".xlsx"),
    _GOOGLE_SLIDES_MIME: (_PPTX_MIME, ".pptx"),
}
_MIME_DEFAULT_EXTENSION: dict[str, str] = {
    "application/pdf": ".pdf",
    _DOCX_MIME: ".docx",
    _XLSX_MIME: ".xlsx",
    _PPTX_MIME: ".pptx",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
    "text/tab-separated-values": ".tsv",
    "application/json": ".json",
    "application/xml": ".txt",
    "text/xml": ".txt",
    "application/x-yaml": ".txt",
    "application/yaml": ".txt",
}
_HARD_CAP_WARNINGS = frozenset(
    {
        "text_truncated",
        "pdf_page_limit_reached",
        "slide_limit_reached",
        "cell_limit_reached",
        "sheet_limit_reached",
        "table_rows_truncated",
        "table_columns_truncated",
        "table_content_truncated",
        "output_truncated",
        "chunk_limit_reached",
    }
)
_DATA_URI_RE = re.compile(
    r"data:image/[^\s\"']+;base64,[A-Za-z0-9+/=]+"
)
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_WORD_RE = re.compile(r"\S+")
_PAGE_BUDGET_CAP = 6000


def _json_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, str):
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _json_list(raw: Any) -> list[Any]:
    if not isinstance(raw, str):
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _scrub_data_uris(value: Any) -> Any:
    if isinstance(value, str):
        if "data:image/" not in value:
            return value
        return _DATA_URI_RE.sub("[embedded image data omitted]", value)
    if isinstance(value, list):
        return [_scrub_data_uris(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _scrub_data_uris(item) for key, item in value.items()
        }
    return value


def _hard_caps(warnings: list[Any]) -> list[str]:
    return [
        str(warning)
        for warning in warnings
        if isinstance(warning, str) and warning in _HARD_CAP_WARNINGS
    ]


def _json_size(value: Any) -> int:
    return len(
        json.dumps(value, ensure_ascii=False, default=str).replace("</", "<\\/")
    )


def _public_file(metadata: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": metadata.get("id"),
        "name": metadata.get("name"),
        "mime_type": metadata.get("mime_type"),
        "size": metadata.get("size"),
        "modified_time": metadata.get("modified_time"),
        "web_view_link": metadata.get("web_view_link"),
    }


def _offset_cursor(cursor: Any, prefix: str) -> int:
    if cursor is None:
        return 0
    clean = require_text(
        cursor, "cursor", max_length=120, allow_newlines=False
    )
    if not clean.startswith(prefix) or not clean[len(prefix):].isdigit():
        raise GoogleValidationError(
            "cursor is invalid for this tool. Use the next_cursor returned "
            "by the previous call."
        )
    value = int(clean[len(prefix):])
    if value < 0 or value > 10_000_000:
        raise GoogleValidationError("cursor is out of range.")
    return value


def _normalize_file(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise GoogleAPIError("Google Drive returned an invalid file record.")
    size_value = raw.get("size")
    size: int | None = None
    if isinstance(size_value, int) and not isinstance(size_value, bool):
        size = size_value
    elif isinstance(size_value, str) and size_value.isdigit():
        size = int(size_value)
    parents = [
        str(item)
        for item in raw.get("parents", [])
        if isinstance(item, str)
    ][:20] if isinstance(raw.get("parents"), list) else []
    owners: list[dict[str, Any]] = []
    if isinstance(raw.get("owners"), list):
        for owner in raw["owners"][:10]:
            if not isinstance(owner, dict):
                continue
            entry: dict[str, Any] = {}
            if isinstance(owner.get("emailAddress"), str):
                entry["email"] = owner["emailAddress"]
            if isinstance(owner.get("displayName"), str):
                entry["display_name"] = owner["displayName"]
            if entry:
                owners.append(entry)
    return {
        "id": str(raw.get("id") or ""),
        "name": str(raw.get("name") or "")[:500],
        "mime_type": str(raw.get("mimeType") or ""),
        "size": size,
        "modified_time": raw.get("modifiedTime")
        if isinstance(raw.get("modifiedTime"), str)
        else None,
        "created_time": raw.get("createdTime")
        if isinstance(raw.get("createdTime"), str)
        else None,
        "web_view_link": raw.get("webViewLink")
        if isinstance(raw.get("webViewLink"), str)
        else None,
        "parents": parents,
        "owners": owners,
        "trashed": bool(raw.get("trashed")),
    }


def _drive_query_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _normalize_file_name(value: str) -> str:
    return " ".join(str(value).split()).casefold()


def _filename_rank(name: str, query: str) -> int:
    candidate = _normalize_file_name(name)
    target = _normalize_file_name(query)
    if candidate == target:
        return 0
    if candidate.startswith(target):
        return 1
    if target in candidate:
        return 2
    return 3


def _candidate_metadata(file_record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": file_record["id"],
        "name": file_record["name"],
        "mime_type": file_record["mime_type"],
        "size": file_record["size"],
        "modified_time": file_record["modified_time"],
        "web_view_link": file_record["web_view_link"],
    }


class DriveAdapter:
    """Narrow Google Drive/Docs operations."""

    def __init__(
        self,
        client: GoogleAPIClient,
        settings: Settings,
        audit: AuditCallback,
        repository: FilesRepository | None = None,
    ) -> None:
        self.client = client
        self.settings = settings
        self._audit = audit
        self.repository = repository

    def _page_budget(self) -> int:
        return max(
            1000,
            min(int(self.settings.google_drive_tool_page_chars), _PAGE_BUDGET_CAP),
        )

    def _record(
        self,
        action: str,
        status: str,
        *,
        error_code: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._audit(
            action=action,
            service="drive",
            status=status,
            error_code=error_code,
            metadata=metadata,
        )

    def _audited(
        self,
        action: str,
        operation: Callable[[], dict[str, Any]],
        *,
        metadata: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        try:
            result = operation()
        except GoogleError as exc:
            self._record(
                action,
                "denied" if exc.status_code == 403 else "failure",
                error_code=exc.code,
            )
            raise
        self._record(
            action,
            "success",
            metadata=metadata(result) if metadata is not None else None,
        )
        return result

    def _get_file_metadata(self, file_id: str) -> dict[str, Any]:
        payload = self.client.get_json(
            f"{DRIVE_BASE}/files/{url_segment(file_id)}",
            params={"fields": _FILE_FIELDS},
        )
        file_record = _normalize_file(payload)
        if not file_record["id"]:
            file_record["id"] = file_id
        return file_record

    def search_files(
        self,
        *,
        query: str | None = None,
        mime_type: str | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        """Search Drive file metadata without downloading content."""

        def run() -> dict[str, Any]:
            limit = int_range(
                max_results if max_results is not None else self.settings.google_max_results,
                "max_results",
                minimum=1,
                maximum=100,
            )
            clauses = ["trashed = false"]
            clean_query: str | None = None
            if query is not None:
                clean_query = optional_text(
                    query, "query", max_length=500, allow_newlines=False
                )
                if clean_query:
                    escaped = _drive_query_escape(clean_query)
                    clauses.append(
                        f"(name contains '{escaped}' or "
                        f"fullText contains '{escaped}')"
                    )
            if mime_type is not None:
                clean_mime = require_id(mime_type, "mime_type", max_length=200).lower()
                if any(char not in "abcdefghijklmnopqrstuvwxyz0123456789/+.-" for char in clean_mime):
                    raise GoogleValidationError("mime_type is invalid.")
                clauses.append("mimeType = '" + clean_mime + "'")
            fetch_size = min(100, max(limit, 25))
            payload = self.client.get_json(
                f"{DRIVE_BASE}/files",
                params={
                    "q": " and ".join(clauses),
                    "pageSize": fetch_size,
                    "fields": f"files({_FILE_FIELDS}),nextPageToken",
                },
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Drive returned an invalid file search response.")
            files: list[dict[str, Any]] = []
            raw_files = payload.get("files")
            if isinstance(raw_files, list):
                for item in raw_files:
                    files.append(_normalize_file(item))
            if clean_query:
                files.sort(
                    key=lambda item: (
                        _filename_rank(item["name"], clean_query),
                        item["name"].casefold(),
                        item["id"],
                    )
                )
            else:
                files.sort(key=lambda item: (item["name"].casefold(), item["id"]))
            files = files[:limit]
            return {
                "files": files,
                "count": len(files),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "drive_search_files",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def find_folder(self, *, name: str) -> dict[str, Any]:
        """Find a Drive folder by exact name."""

        def run() -> dict[str, Any]:
            clean_name = require_text(
                name, "name", max_length=200, allow_newlines=False
            )
            clauses = [
                "trashed = false",
                "mimeType = '" + _FOLDER_MIME + "'",
                "name = '" + _drive_query_escape(clean_name) + "'",
            ]
            payload = self.client.get_json(
                f"{DRIVE_BASE}/files",
                params={
                    "q": " and ".join(clauses),
                    "pageSize": 1,
                    "fields": f"files({_FILE_FIELDS})",
                },
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Drive returned an invalid folder response.")
            raw_files = payload.get("files")
            folder = None
            if isinstance(raw_files, list) and raw_files:
                folder = _normalize_file(raw_files[0])
            return {"folder": folder}

        return self._audited("drive_find_folder", run)

    def list_folder_files(
        self, *, folder_id: str, max_results: int | None = None
    ) -> dict[str, Any]:
        """List non-trashed files directly inside one Drive folder."""

        def run() -> dict[str, Any]:
            clean_folder = require_id(folder_id, "folder_id")
            limit = int_range(
                max_results
                if max_results is not None
                else self.settings.google_max_results,
                "max_results",
                minimum=1,
                maximum=100,
            )
            query = (
                "'"
                + _drive_query_escape(clean_folder)
                + "' in parents and trashed = false"
            )
            payload = self.client.get_json(
                f"{DRIVE_BASE}/files",
                params={
                    "q": query,
                    "pageSize": limit,
                    "orderBy": "modifiedTime desc",
                    "fields": f"files({_FILE_FIELDS}),nextPageToken",
                },
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Drive returned an invalid file list.")
            files: list[dict[str, Any]] = []
            raw_files = payload.get("files")
            if isinstance(raw_files, list):
                for item in raw_files[:limit]:
                    files.append(_normalize_file(item))
            return {
                "folder_id": clean_folder,
                "files": files,
                "count": len(files),
                "next_page_token": payload.get("nextPageToken"),
            }

        return self._audited(
            "drive_list_folder_files",
            run,
            metadata=lambda result: {"result_count": result["count"]},
        )

    def get_file(self, *, file_id: str) -> dict[str, Any]:
        """Read metadata for one Drive file."""

        def run() -> dict[str, Any]:
            clean_id = require_id(file_id, "file_id")
            return {"file": self._get_file_metadata(clean_id)}

        return self._audited("drive_get_file", run)

    def _fingerprint(self, metadata: dict[str, Any]) -> str:
        size = metadata.get("size")
        return f"{metadata.get('modified_time') or ''}|{'' if size is None else size}"

    def _resolve_metadata(
        self,
        *,
        file_id: str | None,
        file_name: str | None,
        mime_type: str | None,
    ) -> tuple[dict[str, Any] | None, str | None, dict[str, Any] | None]:
        """Resolve a file reference; return (metadata, effective_mime, ambiguous)."""
        if file_id is not None and file_name is not None:
            raise GoogleValidationError(
                "Provide either file_id or file_name, not both."
            )
        if file_id is None and file_name is None:
            raise GoogleValidationError("file_id or file_name is required.")
        resolved_file_id = file_id
        if file_name is not None:
            clean_name = require_text(
                file_name,
                "file_name",
                max_length=500,
                allow_newlines=False,
            )
            search_result = self.search_files(query=clean_name, max_results=100)
            found = search_result.get("files") or []
            normalized = _normalize_file_name(clean_name)
            exact = [
                item
                for item in found
                if _normalize_file_name(item.get("name", "")) == normalized
            ]
            candidates = exact if exact else found
            if not candidates:
                raise GoogleNotFoundError(
                    f"No Google Drive file named {clean_name!r} was found."
                )
            if len(candidates) > 1:
                candidate_payload = [
                    _candidate_metadata(item) for item in candidates[:25]
                ]
                return (
                    None,
                    None,
                    {
                        "status": "ambiguous",
                        "file_name": clean_name,
                        "message": (
                            f"Multiple Google Drive files match {clean_name!r}. "
                            "Ask the user which candidate to read; do not guess."
                        ),
                        "count": len(candidate_payload),
                        "candidates": candidate_payload,
                        "files": candidate_payload,
                    },
                )
            resolved_file_id = candidates[0]["id"]
        clean_id = require_id(resolved_file_id, "file_id")
        metadata = self._get_file_metadata(clean_id)
        effective_mime = metadata["mime_type"]
        if mime_type:
            normalized_mime = require_id(
                mime_type, "mime_type", max_length=200
            ).lower()
            if normalized_mime != effective_mime and effective_mime:
                raise GoogleValidationError(
                    "mime_type does not match the Drive file metadata."
                )
            effective_mime = normalized_mime
        if effective_mime == _FOLDER_MIME:
            raise GoogleValidationError("Folders cannot be read as documents.")
        return metadata, effective_mime, None

    def _extension_for(
        self, metadata: dict[str, Any], effective_mime: str | None
    ) -> tuple[str, str | None]:
        """Return (parser extension, export MIME or None for media download)."""
        raw_ext = Path(metadata.get("name") or "").suffix.lower()
        if effective_mime in _NATIVE_EXPORTS:
            export_mime, extension = _NATIVE_EXPORTS[effective_mime]
            return extension, export_mime
        if raw_ext == ".ipynb" or effective_mime in _NOTEBOOK_MIME_TYPES:
            return ".ipynb", None
        if effective_mime in {
            "application/pdf",
            _DOCX_MIME,
            _XLSX_MIME,
            _PPTX_MIME,
        }:
            return _MIME_DEFAULT_EXTENSION[effective_mime], None
        if format_info(raw_ext) is not None:
            return raw_ext, None
        if effective_mime in _TEXT_MIME_TYPES:
            extension = raw_ext if format_info(raw_ext) is not None else ".txt"
            return extension, None
        raise GoogleValidationError(
            "This Google Drive file type cannot be extracted as text."
        )

    def _index_from_record(
        self,
        record: dict[str, Any],
        metadata: dict[str, Any],
        *,
        cache_hit: bool,
    ) -> dict[str, Any]:
        parsed_metadata = _json_dict(record.get("metadata_json"))
        warnings = [
            str(item)
            for item in _json_list(record.get("warnings_json"))
            if isinstance(item, (str, int, float))
        ]
        tables = [
            item
            for item in _json_list(record.get("tables_json"))
            if isinstance(item, dict)
        ]
        chunks: list[dict[str, Any]] = []
        if self.repository is not None:
            chunks = self.repository.list_document_chunks(str(record["id"]))
        text = str(record.get("extracted_text") or "")
        extension = str(record.get("extension") or "")
        return {
            "id": str(record["id"]),
            "file_id": str(metadata.get("id") or ""),
            "display_name": str(
                record.get("display_name") or metadata.get("name") or "document"
            ),
            "extension": extension,
            "media_type": str(
                record.get("media_type") or metadata.get("mime_type") or ""
            ),
            "size_bytes": int(record.get("size_bytes") or 0),
            "modified_time": metadata.get("modified_time"),
            "format": str(
                parsed_metadata.get("format") or extension.lstrip(".") or "text"
            ),
            "text": text,
            "metadata": parsed_metadata,
            "tables": tables,
            "warnings": warnings,
            "chunks": chunks,
            "chunk_count": int(record.get("chunk_count") or len(chunks)),
            "char_count": len(text),
            "cache_hit": cache_hit,
        }

    def _download_and_index(
        self, metadata: dict[str, Any], effective_mime: str | None
    ) -> dict[str, Any]:
        clean_id = str(metadata["id"])
        extension, export_mime = self._extension_for(metadata, effective_mime)
        max_bytes = int(self.settings.google_drive_max_download_bytes)
        if export_mime is not None:
            url = f"{DRIVE_BASE}/files/{url_segment(clean_id)}/export"
            params: dict[str, Any] = {"mimeType": export_mime}
        else:
            url = f"{DRIVE_BASE}/files/{url_segment(clean_id)}"
            params = {"alt": "media"}
        temp_path = self.client.download_to_temp(
            url,
            params=params,
            max_bytes=max_bytes,
            suffix=extension or ".bin",
        )
        try:
            raw_bytes = temp_path.read_bytes()
        except OSError as exc:
            raise GoogleAPIError(
                "The Google Drive file could not be downloaded."
            ) from exc
        finally:
            try:
                temp_path.unlink()
            except OSError:
                pass
        limits = ParseLimits(
            max_text_chars=int(self.settings.google_drive_extract_max_chars),
            max_table_rows=int(self.settings.file_max_table_rows),
            max_zip_member_bytes=int(self.settings.file_max_zip_member_bytes),
            max_zip_total_bytes=int(self.settings.file_max_zip_total_bytes),
        )
        try:
            parsed = parse_document(
                raw_bytes,
                extension,
                filename=str(metadata.get("name") or "document"),
                limits=limits,
            )
        except DocumentParseError as exc:
            raise GoogleValidationError(
                "The Google Drive file could not be parsed as text."
            ) from exc
        text = _scrub_data_uris(str(parsed.text or ""))
        blocks: list[dict[str, Any]] = []
        for block in parsed.blocks or []:
            if not isinstance(block, dict):
                continue
            cleaned_block = dict(block)
            cleaned_block["text"] = _scrub_data_uris(
                str(block.get("text") or "")
            )
            blocks.append(cleaned_block)
        tables = [
            _scrub_data_uris(table)
            for table in (parsed.tables or [])
            if isinstance(table, dict)
        ]
        parsed_metadata = _scrub_data_uris(
            parsed.metadata if isinstance(parsed.metadata, dict) else {}
        )
        warnings = [str(item) for item in (parsed.warnings or [])]
        parsed.text = text
        parsed.blocks = blocks
        parsed.tables = tables
        parsed.metadata = parsed_metadata
        parsed.warnings = warnings
        chunks = build_chunks(
            parsed=parsed,
            text=text,
            chunk_chars=int(self.settings.google_drive_chunk_chars),
            overlap_chars=int(self.settings.google_drive_chunk_overlap_chars),
            max_chunks=int(self.settings.google_drive_max_chunks),
        )
        max_chunks = int(self.settings.google_drive_max_chunks)
        if chunks and len(chunks) >= max_chunks:
            furthest = max(
                int(chunk.get("char_end") or 0) for chunk in chunks
            )
            if furthest < len(text.strip()) and "chunk_limit_reached" not in warnings:
                warnings.append("chunk_limit_reached")
        parsed_format = str(
            parsed_metadata.get("format")
            or extension.lstrip(".")
            or "text"
        )
        fingerprint = self._fingerprint(metadata)
        stored_metadata = dict(parsed_metadata)
        stored_metadata.update(
            {
                "format": parsed_format,
                "drive_fingerprint": fingerprint,
                "download_size_bytes": len(raw_bytes),
                "resource_mime_type": effective_mime or "",
                "extension": extension,
                "source_extension": Path(
                    str(metadata.get("name") or "")
                ).suffix.lower(),
                "exported_mime_type": export_mime or "",
            }
        )
        if self.repository is not None:
            self.repository.replace_drive_document(
                file_id=clean_id,
                display_name=str(metadata.get("name") or "document"),
                extension=extension,
                media_type=str(
                    effective_mime or metadata.get("mime_type") or ""
                ),
                size_bytes=len(raw_bytes),
                source_modified_at=metadata.get("modified_time"),
                extracted_text=text,
                metadata=stored_metadata,
                tables=tables,
                warnings=warnings,
                word_count=len(_WORD_RE.findall(text)),
                char_count=len(text),
                chunks=chunks,
            )
        return {
            "id": f"drive:{clean_id}",
            "file_id": clean_id,
            "display_name": str(metadata.get("name") or "document"),
            "extension": extension,
            "media_type": str(
                effective_mime or metadata.get("mime_type") or ""
            ),
            "size_bytes": len(raw_bytes),
            "modified_time": metadata.get("modified_time"),
            "format": parsed_format,
            "text": text,
            "metadata": stored_metadata,
            "tables": tables,
            "warnings": warnings,
            "chunks": chunks,
            "chunk_count": len(chunks),
            "char_count": len(text),
            "cache_hit": False,
        }

    def _ensure_index(
        self, metadata: dict[str, Any], effective_mime: str | None
    ) -> dict[str, Any]:
        clean_id = str(metadata["id"])
        fingerprint = self._fingerprint(metadata)
        if self.repository is not None:
            record = self.repository.get_drive_document(clean_id)
            if record is not None and record.get("status") == "ready":
                stored = _json_dict(record.get("metadata_json"))
                if stored.get("drive_fingerprint") == fingerprint:
                    return self._index_from_record(
                        record, metadata, cache_hit=True
                    )
        return self._download_and_index(metadata, effective_mime)

    def _structure_summary(self, index: dict[str, Any]) -> dict[str, Any]:
        metadata = index.get("metadata") or {}
        summary: dict[str, Any] = {}
        for key in (
            "title",
            "page_count",
            "pages_read",
            "slide_count",
            "slides_read",
            "sheet_count",
            "cell_count",
            "paragraph_count",
            "table_count",
            "encoding",
            "author",
            "creator",
        ):
            value = metadata.get(key)
            if isinstance(value, str):
                if value.strip():
                    summary[key] = value.strip()[:160]
            elif isinstance(value, (int, float, bool)):
                summary[key] = value
        sheet_names = metadata.get("sheet_names")
        if isinstance(sheet_names, list):
            summary["sheet_names"] = [
                str(item)[:80] for item in sheet_names[:15]
            ]
        headings = metadata.get("headings")
        if isinstance(headings, list):
            summary["headings"] = [
                str(item)[:120] for item in headings[:12]
            ]
        tables = index.get("tables") or []
        table_summary = []
        for table in tables[:12]:
            if not isinstance(table, dict):
                continue
            table_summary.append(
                {
                    "name": str(table.get("name") or "table")[:100],
                    "row_count": int(table.get("row_count") or 0),
                    "column_count": int(table.get("column_count") or 0),
                    "truncated": bool(table.get("truncated")),
                }
            )
        if table_summary:
            summary["tables"] = table_summary
        return summary

    def _fit_items_page(
        self,
        *,
        base: dict[str, Any],
        items: list[dict[str, Any]],
        offset: int,
        cursor_prefix: str,
        list_key: str,
        total_key: str,
        budget: int,
    ) -> dict[str, Any]:
        def build(count: int, source: list[dict[str, Any]]) -> dict[str, Any]:
            end = offset + count
            payload = dict(base)
            payload[list_key] = source[offset:end]
            payload["offset"] = offset
            payload["count"] = count
            payload[total_key] = len(source)
            payload["next_cursor"] = (
                f"{cursor_prefix}{end}" if end < len(source) else None
            )
            return payload

        if offset >= len(items):
            return build(0, items)
        low, high = 0, len(items) - offset
        best = build(0, items)
        best_count = 0
        while low <= high:
            middle = (low + high) // 2
            candidate = build(middle, items)
            if _json_size(candidate) <= budget:
                best = candidate
                best_count = middle
                low = middle + 1
            else:
                high = middle - 1
        if best_count == 0:
            # Always make forward progress even with a very small budget.
            return build(1, items)
        return best

    def read_document_text(
        self,
        *,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
    ) -> dict[str, Any]:
        """Return a bounded quick preview of a supported Drive file."""

        def run() -> dict[str, Any]:
            metadata, effective_mime, ambiguous = self._resolve_metadata(
                file_id=file_id,
                file_name=file_name,
                mime_type=mime_type,
            )
            if ambiguous is not None:
                return ambiguous
            assert metadata is not None
            index = self._ensure_index(metadata, effective_mime)
            limit = min(
                int(self.settings.google_max_content_chars),
                int(self.settings.google_drive_preview_chars),
            )
            clean_text, truncated = truncate(index["text"], limit)
            payload: dict[str, Any] = {
                "file": {
                    "id": metadata["id"],
                    "name": metadata["name"],
                    "mime_type": metadata["mime_type"],
                    "modified_time": metadata["modified_time"],
                    "web_view_link": metadata["web_view_link"],
                },
                "format": index["format"],
                "size_bytes": index["size_bytes"],
                "text": clean_text,
                "truncated": truncated,
                "total_chars": index["char_count"],
                "preview_chars": limit,
                "warnings": index["warnings"][:40],
                "hard_caps": _hard_caps(index["warnings"]),
                "cache_hit": index["cache_hit"],
            }
            if truncated:
                payload["guidance"] = (
                    "This is only a bounded preview; the file is indexed and "
                    "can be read completely. Call google_drive_outline for "
                    "structure and locators, google_drive_search to find "
                    "passages, and google_drive_read_range with a cursor or "
                    "locator until next_cursor is null. Do not claim the file "
                    "is inaccessible because the preview was truncated."
                )
            return payload

        return self._audited(
            "drive_read_file",
            run,
            metadata=lambda result: {
                "result_count": int(result.get("count", 1))
                if isinstance(result, dict)
                else 1
            },
        )

    def outline(
        self,
        *,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """Return structure, hard-cap flags and paginated citation locators."""

        def run() -> dict[str, Any]:
            metadata, effective_mime, ambiguous = self._resolve_metadata(
                file_id=file_id,
                file_name=file_name,
                mime_type=mime_type,
            )
            if ambiguous is not None:
                return ambiguous
            assert metadata is not None
            index = self._ensure_index(metadata, effective_mime)
            offset = _offset_cursor(cursor, "outline:")
            grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
            for chunk in index["chunks"]:
                key = (
                    chunk.get("locator_type"),
                    chunk.get("locator"),
                    chunk.get("locator_index"),
                    chunk.get("section"),
                )
                start = int(chunk.get("char_start") or 0)
                end = int(chunk.get("char_end") or 0)
                entry = grouped.get(key)
                if entry is None:
                    grouped[key] = {
                        "locator_type": str(
                            chunk.get("locator_type") or "text"
                        ),
                        "locator": str(chunk.get("locator") or "Document")[:200],
                        "locator_index": chunk.get("locator_index"),
                        "section": (
                            str(chunk.get("section"))[:200]
                            if chunk.get("section") is not None
                            else None
                        ),
                        "citation": citation_for_chunk(
                            index["display_name"],
                            str(chunk.get("locator_type") or "text"),
                            str(chunk.get("locator") or "Document"),
                            chunk.get("locator_index"),
                        )[:260],
                        "char_start": start,
                        "char_end": end,
                        "chunk_count": 1,
                    }
                else:
                    entry["char_start"] = min(entry["char_start"], start)
                    entry["char_end"] = max(entry["char_end"], end)
                    entry["chunk_count"] += 1
            locators = list(grouped.values())
            budget = self._page_budget()
            base: dict[str, Any] = {
                "file": _public_file(metadata),
                "format": index["format"],
                "char_count": index["char_count"],
                "chunk_count": index["chunk_count"],
                "cache_hit": index["cache_hit"],
                "warnings": index["warnings"][:30],
                "hard_caps": _hard_caps(index["warnings"]),
                "structure": self._structure_summary(index),
                "guidance": (
                    "Use google_drive_search to find passages, or "
                    "google_drive_read_range with a locator or cursor; follow "
                    "next_cursor until it is null."
                ),
            }
            # Keep room for at least one locator entry on tiny page budgets.
            structure = base["structure"]
            while (
                _json_size(base) > budget - 450
                and isinstance(structure, dict)
                and structure
            ):
                if "tables" in structure:
                    structure.pop("tables", None)
                elif "headings" in structure:
                    structure.pop("headings", None)
                elif "sheet_names" in structure:
                    structure.pop("sheet_names", None)
                else:
                    structure.pop(next(reversed(structure)), None)
            return self._fit_items_page(
                base=base,
                items=locators,
                offset=offset,
                cursor_prefix="outline:",
                list_key="locators",
                total_key="total_locators",
                budget=budget,
            )

        return self._audited(
            "drive_outline",
            run,
            metadata=lambda result: {
                "result_count": len(result.get("locators") or [])
                if isinstance(result, dict)
                else 0
            },
        )

    def search_document(
        self,
        *,
        query: str,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
        cursor: str | None = None,
        max_results: int | None = None,
    ) -> dict[str, Any]:
        """Full-text search inside one cached Drive document's chunks."""

        def run() -> dict[str, Any]:
            clean_query = require_text(
                query, "query", max_length=500, allow_newlines=False
            )
            limit = int_range(
                max_results if max_results is not None else 20,
                "max_results",
                minimum=1,
                maximum=50,
            )
            offset = _offset_cursor(cursor, "search:")
            metadata, effective_mime, ambiguous = self._resolve_metadata(
                file_id=file_id,
                file_name=file_name,
                mime_type=mime_type,
            )
            if ambiguous is not None:
                return ambiguous
            assert metadata is not None
            index = self._ensure_index(metadata, effective_mime)
            tokens: list[str] = []
            for token in _TOKEN_RE.findall(clean_query.casefold()):
                if token and token not in tokens:
                    tokens.append(token)
            tokens = tokens[:20]
            budget = self._page_budget()
            base: dict[str, Any] = {
                "file": _public_file(metadata),
                "format": index["format"],
                "query": clean_query,
                "total_chars": index["char_count"],
                "search": "fts5",
                "warnings": index["warnings"][:20],
                "hard_caps": _hard_caps(index["warnings"]),
            }
            if not tokens:
                return {
                    **base,
                    "results": [],
                    "offset": offset,
                    "count": 0,
                    "total_matches": 0,
                    "next_cursor": None,
                }
            match_query = " OR ".join(
                '"' + token.replace('"', '""') + '"' for token in tokens
            )
            rows: list[dict[str, Any]] = []
            total_matches = 0
            if self.repository is not None:
                rows, total_matches = self.repository.search_drive_chunks(
                    match_query,
                    document_id=index["id"],
                    limit=limit,
                    offset=offset,
                )
            else:
                lowered_tokens = tokens
                matched_rows = []
                for chunk in index["chunks"]:
                    content = str(chunk.get("content") or "")
                    lowered = content.casefold()
                    hits = sum(1 for token in lowered_tokens if token in lowered)
                    if not hits:
                        continue
                    matched_rows.append(
                        {
                            **chunk,
                            "display_name": index["display_name"],
                            "rank": -float(hits),
                        }
                    )
                matched_rows.sort(
                    key=lambda item: (
                        float(item.get("rank") or 0.0),
                        int(item.get("seq") or 0),
                    )
                )
                total_matches = len(matched_rows)
                rows = matched_rows[offset : offset + limit]
            results: list[dict[str, Any]] = []
            for row in rows:
                content = str(row.get("content") or "")
                lowered = content.casefold()
                first_pos = -1
                for token in tokens:
                    position = lowered.find(token)
                    if position >= 0 and (first_pos < 0 or position < first_pos):
                        first_pos = position
                start = max(0, first_pos - 100) if first_pos >= 0 else 0
                end = min(len(content), start + 300)
                snippet = " ".join(content[start:end].split())
                if start > 0:
                    snippet = "... " + snippet
                if end < len(content):
                    snippet = snippet + " ..."
                score = round(max(0.0, -float(row.get("rank") or 0.0)), 4)
                char_start = int(row.get("char_start") or 0)
                results.append(
                    {
                        "citation": citation_for_chunk(
                            str(row.get("display_name") or index["display_name"]),
                            str(row.get("locator_type") or "text"),
                            str(row.get("locator") or ""),
                            row.get("locator_index"),
                        )[:260],
                        "locator_type": str(row.get("locator_type") or "text"),
                        "locator": str(row.get("locator") or "")[:200],
                        "locator_index": row.get("locator_index"),
                        "section": (
                            str(row.get("section"))[:200]
                            if row.get("section") is not None
                            else None
                        ),
                        "chunk_index": int(row.get("seq") or 0),
                        "char_start": char_start,
                        "char_end": int(row.get("char_end") or 0),
                        "snippet": snippet[:420],
                        "score": score,
                        "matched_terms": [
                            token for token in tokens if token in lowered
                        ],
                    }
                )
            def build_page(count: int) -> dict[str, Any]:
                next_offset = offset + count
                payload = dict(base)
                payload["results"] = results[:count]
                payload["offset"] = offset
                payload["count"] = count
                payload["total_matches"] = total_matches
                payload["next_cursor"] = (
                    f"search:{next_offset}"
                    if next_offset < total_matches
                    else None
                )
                return payload

            low, high = 0, len(results)
            best_count = 0
            best = build_page(0)
            if _json_size(best) > budget:
                return best
            while low <= high:
                middle = (low + high) // 2
                candidate = build_page(middle)
                if _json_size(candidate) <= budget:
                    best = candidate
                    best_count = middle
                    low = middle + 1
                else:
                    high = middle - 1
            if best_count == 0 and results:
                # Always make forward progress even with a very small budget.
                return build_page(1)
            return best

        return self._audited(
            "drive_search",
            run,
            metadata=lambda result: {
                "result_count": len(result.get("results") or [])
                if isinstance(result, dict)
                else 0
            },
        )

    @staticmethod
    def _chunk_number(chunk: dict[str, Any]) -> int | None:
        value = chunk.get("locator_index")
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        raw = str(chunk.get("locator") or "").strip()
        if raw.isdigit():
            return int(raw)
        return None

    def _match_locator_chunks(
        self,
        chunks: list[dict[str, Any]],
        *,
        locator_type: str | None,
        locator_start: str | None,
        locator_end: str | None,
    ) -> list[dict[str, Any]]:
        selected = [
            chunk
            for chunk in chunks
            if not locator_type
            or str(chunk.get("locator_type") or "").casefold()
            == locator_type.casefold()
        ]
        if not locator_start and not locator_end:
            return selected
        start_digits = bool(locator_start and locator_start.isdigit())
        end_digits = bool(locator_end and locator_end.isdigit())
        if locator_start and locator_end and start_digits and end_digits:
            low, high = sorted((int(locator_start), int(locator_end)))
            return [
                chunk
                for chunk in selected
                if (number := self._chunk_number(chunk)) is not None
                and low <= number <= high
            ]
        if locator_start and not locator_end and start_digits:
            target = int(locator_start)
            return [
                chunk
                for chunk in selected
                if self._chunk_number(chunk) == target
            ]
        if locator_end and not locator_start and end_digits:
            target = int(locator_end)
            return [
                chunk
                for chunk in selected
                if self._chunk_number(chunk) == target
            ]

        def matches_name(chunk: dict[str, Any], needle: str) -> bool:
            folded = needle.casefold()
            locator = str(chunk.get("locator") or "").casefold()
            section = str(chunk.get("section") or "").casefold()
            return folded in locator or folded in section

        if locator_start and locator_end:
            if locator_start.casefold() == locator_end.casefold():
                return [
                    chunk
                    for chunk in selected
                    if matches_name(chunk, locator_start)
                ]
            start_index = next(
                (
                    index
                    for index, chunk in enumerate(selected)
                    if matches_name(chunk, locator_start)
                ),
                None,
            )
            end_index = None
            for index in range(len(selected) - 1, -1, -1):
                if matches_name(selected[index], locator_end):
                    end_index = index
                    break
            if start_index is None or end_index is None:
                return []
            if start_index > end_index:
                start_index, end_index = end_index, start_index
            return selected[start_index : end_index + 1]
        needle = locator_start or locator_end or ""
        return [
            chunk for chunk in selected if matches_name(chunk, needle)
        ]

    def read_range(
        self,
        *,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
        cursor: str | None = None,
        locator_type: str | None = None,
        locator_start: str | None = None,
        locator_end: str | None = None,
        char_offset: int | None = None,
        max_chars: int | None = None,
    ) -> dict[str, Any]:
        """Read a bounded text slice by cursor, locator range or char offset."""

        def run() -> dict[str, Any]:
            clean_locator_type = optional_text(
                locator_type,
                "locator_type",
                max_length=40,
                allow_newlines=False,
            )
            clean_start = optional_text(
                locator_start,
                "locator_start",
                max_length=300,
                allow_newlines=False,
            )
            clean_end = optional_text(
                locator_end,
                "locator_end",
                max_length=300,
                allow_newlines=False,
            )
            clean_start = clean_start or None
            clean_end = clean_end or None
            if char_offset is not None:
                if isinstance(char_offset, bool) or not isinstance(
                    char_offset, int
                ):
                    raise GoogleValidationError(
                        "char_offset must be an integer."
                    )
                if char_offset < 0 or char_offset > 10_000_000:
                    raise GoogleValidationError("char_offset is out of range.")
            if max_chars is not None:
                take_limit = int_range(
                    max_chars,
                    "max_chars",
                    minimum=1,
                    maximum=6000,
                )
            else:
                take_limit = max(
                    200, min(3000, self._page_budget() - 1200)
                )
            metadata, effective_mime, ambiguous = self._resolve_metadata(
                file_id=file_id,
                file_name=file_name,
                mime_type=mime_type,
            )
            if ambiguous is not None:
                return ambiguous
            assert metadata is not None
            index = self._ensure_index(metadata, effective_mime)
            text = index["text"]
            chunks = index["chunks"]
            budget = self._page_budget()
            filters_present = bool(
                clean_locator_type or clean_start or clean_end
            )
            matched_chunks: list[dict[str, Any]] | None = None
            mode = "char"
            cursor_value = None
            if cursor is not None:
                cursor_value = require_text(
                    cursor, "cursor", max_length=200, allow_newlines=False
                )
            if cursor_value is not None and cursor_value.startswith("span:"):
                parts = cursor_value.split(":")
                if (
                    len(parts) != 4
                    or not all(part.isdigit() for part in parts[1:])
                ):
                    raise GoogleValidationError(
                        "cursor is invalid for this tool."
                    )
                span_start = int(parts[1])
                span_end = int(parts[2])
                relative_pos = int(parts[3])
                if (
                    span_start < 0
                    or span_end < span_start
                    or span_end > len(text)
                    or relative_pos < 0
                ):
                    raise GoogleValidationError("cursor is out of range.")
                mode = "span"
                base_abs = span_start
                region_length = span_end - span_start
                pos = relative_pos
            elif cursor_value is not None and cursor_value.startswith("char:"):
                part = cursor_value[len("char:") :]
                if not part.isdigit():
                    raise GoogleValidationError(
                        "cursor is invalid for this tool."
                    )
                offset_value = int(part)
                if offset_value < 0 or offset_value > len(text):
                    raise GoogleValidationError("cursor is out of range.")
                mode = "char"
                base_abs = offset_value
                region_length = len(text) - offset_value
                pos = 0
            elif cursor_value is not None:
                raise GoogleValidationError(
                    "cursor is invalid for this tool. Use the next_cursor "
                    "returned by the previous call."
                )
            else:
                start_offset = int(char_offset or 0)
                if filters_present:
                    matched_chunks = self._match_locator_chunks(
                        chunks,
                        locator_type=clean_locator_type,
                        locator_start=clean_start,
                        locator_end=clean_end,
                    )
                    if not matched_chunks:
                        return {
                            "file": _public_file(metadata),
                            "format": index["format"],
                            "text": "",
                            "char_start": 0,
                            "char_end": 0,
                            "total_chars": index["char_count"],
                            "returned_chars": 0,
                            "truncated": False,
                            "locators": [],
                            "next_cursor": None,
                            "warnings": index["warnings"][:20],
                            "hard_caps": _hard_caps(index["warnings"]),
                            "message": (
                                "No locators matched the requested "
                                "locator_type or locator range. Call "
                                "google_drive_outline for valid locators."
                            ),
                        }
                    span_start = max(
                        0,
                        min(
                            int(chunk.get("char_start") or 0)
                            for chunk in matched_chunks
                        ),
                    )
                    span_end = max(
                        int(chunk.get("char_end") or 0)
                        for chunk in matched_chunks
                    )
                    span_start = min(span_start, len(text))
                    span_end = min(max(span_end, span_start), len(text))
                    if span_end <= span_start:
                        span_start, span_end = 0, len(text)
                    mode = "span"
                    base_abs = span_start
                    region_length = span_end - span_start
                    pos = min(start_offset, region_length)
                else:
                    offset_value = min(start_offset, len(text))
                    mode = "char"
                    base_abs = offset_value
                    region_length = len(text) - offset_value
                    pos = 0
            if mode == "span":
                span_start = base_abs
                span_end = base_abs + region_length
            else:
                span_start = 0
                span_end = len(text)

            def build_payload(
                count: int, locator_entries: list[dict[str, Any]]
            ) -> dict[str, Any]:
                slice_start = base_abs + pos
                slice_text = text[slice_start : slice_start + count]
                next_pos = pos + count
                if next_pos < region_length:
                    if mode == "span":
                        next_cursor = (
                            f"span:{span_start}:{span_end}:{next_pos}"
                        )
                    else:
                        next_cursor = f"char:{slice_start + count}"
                else:
                    next_cursor = None
                payload: dict[str, Any] = {
                    "file": _public_file(metadata),
                    "format": index["format"],
                    "text": slice_text,
                    "char_start": slice_start,
                    "char_end": slice_start + count,
                    "total_chars": index["char_count"],
                    "returned_chars": count,
                    "truncated": next_cursor is not None,
                    "locators": locator_entries,
                    "next_cursor": next_cursor,
                    "warnings": index["warnings"][:20],
                    "hard_caps": _hard_caps(index["warnings"]),
                    "cache_hit": index["cache_hit"],
                }
                if next_cursor is not None:
                    payload["guidance"] = (
                        "More text remains. Call google_drive_read_range "
                        "again with this next_cursor until it is null."
                    )
                return payload

            def intersecting_locators(
                slice_start: int, slice_end: int
            ) -> list[dict[str, Any]]:
                source = (
                    matched_chunks if matched_chunks is not None else chunks
                )
                entries: list[dict[str, Any]] = []
                seen: set[tuple[Any, ...]] = set()
                for chunk in source:
                    start = int(chunk.get("char_start") or 0)
                    end = int(chunk.get("char_end") or 0)
                    if end <= slice_start or start >= slice_end:
                        continue
                    key = (
                        chunk.get("locator_type"),
                        chunk.get("locator"),
                        chunk.get("locator_index"),
                        chunk.get("section"),
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                    entries.append(
                        {
                            "citation": citation_for_chunk(
                                index["display_name"],
                                str(chunk.get("locator_type") or "text"),
                                str(chunk.get("locator") or ""),
                                chunk.get("locator_index"),
                            )[:260],
                            "locator_type": str(
                                chunk.get("locator_type") or "text"
                            ),
                            "locator": str(
                                chunk.get("locator") or ""
                            )[:200],
                            "locator_index": chunk.get("locator_index"),
                            "section": (
                                str(chunk.get("section"))[:200]
                                if chunk.get("section") is not None
                                else None
                            ),
                            "char_start": start,
                            "char_end": end,
                        }
                    )
                    if len(entries) >= 8:
                        break
                return entries

            available = max(0, region_length - pos)
            max_n = min(take_limit, available)
            locators = (
                intersecting_locators(
                    base_abs + pos, base_abs + pos + max_n
                )
                if max_n > 0
                else []
            )

            def fit(locator_entries: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
                low, high = 0, max_n
                best = build_payload(0, locator_entries)
                best_count = 0
                if _json_size(best) > budget:
                    return 0, best
                while low <= high:
                    middle = (low + high) // 2
                    candidate = build_payload(middle, locator_entries)
                    if _json_size(candidate) <= budget:
                        best = candidate
                        best_count = middle
                        low = middle + 1
                    else:
                        high = middle - 1
                return best_count, best

            count, payload = fit(locators)
            if count == 0 and max_n > 0:
                count, payload = fit([])
                if count == 0:
                    payload = build_payload(min(1, max_n), [])
            return payload

        return self._audited(
            "drive_read_range",
            run,
            metadata=lambda result: {
                "result_count": 1
                if isinstance(result, dict) and result.get("text")
                else 0
            },
        )

    def _multipart_upload(
        self, metadata: dict[str, Any], content: bytes, content_type: str
    ) -> Any:
        boundary = "athena-" + secrets.token_hex(16)
        head = (
            f"--{boundary}\r\n"
            "Content-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(metadata, ensure_ascii=False)}\r\n"
            f"--{boundary}\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
        body = head + content + tail
        return self.client.post_raw_json(
            f"{DRIVE_UPLOAD_BASE}/files",
            content=body,
            headers={
                "Content-Type": f"multipart/related; boundary={boundary}"
            },
            params={
                "uploadType": "multipart",
                "fields": _FILE_FIELDS,
            },
        )

    def create_text_file(
        self,
        *,
        name: str,
        content: str,
        mime_type: str = "text/plain",
        parent_id: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Create a plain-text or JSON Drive file after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_name = require_text(
                name, "name", max_length=255, allow_newlines=False
            )
            clean_content = require_text(
                content, "content", max_length=200000, min_length=0, allow_newlines=True
            )
            clean_mime = require_id(
                mime_type or "text/plain", "mime_type", max_length=100
            ).lower()
            if clean_mime not in _ALLOWED_UPLOAD_TYPES:
                raise GoogleValidationError(
                    "mime_type must be text/plain, text/markdown, text/csv or application/json."
                )
            metadata: dict[str, Any] = {
                "name": clean_name,
                "mimeType": clean_mime,
            }
            if parent_id is not None:
                metadata["parents"] = [
                    require_id(parent_id, "parent_id")
                ]
            payload = self._multipart_upload(
                metadata,
                clean_content.encode("utf-8"),
                clean_mime,
            )
            file_record = _normalize_file(payload)
            if not file_record["id"]:
                raise GoogleAPIError(
                    "Google Drive did not confirm the created file."
                )
            return {
                "file": file_record,
                "characters": len(clean_content),
                "status": "created",
            }

        return self._audited(
            "drive_create_text_file",
            run,
            metadata=lambda result: {"resource_id": result["file"]["id"]},
        )

    def create_google_doc(
        self,
        *,
        name: str,
        content: str,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Create a Google Doc and insert text after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_name = require_text(
                name, "name", max_length=256, allow_newlines=False
            )
            clean_content = require_text(
                content, "content", max_length=200000, min_length=0, allow_newlines=True
            )
            created = self.client.post_json(
                f"{DOCS_BASE}/documents",
                json_body={"title": clean_name},
            )
            if not isinstance(created, dict) or not isinstance(
                created.get("documentId"), str
            ):
                raise GoogleAPIError(
                    "Google Docs did not confirm the created document."
                )
            document_id = created["documentId"]
            revision_id = None
            if clean_content:
                updated = self.client.post_json(
                    f"{DOCS_BASE}/documents/{url_segment(document_id)}:batchUpdate",
                    json_body={
                        "requests": [
                            {
                                "insertText": {
                                    "location": {"index": 1},
                                    "text": clean_content,
                                }
                            }
                        ]
                    },
                )
                if not isinstance(updated, dict) or updated.get("documentId") != document_id:
                    raise GoogleAPIError(
                        "Google Docs did not confirm the document update."
                    )
                control = (
                    updated.get("writeControl")
                    if isinstance(updated.get("writeControl"), dict)
                    else {}
                )
                raw_revision = control.get("requiredRevisionId")
                if isinstance(raw_revision, str):
                    revision_id = raw_revision
            return {
                "document_id": document_id,
                "title": clean_name,
                "characters": len(clean_content),
                "revision_id": revision_id,
                "status": "created",
            }

        return self._audited(
            "docs_create_document",
            run,
            metadata=lambda result: {"resource_id": result["document_id"]},
        )

    def _document_end_index(self, document_id: str) -> int:
        document = self.client.get_json(
            f"{DOCS_BASE}/documents/{url_segment(document_id)}"
        )
        if not isinstance(document, dict):
            raise GoogleAPIError("Google Docs returned an invalid document.")
        body = document.get("body") if isinstance(document.get("body"), dict) else {}
        content = body.get("content")
        end_index = 1
        if isinstance(content, list):
            for element in content:
                if isinstance(element, dict):
                    raw_end = element.get("endIndex")
                    if isinstance(raw_end, int) and raw_end > end_index:
                        end_index = raw_end
        return max(1, end_index)

    def update_google_document(
        self,
        *,
        document_id: str,
        content: str,
        mode: str = "append",
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Append to or replace the text of a Google Doc after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_id = require_id(document_id, "document_id")
            clean_content = require_text(
                content, "content", max_length=200000, min_length=0, allow_newlines=True
            )
            if mode not in {"append", "replace"}:
                raise GoogleValidationError("mode must be 'append' or 'replace'.")
            if mode == "append" and not clean_content:
                raise GoogleValidationError(
                    "content must not be empty when appending."
                )
            end_index = self._document_end_index(clean_id)
            requests: list[dict[str, Any]] = []
            if mode == "replace":
                delete_start = 1
                delete_end = max(1, end_index - 1)
                if delete_end > delete_start:
                    requests.append(
                        {
                            "deleteContentRange": {
                                "range": {
                                    "startIndex": delete_start,
                                    "endIndex": delete_end,
                                }
                            }
                        }
                    )
                if clean_content:
                    requests.append(
                        {
                            "insertText": {
                                "location": {"index": delete_start},
                                "text": clean_content,
                            }
                        }
                    )
            else:
                insert_index = max(1, end_index - 1)
                requests.append(
                    {
                        "insertText": {
                            "location": {"index": insert_index},
                            "text": clean_content,
                        }
                    }
                )
            updated = self.client.post_json(
                f"{DOCS_BASE}/documents/{url_segment(clean_id)}:batchUpdate",
                json_body={"requests": requests},
            )
            if not isinstance(updated, dict) or updated.get("documentId") != clean_id:
                raise GoogleAPIError(
                    "Google Docs did not confirm the document update."
                )
            control = (
                updated.get("writeControl")
                if isinstance(updated.get("writeControl"), dict)
                else {}
            )
            raw_revision = control.get("requiredRevisionId")
            return {
                "document_id": clean_id,
                "mode": mode,
                "characters": len(clean_content),
                "revision_id": (
                    raw_revision if isinstance(raw_revision, str) else None
                ),
                "status": "updated",
            }

        return self._audited(
            "docs_update_document",
            run,
            metadata=lambda result: {"resource_id": result["document_id"]},
        )

    def move_file(
        self,
        *,
        file_id: str,
        folder_id: str,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Move a Drive file to another folder after exact approval."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            clean_file = require_id(file_id, "file_id")
            clean_folder = require_id(folder_id, "folder_id")
            metadata = self._get_file_metadata(clean_file)
            previous_parents = metadata["parents"]
            params: dict[str, Any] = {
                "addParents": clean_folder,
                "fields": _FILE_FIELDS,
            }
            if previous_parents:
                params["removeParents"] = ",".join(previous_parents)
            payload = self.client.patch_json(
                f"{DRIVE_BASE}/files/{url_segment(clean_file)}",
                params=params,
                json_body={},
            )
            file_record = _normalize_file(payload)
            if not file_record["id"]:
                file_record["id"] = clean_file
            if clean_folder not in file_record["parents"]:
                raise GoogleAPIError("Google Drive did not confirm the move.")
            return {
                "file": file_record,
                "previous_parents": previous_parents,
                "folder_id": clean_folder,
                "status": "moved",
            }

        return self._audited(
            "drive_move_file",
            run,
            metadata=lambda result: {"resource_id": result["file"]["id"]},
        )

    def delete_file(self, *, file_id: str, confirm: bool = False) -> dict[str, Any]:
        """Delete a Drive file only after exact approval and explicit opt-in."""

        def run() -> dict[str, Any]:
            if not confirm:
                raise GoogleConfirmationRequiredError()
            if not self.settings.google_allow_drive_delete:
                raise GoogleFeatureDisabledError(
                    "Google Drive file deletion is disabled. It requires "
                    "google_allow_drive_delete=true and exact approval."
                )
            clean_id = require_id(file_id, "file_id")
            self.client.delete(
                f"{DRIVE_BASE}/files/{url_segment(clean_id)}"
            )
            return {
                "file_id": clean_id,
                "deleted": True,
                "status": "deleted",
            }

        return self._audited(
            "drive_delete_file",
            run,
            metadata=lambda result: {"resource_id": result["file_id"]},
        )

    def check_access(self) -> None:
        """Minimal Drive files call used by the connection check endpoint."""

        def run() -> dict[str, Any]:
            payload = self.client.get_json(
                f"{DRIVE_BASE}/files",
                params={
                    "pageSize": 1,
                    "q": "trashed = false",
                    "fields": "files(id)",
                },
            )
            if not isinstance(payload, dict):
                raise GoogleAPIError("Google Drive returned an invalid response.")
            return {"ok": True}

        self._audited("drive_check", run)
