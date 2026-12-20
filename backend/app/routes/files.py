"""Allowlisted file browsing, processing, analysis and summarization routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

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
)

router = APIRouter(prefix="/files", tags=["files"])


def _service(request: Request) -> Any:
    return request.app.state.files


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
