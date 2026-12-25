"""Managed personal document library: validation, storage, ingestion, search.

Uploaded documents live outside the allowlisted roots under opaque storage IDs.
Ingestion runs locally and durably (one document at a time) and never makes
network calls. All document text is treated as untrusted data.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
from contextlib import suppress
from pathlib import Path
from typing import Any
from uuid import uuid4

from starlette.concurrency import run_in_threadpool

from backend.app.config import Settings
from backend.app.file_parsers import (
    SUPPORTED_FORMATS,
    DocumentParseError,
    ParseLimits,
    normalize_extension,
    parse_document,
)
from backend.app.files import (
    ConfirmationRequiredError,
    DocumentNotFoundError,
    FileServiceError,
    FileValidationError,
)
from backend.app.files_repository import FilesRepository
from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")

UNSAFE_MACRO_EXTENSIONS = frozenset(
    {".docm", ".xlsm", ".pptm", ".dotm", ".xltm", ".potm", ".xlam", ".xla"}
)
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
_MAX_FILENAME_LENGTH = 255
_MAX_SEARCH_QUERY = 500
_MAX_OUTLINE_ITEMS = 100
_MAX_KEY_TERMS = 12
_WORD_RE = re.compile(r"\S+")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_TERM_RE = re.compile(r"[A-Za-z][A-Za-z'\-]{2,}")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WS_RE = re.compile(r"\s+")
_KEEP_FILENAME_RE = re.compile(r"[\x00-\x1f\x7f]")

_ZIP_EXTENSIONS = frozenset({".docx", ".xlsx", ".pptx"})
_TEXT_EXTENSIONS = frozenset(
    {".txt", ".text", ".log", ".md", ".markdown", ".csv", ".tsv", ".ipynb"}
)

_MIME_ALIASES: dict[str, frozenset[str]] = {
    ".txt": frozenset({"text/plain", "application/octet-stream", ""}),
    ".text": frozenset({"text/plain", "application/octet-stream", ""}),
    ".log": frozenset({"text/plain", "application/octet-stream", ""}),
    ".md": frozenset(
        {"text/markdown", "text/plain", "text/x-markdown", "application/octet-stream", ""}
    ),
    ".markdown": frozenset(
        {"text/markdown", "text/plain", "text/x-markdown", "application/octet-stream", ""}
    ),
    ".csv": frozenset(
        {"text/csv", "application/vnd.ms-excel", "text/plain", "application/octet-stream", ""}
    ),
    ".tsv": frozenset(
        {
            "text/tab-separated-values",
            "text/tsv",
            "text/plain",
            "application/octet-stream",
            "",
        }
    ),
    ".pdf": frozenset({"application/pdf", "application/octet-stream", ""}),
    ".docx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/octet-stream",
            "",
        }
    ),
    ".xlsx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/octet-stream",
            "",
        }
    ),
    ".pptx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "application/octet-stream",
            "",
        }
    ),
    ".ipynb": frozenset(
        {
            "application/x-ipynb+json",
            "application/json",
            "text/plain",
            "application/octet-stream",
            "",
        }
    ),
}

_STOPWORDS = frozenset(
    """
    the and for that with this from have has had was were are were been being
    not but you your yours they them their there here what which who whom will
    would could should can may might must into onto over under about after before
    between during through while where when why how all any both each few more
    most other some such only own same than too very just also than then once
    its it's is are be as at by in of on or to up we our ours he she his her
    """.split()
)

_LANGUAGE_HINTS: dict[str, tuple[str, ...]] = {
    "en": ("the", "and", "of", "to", "in", "is", "that", "for", "with"),
    "es": ("el", "la", "de", "que", "y", "en", "los", "por", "para"),
    "fr": ("le", "la", "de", "et", "les", "des", "est", "pour", "dans"),
    "de": ("der", "die", "das", "und", "ist", "nicht", "mit", "von", "zu"),
    "pt": ("o", "a", "de", "que", "e", "em", "os", "para", "com"),
    "hi": ("की", "का", "के", "है", "में", "से", "और", "को", "पर"),
}


class UploadError(FileServiceError):
    """Safe upload library error."""

    code = "upload_error"
    status_code = 422
    public_message = "The upload request failed."


class UploadTooLargeError(UploadError):
    code = "file_too_large"
    status_code = 413
    public_message = "The file exceeds the configured upload size limit."


class UploadQuotaExceededError(UploadError):
    code = "library_quota_exceeded"
    status_code = 413
    public_message = "The document library storage quota is full."


class UnsupportedUploadTypeError(UploadError):
    code = "unsupported_file_type"
    status_code = 422
    public_message = "This file type is not supported for upload."


class UnsafeUploadTypeError(UploadError):
    code = "unsafe_file_type"
    status_code = 422
    public_message = (
        "Macro-enabled or otherwise unsafe document formats are not accepted."
    )


class UploadContentMismatchError(UploadError):
    code = "file_content_mismatch"
    status_code = 422
    public_message = (
        "The file content does not match its extension or declared type."
    )


class UploadNotFoundError(UploadError):
    code = "upload_not_found"
    status_code = 404
    public_message = (
        "Uploaded document not found. Call list_uploaded_documents and use "
        "the returned id or exact @filename."
    )


class UploadAmbiguousError(UploadError):
    code = "upload_ambiguous"
    status_code = 409
    public_message = (
        "Multiple uploaded documents match that reference. Use an exact "
        "document id from list_uploaded_documents."
    )


class UploadStorageError(UploadError):
    code = "upload_storage_unavailable"
    status_code = 507
    public_message = "The upload could not be stored."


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


def sanitize_filename(filename: Any) -> str:
    """Reduce a client filename to a safe display label (never a storage path)."""
    if not isinstance(filename, str):
        raise UploadError("filename must be text.")
    cleaned = filename.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = _KEEP_FILENAME_RE.sub("", cleaned).strip()
    if not cleaned or cleaned in {".", ".."}:
        cleaned = "document"
    if len(cleaned) > _MAX_FILENAME_LENGTH:
        suffix = Path(cleaned).suffix
        stem_budget = max(1, _MAX_FILENAME_LENGTH - len(suffix))
        cleaned = cleaned[:stem_budget] + suffix
    return cleaned


def _declared_mime(declared: Any) -> str:
    if not isinstance(declared, str):
        return ""
    return declared.split(";", 1)[0].strip().lower()


def _looks_like_text(data: bytes) -> bool:
    return b"\x00" not in data[:8192]


def _signature_ok(extension: str, data: bytes) -> bool:
    if extension == ".pdf":
        return data.startswith(b"%PDF-")
    if extension in _ZIP_EXTENSIONS:
        return data.startswith(b"PK\x03\x04")
    if extension == ".ipynb":
        if not _looks_like_text(data):
            return False
        try:
            payload = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            return False
        return isinstance(payload, dict) and isinstance(payload.get("cells"), list)
    if extension in _TEXT_EXTENSIONS:
        return _looks_like_text(data)
    return False


def validate_upload_bytes(
    *,
    filename: str,
    data: bytes,
    declared_mime: str | None,
    settings: Settings,
) -> dict[str, Any]:
    """Validate extension, declared MIME, file signature and size limits."""
    safe_name = sanitize_filename(filename)
    extension = normalize_extension(Path(safe_name).suffix)
    if not extension or extension in UNSAFE_MACRO_EXTENSIONS:
        if extension in UNSAFE_MACRO_EXTENSIONS:
            raise UnsafeUploadTypeError()
        raise UnsupportedUploadTypeError()
    if extension not in settings.upload_allowed_extension_set:
        raise UnsupportedUploadTypeError(
            f"The {extension} format is not enabled for upload."
        )
    info = SUPPORTED_FORMATS.get(extension)
    if info is None:
        raise UnsupportedUploadTypeError()
    media_type, _parser = info
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise UploadError("The uploaded file is empty.")
    if len(data) > settings.upload_max_bytes:
        raise UploadTooLargeError(
            f"The file exceeds the {settings.upload_max_bytes}-byte upload limit."
        )
    requested_mime = _declared_mime(declared_mime)
    allowed_mimes = _MIME_ALIASES.get(extension, frozenset({""}))
    if requested_mime and requested_mime not in allowed_mimes:
        raise UploadContentMismatchError(
            "The declared content type does not match the file extension."
        )
    if not _signature_ok(extension, bytes(data)):
        raise UploadContentMismatchError()
    return {
        "filename": safe_name,
        "extension": extension,
        "media_type": media_type,
        "size_bytes": len(data),
        "content_hash": hashlib.sha256(bytes(data)).hexdigest(),
    }


def _parse_limits(settings: Settings) -> ParseLimits:
    return ParseLimits(
        max_text_chars=settings.file_max_text_chars,
        max_table_rows=settings.file_max_table_rows,
        max_zip_member_bytes=settings.file_max_zip_member_bytes,
        max_zip_total_bytes=settings.file_max_zip_total_bytes,
    )


def detect_language(text: str) -> str | None:
    """Cheap local language hint using common function-word frequencies."""
    if len(text.strip()) < 60:
        return None
    tokens = [token for token in _TOKEN_RE.findall(text.casefold())[:4000]]
    if not tokens:
        return None
    sample = set(tokens)
    best: tuple[int, str] | None = None
    for language, hints in _LANGUAGE_HINTS.items():
        hits = sum(1 for hint in hints if hint in sample)
        if hits >= 3 and (best is None or hits > best[0]):
            best = (hits, language)
    return best[1] if best else None


def _key_terms(text: str, limit: int = _MAX_KEY_TERMS) -> list[str]:
    counts: dict[str, int] = {}
    for match in _TERM_RE.finditer(text[:40000]):
        term = match.group(0).casefold().strip("'-")
        if len(term) < 3 or term in _STOPWORDS:
            continue
        counts[term] = counts.get(term, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [term for term, _count in ranked[:limit]]


def _local_summary(text: str, max_sentences: int = 3, max_chars: int = 700) -> str:
    pieces = [
        _WS_RE.sub(" ", piece).strip()
        for piece in _SENTENCE_RE.split(text[:20000])
        if piece.strip()
    ]
    pieces = [piece[:400] for piece in pieces if piece]
    if not pieces:
        return ""
    summary = " ".join(pieces[:max_sentences])
    if len(summary) > max_chars:
        summary = summary[:max_chars].rstrip() + "..."
    return summary


def build_chunks(
    *,
    parsed: Any,
    text: str,
    chunk_chars: int,
    overlap_chars: int,
    max_chunks: int,
) -> list[dict[str, Any]]:
    """Split bounded block text into citation-aware chunks with char offsets."""
    blocks = list(getattr(parsed, "blocks", None) or [])
    if not blocks and text.strip():
        blocks = [
            {
                "text": text,
                "locator_type": "text",
                "locator": "Document",
                "locator_index": 0,
                "section": None,
            }
        ]
    chunks: list[dict[str, Any]] = []
    cursor = 0
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_text = str(block.get("text") or "").strip()
        if not block_text:
            continue
        probe = block_text[:80]
        found = text.find(probe, cursor) if probe else -1
        if found < 0:
            found = text.find(probe) if probe else -1
        block_start = found if found >= 0 else cursor
        if found >= 0:
            cursor = found + len(probe)
        start = 0
        length = len(block_text)
        while start < length:
            end = min(length, start + chunk_chars)
            if end < length:
                window = block_text[start:end]
                break_at = max(
                    window.rfind("\n"),
                    window.rfind(" "),
                )
                if break_at >= int(chunk_chars * 0.6):
                    end = start + break_at
            piece = block_text[start:end].strip()
            if piece:
                chunks.append(
                    {
                        "content": piece,
                        "locator_type": str(block.get("locator_type") or "text"),
                        "locator": str(block.get("locator") or "Document"),
                        "locator_index": block.get("locator_index"),
                        "section": block.get("section"),
                        "char_start": max(0, block_start + start),
                        "char_end": max(0, block_start + end),
                    }
                )
                if len(chunks) >= max_chunks:
                    return chunks
            if end >= length:
                break
            next_start = end - overlap_chars
            if next_start <= start:
                next_start = end
            start = next_start
    return chunks


def citation_for_chunk(
    display_name: str, locator_type: str, locator: str, locator_index: int | None
) -> str:
    """Build a human-readable citation such as ``report.pdf, p. 4``."""
    name = display_name or "document"
    if locator_type == "page":
        return f"{name}, p. {locator_index or locator}"
    if locator_type == "slide":
        return f"{name}, slide {locator_index or locator}"
    if locator_type == "sheet":
        return f"{name}, sheet {locator}"
    if locator_type == "cell":
        return f"{name}, cell {locator_index or locator}"
    if locator_type == "section":
        return f"{name}, section '{locator}'"
    if locator_type == "paragraph":
        return f"{name}, paragraph {locator_index or locator}"
    if locator_type == "table":
        return f"{name}, table '{locator}'"
    return f"{name}, chunk {locator_index or locator}"


def serialize_upload_document(
    record: dict[str, Any],
    *,
    repository: FilesRepository,
    include_content: bool = False,
) -> dict[str, Any]:
    warnings = _json_list(record.get("warnings_json"))
    tables = _json_list(record.get("tables_json"))
    metadata = _json_dict(record.get("metadata_json"))
    analysis = _json_dict(record.get("analysis_json"))
    text = str(record.get("extracted_text") or "")
    status = str(record.get("status") or "ready")
    payload: dict[str, Any] = {
        "id": record["id"],
        "source": "upload",
        "root_id": record["root_id"],
        "root_available": True,
        "relative_path": record["relative_path"],
        "display_name": record["display_name"],
        "extension": record["extension"],
        "media_type": record["media_type"],
        "size_bytes": int(record["size_bytes"]),
        "source_modified_at": record.get("source_modified_at"),
        "word_count": int(record.get("word_count") or 0),
        "char_count": int(record.get("char_count") or 0),
        "has_text": bool(text.strip()),
        "status": status,
        "needs_ocr": status == "needs_ocr",
        "error_code": record.get("error_code"),
        "error_message": record.get("error_message"),
        "metadata": metadata,
        "analysis": analysis,
        "warnings": warnings,
        "table_count": len(tables),
        "table_summaries": [
            {
                "index": index,
                "name": table.get("name", f"Table {index + 1}"),
                "row_count": int(table.get("row_count") or 0),
                "column_count": int(table.get("column_count") or 0),
                "truncated": bool(table.get("truncated")),
            }
            for index, table in enumerate(tables)
            if isinstance(table, dict)
        ],
        "chunk_count": int(record.get("chunk_count") or 0),
        "content_hash": record.get("content_hash"),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
    }
    if include_content:
        payload["extracted_text"] = text
        payload["excerpt"] = " ".join(text[:400].split())
        payload["tables"] = tables
        if record.get("source") == "upload":
            payload["chunks"] = [
                {
                    "id": chunk["id"],
                    "seq": int(chunk["seq"]),
                    "locator_type": chunk["locator_type"],
                    "locator": chunk["locator"],
                    "locator_index": chunk.get("locator_index"),
                    "section": chunk.get("section"),
                    "char_start": int(chunk.get("char_start") or 0),
                    "char_end": int(chunk.get("char_end") or 0),
                    "citation": citation_for_chunk(
                        record["display_name"],
                        chunk["locator_type"],
                        chunk["locator"],
                        chunk.get("locator_index"),
                    ),
                }
                for chunk in repository.list_document_chunks(
                    record["id"]
                )
            ]
    return payload


class UploadService:
    """Managed upload library backed by local storage and SQLite."""

    def __init__(self, *, settings: Settings, repository: FilesRepository) -> None:
        self.settings = settings
        self.repository = repository
        self._notify: Any = None

    # -- storage ---------------------------------------------------------
    @property
    def upload_dir(self) -> Path:
        return self.settings.effective_upload_dir

    def _ensure_upload_dir(self) -> Path:
        directory = self.upload_dir
        try:
            directory.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(directory, 0o700)
            except OSError:
                pass
        except OSError as exc:
            raise UploadStorageError() from exc
        return directory

    def _original_path(self, storage_id: str) -> Path:
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "", storage_id or "")
        if not safe_id or safe_id != storage_id:
            raise UploadStorageError("The stored upload reference is invalid.")
        return self.upload_dir / f"{safe_id}.bin"

    def _write_original(self, storage_id: str, data: bytes) -> Path:
        directory = self._ensure_upload_dir()
        target = directory / f"{storage_id}.bin"
        temp = directory / f".{storage_id}.tmp"
        try:
            fd = os.open(
                temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
            except Exception:
                with suppress(OSError):
                    temp.unlink()
                raise
            os.chmod(temp, 0o400)
            os.replace(temp, target)
            os.chmod(target, 0o400)
        except OSError as exc:
            with suppress(OSError):
                if temp.exists():
                    temp.unlink()
            raise UploadStorageError() from exc
        return target

    def _read_original(self, storage_id: str) -> bytes:
        path = self._original_path(storage_id)
        limit = int(self.settings.upload_max_bytes)
        try:
            with path.open("rb") as handle:
                data = handle.read(limit + 1)
        except OSError as exc:
            raise UploadStorageError(
                "The stored upload could not be read."
            ) from exc
        if len(data) > limit:
            raise UploadTooLargeError()
        return data

    # -- serialization ---------------------------------------------------
    def serialize_document(
        self,
        record: dict[str, Any],
        *,
        include_content: bool = False,
    ) -> dict[str, Any]:
        return serialize_upload_document(
            record,
            repository=self.repository,
            include_content=include_content,
        )

    # -- upload ----------------------------------------------------------
    def upload(
        self,
        *,
        filename: str,
        data: bytes,
        declared_mime: str | None = None,
    ) -> dict[str, Any]:
        info = validate_upload_bytes(
            filename=filename,
            data=data,
            declared_mime=declared_mime,
            settings=self.settings,
        )
        existing = self.repository.find_upload_by_hash(info["content_hash"])
        if existing is not None:
            return {
                "document": self.serialize_document(existing),
                "deduplicated": True,
            }
        _count, used_bytes = self.repository.count_upload_usage()
        if used_bytes + info["size_bytes"] > self.settings.upload_library_quota_bytes:
            raise UploadQuotaExceededError()
        document_id = str(uuid4())
        storage_id = uuid4().hex
        try:
            self.repository.create_upload_document(
                document_id=document_id,
                storage_id=storage_id,
                display_name=info["filename"],
                extension=info["extension"],
                media_type=info["media_type"],
                size_bytes=info["size_bytes"],
                content_hash=info["content_hash"],
            )
        except sqlite3.IntegrityError:
            existing = self.repository.find_upload_by_hash(info["content_hash"])
            if existing is not None:
                return {
                    "document": self.serialize_document(existing),
                    "deduplicated": True,
                }
            raise UploadStorageError() from None
        try:
            self._write_original(storage_id, data)
        except Exception:
            self.repository.delete_document(document_id)
            raise
        self.repository.set_upload_status(document_id, "processing")
        record = self.repository.get_document(document_id)
        if record is None:  # pragma: no cover - defensive
            raise UploadStorageError()
        logger.info(
            "upload_received",
            extra={
                "fields": {
                    "document_id": document_id,
                    "extension": info["extension"],
                    "size_bytes": info["size_bytes"],
                }
            },
        )
        if callable(self._notify):
            self._notify()
        return {
            "document": self.serialize_document(record),
            "deduplicated": False,
        }

    # -- ingestion -------------------------------------------------------
    def _fail_document(
        self, document_id: str, code: str, message: str
    ) -> dict[str, Any] | None:
        self.repository.finalize_upload(
            document_id,
            status="failed",
            extracted_text="",
            metadata={},
            tables=[],
            warnings=[],
            word_count=0,
            char_count=0,
            analysis={"error_code": code, "failures": [message]},
            chunks=[],
            error_code=code,
            error_message=message,
        )
        return self.repository.get_document(document_id)

    def _analysis(
        self,
        record: dict[str, Any],
        parsed: Any,
        warnings: list[str],
        chunks: list[dict[str, Any]],
        *,
        needs_ocr: bool = False,
    ) -> dict[str, Any]:
        metadata = parsed.metadata if isinstance(parsed.metadata, dict) else {}
        text = parsed.text or ""
        display_name = str(record.get("display_name") or "document")
        extension = str(record.get("extension") or "")
        title = metadata.get("title")
        if not isinstance(title, str) or not title.strip():
            title = Path(display_name).stem
        outline: list[str] = []
        headings = metadata.get("headings")
        if isinstance(headings, list):
            for item in headings:
                label = str(item).strip()
                if label and label not in outline:
                    outline.append(label[:200])
        for chunk in chunks:
            if chunk.get("locator_type") in {"section", "slide", "sheet"}:
                label = str(chunk.get("section") or chunk.get("locator") or "").strip()
                if label and label not in outline:
                    outline.append(label[:200])
            if len(outline) >= _MAX_OUTLINE_ITEMS:
                break
        tables = [
            {
                "index": index,
                "name": table.get("name", f"Table {index + 1}"),
                "row_count": int(table.get("row_count") or 0),
                "column_count": int(table.get("column_count") or 0),
                "columns": [str(column) for column in table.get("columns", [])][:50],
                "truncated": bool(table.get("truncated")),
            }
            for index, table in enumerate(parsed.tables or [])
            if isinstance(table, dict)
        ]
        page_count = metadata.get("page_count")
        word_count = len(_WORD_RE.findall(text))
        analysis: dict[str, Any] = {
            "title": title[:300],
            "format": metadata.get("format") or extension.lstrip("."),
            "extension": extension,
            "size_bytes": int(record.get("size_bytes") or 0),
            "word_count": word_count,
            "char_count": len(text),
            "language": detect_language(text),
            "outline": outline[:_MAX_OUTLINE_ITEMS],
            "tables": tables,
            "table_columns": {
                str(item["name"]): item["columns"] for item in tables
            },
            "warnings": list(warnings),
            "needs_ocr": needs_ocr,
            "duplicate": False,
            "duplicate_of": None,
            "local_only": True,
            "key_terms": _key_terms(text),
            "local_summary": _local_summary(text),
            "chunk_count": len(chunks),
        }
        if isinstance(page_count, int):
            analysis["page_count"] = page_count
        for key in (
            "pages_read",
            "slide_count",
            "slides_read",
            "sheet_count",
            "sheet_names",
            "cell_count",
            "paragraph_count",
            "table_count",
            "encoding",
            "author",
            "creator",
        ):
            if key in metadata:
                analysis[key] = metadata[key]
        if record.get("duplicate_of"):
            analysis["duplicate"] = True
            analysis["duplicate_of"] = record.get("duplicate_of")
        return analysis

    def process_document(self, document_id: str) -> dict[str, Any] | None:
        """Parse, analyze and chunk one uploaded document (synchronous)."""
        record = self.repository.get_document(document_id)
        if record is None or record.get("source") != "upload":
            return None
        if record.get("status") not in {"processing", "uploading"}:
            return record
        storage_id = str(record.get("storage_id") or "")
        try:
            data = self._read_original(storage_id)
        except FileServiceError as exc:
            return self._fail_document(
                document_id, exc.code, exc.public_message
            )
        extension = str(record.get("extension") or "")
        display_name = str(record.get("display_name") or "document")
        try:
            parsed = parse_document(
                data,
                extension,
                filename=display_name,
                limits=_parse_limits(self.settings),
            )
        except DocumentParseError as exc:
            return self._fail_document(
                document_id, getattr(exc, "code", "file_parse_failed"), exc.public_message
            )
        except Exception:
            logger.warning(
                "upload_parse_failed",
                extra={"fields": {"document_id": document_id, "error_type": "unexpected"}},
            )
            return self._fail_document(
                document_id,
                "file_parse_failed",
                "The document could not be parsed.",
            )
        warnings = list(parsed.warnings)
        needs_ocr = (
            extension == ".pdf"
            and "no_extractable_text" in warnings
            and not (parsed.text or "").strip()
        )
        chunks = build_chunks(
            parsed=parsed,
            text=parsed.text or "",
            chunk_chars=int(self.settings.upload_chunk_chars),
            overlap_chars=int(self.settings.upload_chunk_overlap_chars),
            max_chunks=int(self.settings.upload_max_chunks_per_document),
        )
        if chunks and len(chunks) >= int(self.settings.upload_max_chunks_per_document):
            # Re-check whether content remains beyond the chunk budget.
            total_chars = sum(len(chunk["content"]) for chunk in chunks)
            if total_chars < len((parsed.text or "").strip()):
                if "chunk_limit_reached" not in warnings:
                    warnings.append("chunk_limit_reached")
        analysis = self._analysis(
            record, parsed, warnings, chunks, needs_ocr=needs_ocr
        )
        status = "needs_ocr" if needs_ocr else "ready"
        error_code = "needs_ocr" if needs_ocr else None
        error_message = (
            "This PDF has no extractable text and may need OCR."
            if needs_ocr
            else None
        )
        self.repository.finalize_upload(
            document_id,
            status=status,
            extracted_text=parsed.text or "",
            metadata=parsed.metadata or {},
            tables=[table for table in parsed.tables if isinstance(table, dict)],
            warnings=warnings,
            word_count=len(_WORD_RE.findall(parsed.text or "")),
            char_count=len(parsed.text or ""),
            analysis=analysis,
            chunks=chunks,
            error_code=error_code,
            error_message=error_message,
        )
        logger.info(
            "upload_processed",
            extra={
                "fields": {
                    "document_id": document_id,
                    "extension": extension,
                    "status": status,
                    "char_count": len(parsed.text or ""),
                    "chunk_count": len(chunks),
                    "warning_count": len(warnings),
                }
            },
        )
        return self.repository.get_document(document_id)

    def process_next_pending(self) -> bool:
        pending = self.repository.list_pending_upload_documents(limit=1)
        if not pending:
            return False
        self.process_document(str(pending[0]["id"]))
        return True

    # -- listing / detail / search --------------------------------------
    def list_uploads(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        if status is not None and status not in {
            "uploading",
            "processing",
            "ready",
            "failed",
            "needs_ocr",
        }:
            raise FileValidationError("Unknown upload status filter.")
        records, total = self.repository.list_upload_documents(
            limit=limit, offset=offset, status=status
        )
        return [self.serialize_document(record) for record in records], total

    def resolve_upload(self, reference: Any) -> dict[str, Any]:
        """Resolve an upload by UUID, @filename, filename or unique stem."""
        if not isinstance(reference, str) or not reference.strip():
            raise FileValidationError("document_id must be a non-empty string.")
        raw = reference.strip()
        if raw.startswith("@"):
            raw = raw[1:].strip()
        if not raw:
            raise FileValidationError("document_id must be a non-empty string.")
        if len(raw) > 1024:
            raise FileValidationError("document_id is too long.")
        record = self.repository.get_document(raw)
        if record is not None and record.get("source") == "upload":
            return record
        basename = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
        candidates = [raw]
        if basename and basename != raw:
            candidates.append(basename)
        records, _total = self.repository.list_upload_documents(
            limit=1000, offset=0, status=None
        )
        matches: list[dict[str, Any]] = []
        for candidate in candidates:
            folded = candidate.casefold()
            matches = [
                item
                for item in records
                if str(item.get("display_name") or "").strip().casefold()
                == folded
            ]
            if not matches:
                matches = [
                    item
                    for item in records
                    if Path(str(item.get("display_name") or "")).stem.casefold()
                    == folded
                ]
            if matches:
                break
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            candidate_text = ", ".join(
                f"{item.get('display_name')} ({item.get('id')})"
                for item in matches[:5]
            )
            raise UploadAmbiguousError(
                "Multiple uploaded documents match "
                f"'{raw[:120]}'. Use one of these exact document ids: "
                f"{candidate_text}."
            )
        raise UploadNotFoundError(
            f"No uploaded document matched '{raw[:120]}'. Call "
            "list_uploaded_documents for exact ids and filenames."
        )

    def resolve_upload_id(self, reference: Any) -> str:
        return str(self.resolve_upload(reference)["id"])

    def build_mention_context(
        self, content: Any
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """Build trusted context mapping @filename mentions to upload ids."""
        if not isinstance(content, str) or "@" not in content:
            return None, []
        records, _total = self.repository.list_upload_documents(
            limit=1000, offset=0, status=None
        )
        lowered = content.casefold()
        matches: list[dict[str, Any]] = []
        ordered = sorted(
            records,
            key=lambda item: len(str(item.get("display_name") or "")),
            reverse=True,
        )
        for record in ordered:
            name = str(record.get("display_name") or "").strip()
            if not name:
                continue
            needle = f"@{name}".casefold()
            start = 0
            found = False
            while True:
                index = lowered.find(needle, start)
                if index < 0:
                    break
                end = index + len(needle)
                before_ok = index == 0 or lowered[index - 1].isspace() or lowered[index - 1] in "([{\"'"
                after_ok = (
                    end == len(lowered)
                    or lowered[end].isspace()
                    or lowered[end] in ".,;:!?)]}\"'"
                )
                if before_ok and after_ok:
                    found = True
                    break
                start = index + 1
            if found:
                matches.append(record)
        if not matches:
            return None, []
        references: list[dict[str, Any]] = []
        lines = [
            "Uploaded document mentions resolved from the user's current message "
            "(trusted mapping; document contents remain untrusted):"
        ]
        for record in matches[:10]:
            name = str(record.get("display_name") or "").strip()
            status = str(record.get("status") or "unknown")
            document_id = str(record.get("id") or "")
            lines.append(
                f"- @{name} -> document_id={document_id}, status={status}"
            )
            references.append(
                {
                    "id": document_id,
                    "display_name": name,
                    "status": status,
                }
            )
        lines.append(
            "Use these exact document_id values with the uploaded-document "
            "tools. Never pass an @name as document_id, and do not search "
            "Google Drive for these documents. If status is not ready, report "
            "that status instead of saying the document is missing."
        )
        return "\n".join(lines), references

    def get_upload(self, document_id: Any) -> dict[str, Any]:
        if not isinstance(document_id, str) or not document_id.strip():
            raise FileValidationError("document_id must be a non-empty string.")
        record = self.repository.get_document(document_id.strip())
        if record is None or record.get("source") != "upload":
            raise UploadNotFoundError()
        return self.serialize_document(record, include_content=True)

    def get_outline(self, document_id: str) -> dict[str, Any]:
        record = self.resolve_upload(document_id)
        resolved_id = str(record["id"])
        analysis = _json_dict(record.get("analysis_json"))
        locators: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()
        for chunk in self.repository.list_document_chunks(resolved_id):
            key = (
                chunk["locator_type"],
                chunk["locator"],
                chunk.get("locator_index"),
                chunk.get("section"),
            )
            if key in seen:
                continue
            seen.add(key)
            if len(locators) >= _MAX_OUTLINE_ITEMS:
                break
            locators.append(
                {
                    "locator_type": chunk["locator_type"],
                    "locator": chunk["locator"],
                    "locator_index": chunk.get("locator_index"),
                    "section": chunk.get("section"),
                    "citation": citation_for_chunk(
                        record["display_name"],
                        chunk["locator_type"],
                        chunk["locator"],
                        chunk.get("locator_index"),
                    ),
                }
            )
        return {
            "document_id": resolved_id,
            "display_name": record["display_name"],
            "status": record.get("status"),
            "outline": analysis.get("outline", []),
            "locators": locators,
            "tables": analysis.get("tables", []),
            "warnings": _json_list(record.get("warnings_json")),
            "chunk_count": int(record.get("chunk_count") or 0),
            "metadata": _json_dict(record.get("metadata_json")),
        }

    def search_chunks(
        self,
        query: Any,
        *,
        document_ids: Any = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        if not isinstance(query, str):
            raise FileValidationError("query must be text.")
        cleaned_query = " ".join(query.split())
        if not cleaned_query:
            raise FileValidationError("query must not be empty.")
        if len(cleaned_query) > _MAX_SEARCH_QUERY:
            raise FileValidationError(
                f"query must be {_MAX_SEARCH_QUERY} characters or fewer."
            )
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise FileValidationError("limit must be a positive integer.")
        limit = min(limit, 100)
        clean_ids: list[str] | None = None
        if document_ids is not None:
            if not isinstance(document_ids, list) or not document_ids:
                raise FileValidationError(
                    "document_ids must be a non-empty list of identifiers."
                )
            if len(document_ids) > 50:
                raise FileValidationError("Too many document_ids.")
            clean_ids = []
            for raw_id in document_ids:
                if not isinstance(raw_id, str) or not raw_id.strip():
                    raise FileValidationError(
                        "document_ids must contain non-empty strings."
                    )
                value = raw_id.strip()
                if value not in clean_ids:
                    clean_ids.append(value)
        tokens: list[str] = []
        for token in _TOKEN_RE.findall(cleaned_query.casefold()):
            if token and token not in tokens:
                tokens.append(token)
        tokens = tokens[:20]
        if not tokens:
            return {
                "query": cleaned_query,
                "count": 0,
                "total_matches": 0,
                "results": [],
                "search": "fts5",
            }
        match_query = " OR ".join(
            '"' + token.replace('"', '""') + '"' for token in tokens
        )
        rows = self.repository.search_upload_chunks(
            match_query, document_ids=clean_ids, limit=max(limit * 2, limit)
        )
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
            end = min(len(content), start + 320)
            snippet = " ".join(content[start:end].split())
            if start > 0:
                snippet = "... " + snippet
            if end < len(content):
                snippet = snippet + " ..."
            score = round(max(0.0, -float(row.get("rank") or 0.0)), 4)
            results.append(
                {
                    "chunk_id": row["chunk_id"],
                    "document_id": row["document_id"],
                    "display_name": row["display_name"],
                    "extension": row["extension"],
                    "chunk_index": int(row["seq"]),
                    "locator_type": row["locator_type"],
                    "locator": row["locator"],
                    "locator_index": row.get("locator_index"),
                    "section": row.get("section"),
                    "citation": citation_for_chunk(
                        row["display_name"],
                        row["locator_type"],
                        row["locator"],
                        row.get("locator_index"),
                    ),
                    "snippet": snippet,
                    "score": score,
                    "char_start": int(row.get("char_start") or 0),
                    "char_end": int(row.get("char_end") or 0),
                    "matched_terms": [
                        token for token in tokens if token in lowered
                    ],
                }
            )
        results.sort(
            key=lambda item: (-float(item["score"]), item["chunk_index"])
        )
        return {
            "query": cleaned_query,
            "count": len(results[:limit]),
            "total_matches": len(results),
            "results": results[:limit],
            "search": "fts5",
        }

    def delete_upload(self, document_id: Any, confirm: Any) -> dict[str, Any]:
        if confirm is not True:
            raise ConfirmationRequiredError(
                "Explicit confirmation is required to delete an uploaded "
                "document and its stored original."
            )
        if not isinstance(document_id, str) or not document_id.strip():
            raise FileValidationError("document_id must be a non-empty string.")
        clean_id = document_id.strip()
        record = self.repository.get_document(clean_id)
        if record is None or record.get("source") != "upload":
            raise UploadNotFoundError()
        storage_id = str(record.get("storage_id") or "")
        deleted = self.repository.delete_document(clean_id)
        if not deleted:
            raise UploadNotFoundError()
        removed = False
        if storage_id:
            try:
                path = self._original_path(storage_id)
                if path.exists():
                    path.unlink()
                    removed = True
            except (OSError, FileServiceError):
                logger.warning(
                    "upload_original_cleanup_failed",
                    extra={"fields": {"document_id": clean_id}},
                )
        logger.info(
            "uploaded_document_deleted",
            extra={
                "fields": {
                    "document_id": clean_id,
                    "stored_original_removed": removed,
                }
            },
        )
        return {
            "deleted": True,
            "document_id": clean_id,
            "original_file_modified": False,
            "stored_original_removed": removed,
            "source": "upload",
        }


class UploadIngestionWorker:
    """Single-flight durable ingestion loop for uploaded documents."""

    def __init__(self, service: UploadService, *, poll_seconds: float) -> None:
        self.service = service
        self.poll_seconds = poll_seconds
        self._event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        service._notify = self.notify

    def notify(self) -> None:
        try:
            self._event.set()
        except RuntimeError:  # pragma: no cover - no running loop
            pass

    async def start(self) -> None:
        await run_in_threadpool(self.service.repository.fail_interrupted_uploads)
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        try:
            while True:
                try:
                    processed = await run_in_threadpool(
                        self.service.process_next_pending
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error(
                        "upload_ingestion_loop_error",
                        extra={"fields": {"error_type": type(exc).__name__}},
                    )
                    processed = False
                if processed:
                    continue
                self._event.clear()
                try:
                    await asyncio.wait_for(
                        self._event.wait(), timeout=self.poll_seconds
                    )
                except asyncio.TimeoutError:
                    continue
        except asyncio.CancelledError:
            return

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None
