"""Source-linked web research endpoints."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.research import (
    ResearchNotFoundError,
    ResearchRunNotFoundError,
    ResearchSourceNotReadError,
    ResearchSynthesisError,
    ResearchValidationError,
)
from backend.app.schemas import (
    ResearchAskRequest,
    ResearchReadRequest,
    ResearchSearchRequest,
    ResearchSynthesizeRequest,
)
from backend.app.search import (
    SearchAuthenticationError,
    SearchError,
    SearchInvalidRequestError,
    SearchNotConfiguredError,
    SearchRateLimitError,
    SearchTimeoutError,
    build_search_options,
)
from backend.app.web_research import FetchError

router = APIRouter(prefix="/research", tags=["research"])


def _service(request: Request) -> Any:
    return request.app.state.research


def _translate(exc: Exception) -> APIError:
    if isinstance(exc, ResearchNotFoundError):
        return APIError(404, "research_source_not_found", "Research source not found.")
    if isinstance(exc, ResearchRunNotFoundError):
        return APIError(404, "research_run_not_found", "Research run not found.")
    if isinstance(exc, ResearchSourceNotReadError):
        return APIError(422, "source_not_read", str(exc))
    if isinstance(exc, ResearchSynthesisError):
        return APIError(502, "research_synthesis_failed", str(exc))
    if isinstance(exc, ResearchValidationError):
        return APIError(422, "invalid_research_request", str(exc))
    if isinstance(exc, SearchInvalidRequestError):
        return APIError(422, "invalid_research_request", exc.public_message)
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
            payload.query,
            max_results=payload.max_results,
            site=payload.site,
            domains=payload.domains,
            freshness=payload.freshness,
            start_date=payload.start_date,
            end_date=payload.end_date,
            topic=payload.topic,
            language=payload.language,
            region=payload.region,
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


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/ask")
async def research_ask(
    payload: ResearchAskRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> Any:
    service = _service(request)
    if not payload.question.strip():
        raise APIError(
            422, "invalid_research_request", "question must be non-empty."
        )
    try:
        build_search_options(
            site=payload.site,
            domains=payload.domains,
            freshness=payload.freshness,
            start_date=payload.start_date,
            end_date=payload.end_date,
            topic=payload.topic,
            language=payload.language,
            region=payload.region,
        )
    except ValueError as exc:
        raise APIError(422, "invalid_research_request", str(exc)) from exc
    if not service.provider.is_configured:
        raise _translate(SearchNotConfiguredError())

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for event_name, data in service.ask_events(
                payload.question,
                payload.mode,
                site=payload.site,
                domains=payload.domains,
                freshness=payload.freshness,
                start_date=payload.start_date,
                end_date=payload.end_date,
                topic=payload.topic,
                language=payload.language,
                region=payload.region,
                links_only=payload.links_only,
            ):
                yield _sse(event_name, data)
        except APIError as exc:
            yield _sse(
                "error", {"code": exc.code, "message": exc.message}
            )
        except Exception as exc:
            try:
                translated = _translate(exc)
            except Exception:
                translated = APIError(
                    500, "internal_error", "Internal server error."
                )
            yield _sse(
                "error",
                {"code": translated.code, "message": translated.message},
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/runs")
def list_research_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    runs, total = _service(request).list_runs(limit=limit, offset=offset)
    return {"runs": runs, "total": total}


@router.get("/runs/{run_id}")
def get_research_run(
    run_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return {"run": _service(request).get_run(run_id)}
    except ResearchRunNotFoundError as exc:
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
