"""Source-linked web research endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.research import (
    ResearchNotFoundError,
    ResearchSourceNotReadError,
    ResearchSynthesisError,
    ResearchValidationError,
)
from backend.app.schemas import (
    ResearchReadRequest,
    ResearchSearchRequest,
    ResearchSynthesizeRequest,
)
from backend.app.search import (
    SearchAuthenticationError,
    SearchError,
    SearchNotConfiguredError,
    SearchRateLimitError,
    SearchTimeoutError,
)
from backend.app.web_research import FetchError

router = APIRouter(prefix="/research", tags=["research"])


def _service(request: Request) -> Any:
    return request.app.state.research


def _translate(exc: Exception) -> APIError:
    if isinstance(exc, ResearchNotFoundError):
        return APIError(404, "research_source_not_found", "Research source not found.")
    if isinstance(exc, ResearchSourceNotReadError):
        return APIError(422, "source_not_read", str(exc))
    if isinstance(exc, ResearchSynthesisError):
        return APIError(502, "research_synthesis_failed", str(exc))
    if isinstance(exc, ResearchValidationError):
        return APIError(422, "invalid_research_request", str(exc))
    if isinstance(exc, SearchNotConfiguredError):
        return APIError(503, exc.code, exc.public_message)
    if isinstance(exc, SearchRateLimitError):
        return APIError(429, exc.code, exc.public_message)
    if isinstance(exc, SearchTimeoutError):
        return APIError(504, exc.code, exc.public_message)
    if isinstance(exc, SearchAuthenticationError):
        return APIError(502, exc.code, exc.public_message)
    if isinstance(exc, SearchError):
        return APIError(502, exc.code, exc.public_message)
    if isinstance(exc, FetchError):
        return APIError(exc.status_code, exc.code, exc.public_message)
    return APIError(500, "internal_error", "Internal server error.")


@router.get("/status")
def research_status(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return _service(request).status()


@router.post("/search")
async def research_search(
    payload: ResearchSearchRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return await _service(request).search(
            payload.query, max_results=payload.max_results
        )
    except (SearchError, ResearchValidationError) as exc:
        raise _translate(exc) from exc


@router.post("/read")
async def research_read(
    payload: ResearchReadRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return await _service(request).read(payload.url)
    except (FetchError, ResearchValidationError) as exc:
        raise _translate(exc) from exc


@router.post("/synthesize")
async def research_synthesize(
    payload: ResearchSynthesizeRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return await _service(request).synthesize(
            payload.question, payload.source_ids
        )
    except APIError:
        raise
    except Exception as exc:
        raise _translate(exc) from exc


@router.get("/sources")
def list_research_sources(
    request: Request,
    status: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        sources, total = _service(request).list_sources(
            status=status, limit=limit, offset=offset
        )
    except ResearchValidationError as exc:
        raise _translate(exc) from exc
    return {"sources": sources, "total": total}


@router.get("/sources/{source_id}")
def get_research_source(
    source_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        source = _service(request).get_source(source_id, include_text=True)
    except (ResearchValidationError, ResearchNotFoundError) as exc:
        raise _translate(exc) from exc
    return {"source": source}
