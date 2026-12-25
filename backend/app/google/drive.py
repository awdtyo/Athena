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
import secrets
from pathlib import Path
from typing import Any, Callable

from backend.app.config import Settings
from backend.app.file_parsers import DocumentParseError, ParseLimits, format_info, parse_document
from backend.app.google.client import GoogleAPIClient
from backend.app.google.errors import (
    GoogleAPIError,
    GoogleConfirmationRequiredError,
    GoogleError,
    GoogleFeatureDisabledError,
    GoogleNotFoundError,
    GoogleValidationError,
)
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
    ) -> None:
        self.client = client
        self.settings = settings
        self._audit = audit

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

    def read_document_text(
        self,
        *,
        file_id: str | None = None,
        file_name: str | None = None,
        mime_type: str | None = None,
    ) -> dict[str, Any]:
        """Export or download a supported Drive file as bounded text.

        Pass either an existing ``file_id`` or a ``file_name``. A filename is
        resolved through a Drive search and read automatically only when there
        is one clear match; ambiguous matches return candidate metadata.
        """

        def run() -> dict[str, Any]:
            if file_id is not None and file_name is not None:
                raise GoogleValidationError(
                    "Provide either file_id or file_name, not both."
                )
            if file_id is None and file_name is None:
                raise GoogleValidationError(
                    "file_id or file_name is required."
                )
            resolved_file_id = file_id
            if file_name is not None:
                clean_name = require_text(
                    file_name,
                    "file_name",
                    max_length=500,
                    allow_newlines=False,
                )
                search_result = self.search_files(
                    query=clean_name, max_results=100
                )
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
                    return {
                        "status": "ambiguous",
                        "file_name": clean_name,
                        "message": (
                            f"Multiple Google Drive files match {clean_name!r}. "
                            "Ask the user which candidate to read; do not guess."
                        ),
                        "count": len(candidate_payload),
                        "candidates": candidate_payload,
                        "files": candidate_payload,
                    }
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
            max_bytes = self.settings.google_max_attachment_bytes
            warnings: list[str] = []
            raw_bytes: bytes | None = None
            extension = Path(metadata["name"]).suffix.lower()
            is_notebook = (
                extension == ".ipynb"
                or effective_mime in _NOTEBOOK_MIME_TYPES
            )
            if is_notebook:
                raw_bytes = self.client.get_bytes(
                    f"{DRIVE_BASE}/files/{url_segment(clean_id)}",
                    params={"alt": "media"},
                    max_bytes=max_bytes,
                )
                try:
                    parsed = parse_document(
                        raw_bytes,
                        ".ipynb",
                        filename=metadata["name"],
                        limits=ParseLimits(
                            max_text_chars=self.settings.google_max_content_chars
                        ),
                    )
                except DocumentParseError as exc:
                    raise GoogleValidationError(
                        "The Google Drive notebook could not be parsed as text."
                    ) from exc
                text = parsed.text
                warnings = list(parsed.warnings)
                parsed_format = str(parsed.metadata.get("format") or "ipynb")
            elif effective_mime in {
                _GOOGLE_DOCS_MIME,
                _GOOGLE_SHEETS_MIME,
                _GOOGLE_SLIDES_MIME,
            }:
                export_mime = (
                    "text/csv"
                    if effective_mime == _GOOGLE_SHEETS_MIME
                    else "text/plain"
                )
                raw_bytes = self.client.get_bytes(
                    f"{DRIVE_BASE}/files/{url_segment(clean_id)}/export",
                    params={"mimeType": export_mime},
                    max_bytes=max_bytes,
                )
                text = raw_bytes.decode("utf-8", errors="replace")
                parsed_format = {
                    _GOOGLE_DOCS_MIME: "google_doc_text",
                    _GOOGLE_SHEETS_MIME: "google_sheet_csv",
                    _GOOGLE_SLIDES_MIME: "google_slides_text",
                }[effective_mime]
            elif effective_mime in _TEXT_MIME_TYPES:
                raw_bytes = self.client.get_bytes(
                    f"{DRIVE_BASE}/files/{url_segment(clean_id)}",
                    params={"alt": "media"},
                    max_bytes=max_bytes,
                )
                text = raw_bytes.decode("utf-8", errors="replace")
                parsed_format = "text"
            else:
                if format_info(extension) is None:
                    raise GoogleValidationError(
                        "This Google Drive file type cannot be extracted as text."
                    )
                raw_bytes = self.client.get_bytes(
                    f"{DRIVE_BASE}/files/{url_segment(clean_id)}",
                    params={"alt": "media"},
                    max_bytes=max_bytes,
                )
                try:
                    parsed = parse_document(
                        raw_bytes,
                        extension,
                        filename=metadata["name"],
                        limits=ParseLimits(
                            max_text_chars=self.settings.google_max_content_chars
                        ),
                    )
                except DocumentParseError as exc:
                    raise GoogleValidationError(
                        "The Google Drive file could not be parsed as text."
                    ) from exc
                text = parsed.text
                warnings = list(parsed.warnings)
                parsed_format = str(parsed.metadata.get("format") or extension)
            clean_text, truncated = truncate(
                text.strip(), self.settings.google_max_content_chars
            )
            return {
                "file": {
                    "id": metadata["id"],
                    "name": metadata["name"],
                    "mime_type": metadata["mime_type"],
                    "modified_time": metadata["modified_time"],
                    "web_view_link": metadata["web_view_link"],
                },
                "format": parsed_format,
                "size_bytes": len(raw_bytes) if raw_bytes is not None else 0,
                "text": clean_text,
                "truncated": truncated,
                "warnings": warnings,
            }

        return self._audited(
            "drive_read_file",
            run,
            metadata=lambda result: {
                "result_count": int(result.get("count", 1))
                if isinstance(result, dict)
                else 1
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
