"""Allowlisted file browsing, processing, analysis and summarization routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from starlette.concurrency import run_in_threadpool

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.file_parsers import DocumentParseError
from backend.app.files import FileServiceError
from backend.app.schemas import (
    FileAnalyzeRequest,
    FileDeleteRequest,
    FileProcessRequest,
    FileSearchRequest,
    FileSummarizeRequest,
    FileUploadSearchRequest,
)

router = APIRouter(prefix="/files", tags=["files"])


def _service(request: Request) -> Any:
    return request.app.state.files


def _upload_service(request: Request) -> Any:
    service = getattr(request.app.state, "uploads", None)
    if service is None:
        raise APIError(
            503, "upload_library_unavailable", "Upload library is unavailable."
        )
    return service


async def _read_bounded_upload(request: Request, max_bytes: int) -> bytes:
    from backend.app.uploads import UploadTooLargeError

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > max_bytes:
            raise UploadTooLargeError()
        chunks.append(chunk)
    return b"".join(chunks)


def _translate(exc: Exception) -> APIError:
    if isinstance(exc, FileServiceError):
        return APIError(exc.status_code, exc.code, exc.public_message)
    if isinstance(exc, DocumentParseError):
        return APIError(exc.status_code, exc.code, exc.public_message)
    return APIError(500, "internal_error", "Internal server error.")


@router.get("/roots")
def list_file_roots(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return _service(request).list_roots()


@router.get("/list")
def list_files(
    request: Request,
    root_id: str = Query(min_length=1, max_length=64),
    relative_path: str = Query(default="", max_length=1024),
    limit: int = Query(default=200, ge=1, le=500),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).list_files(
            root_id, relative_path, limit=limit
        )
    except FileServiceError as exc:
        raise _translate(exc) from exc


@router.post("/process", status_code=201)
def process_file(
    payload: FileProcessRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).process_file(
            payload.root_id, payload.relative_path
        )
    except (FileServiceError, DocumentParseError) as exc:
        raise _translate(exc) from exc


@router.get("/documents")
def list_documents(
    request: Request,
    root_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        documents, total = _service(request).list_documents(
            root_id=root_id, limit=limit, offset=offset
        )
    except FileServiceError as exc:
        raise _translate(exc) from exc
    return {"documents": documents, "total": total}


@router.get("/documents/{document_id}")
def get_document(
    document_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        document = _service(request).get_document(document_id)
    except FileServiceError as exc:
        raise _translate(exc) from exc
    return {"document": document}


@router.post("/search")
def search_documents(
    payload: FileSearchRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).search_documents(
            payload.query,
            document_ids=payload.document_ids,
            limit=payload.limit,
        )
    except FileServiceError as exc:
        raise _translate(exc) from exc


@router.post("/analyze")
def analyze_document(
    payload: FileAnalyzeRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).analyze_document(
            payload.document_id,
            operation=payload.operation,
            table_index=payload.table_index,
            column=payload.column,
            group_by=payload.group_by,
            function=payload.function,
            filter_column=payload.filter_column,
            filter_value=payload.filter_value,
            limit=payload.limit,
        )
    except FileServiceError as exc:
        raise _translate(exc) from exc


@router.post("/summarize")
async def summarize_document(
    payload: FileSummarizeRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return await _service(request).summarize_document(
            payload.document_id,
            mode=payload.mode,
            focus=payload.focus,
            confirm_external=payload.confirm_external,
            max_sentences=payload.max_sentences,
        )
    except FileServiceError as exc:
        raise _translate(exc) from exc


@router.post("/delete")
def delete_document(
    payload: FileDeleteRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).delete_document(
            payload.document_id, payload.confirm
        )
    except FileServiceError as exc:
        raise _translate(exc) from exc

@router.post("/uploads", status_code=201)
async def upload_document(
    request: Request,
    filename: str | None = Query(default=None, max_length=512),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _upload_service(request)
    settings = request.app.state.settings
    header_name = request.headers.get("x-athena-filename")
    resolved_name = filename or header_name
    if not resolved_name:
        raise APIError(
            422,
            "filename_required",
            "A filename is required when uploading a document.",
        )
    if len(resolved_name) > 1024:
        raise APIError(422, "invalid_filename", "The filename is too long.")
    declared = request.headers.get("content-type")
    if declared:
        declared = declared.split(";", 1)[0].strip().lower() or None
    try:
        data = await _read_bounded_upload(
            request, int(settings.upload_max_bytes)
        )
        result = await run_in_threadpool(
            lambda: service.upload(
                filename=resolved_name,
                data=data,
                declared_mime=declared,
            )
        )
    except (FileServiceError, DocumentParseError) as exc:
        raise _translate(exc) from exc
    return result


@router.get("/uploads")
def list_uploads(
    request: Request,
    status: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _upload_service(request)
    try:
        documents, total = service.list_uploads(
            limit=limit, offset=offset, status=status
        )
        _count, used_bytes = service.repository.count_upload_usage()
    except FileServiceError as exc:
        raise _translate(exc) from exc
    return {
        "documents": documents,
        "total": total,
        "library": {
            "used_bytes": used_bytes,
            "quota_bytes": int(request.app.state.settings.upload_library_quota_bytes),
            "max_file_bytes": int(request.app.state.settings.upload_max_bytes),
        },
    }


@router.post("/uploads/search")
def search_uploads(
    payload: FileUploadSearchRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _upload_service(request)
    try:
        return service.search_chunks(
            payload.query,
            document_ids=payload.document_ids,
            limit=payload.limit,
        )
    except FileServiceError as exc:
        raise _translate(exc) from exc


@router.get("/uploads/{document_id}")
def get_upload(
    document_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _upload_service(request)
    try:
        return {"document": service.get_upload(document_id)}
    except FileServiceError as exc:
        raise _translate(exc) from exc


@router.get("/uploads/{document_id}/outline")
def get_upload_outline(
    document_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    service = _upload_service(request)
    try:
        return service.get_outline(document_id)
    except FileServiceError as exc:
        raise _translate(exc) from exc

