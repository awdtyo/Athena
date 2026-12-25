"""Tool catalog, free-tool execution and exact-argument approval endpoints."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import ToolApprovalRequest, ToolExecuteRequest
from backend.app.tools import ToolApprovalExpiredError, ToolError


class TrustRuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: str = Field(min_length=1, max_length=120)

router = APIRouter(prefix="/tools", tags=["tools"])
logger = logging.getLogger("athena")


def _service(request: Request) -> Any:
    return request.app.state.tools


def _turns(request: Request) -> Any:
    return request.app.state.conversation_turns


def _translate(exc: ToolError) -> APIError:
    return APIError(exc.status_code, exc.code, exc.public_message)


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _sse_response(iterator: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(
        iterator,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _linked_call(request: Request, approval_id: str) -> dict[str, Any] | None:
    repository = getattr(request.app.state, "chat_tool_calls", None)
    if repository is None:
        return None
    try:
        return repository.get_by_approval_id(approval_id)
    except Exception:
        return None


async def _with_continuation(
    turns: Any, ctx: Any, base: dict[str, Any]
) -> dict[str, Any]:
    result = dict(base)
    try:
        result["continuation"] = await turns.complete_turn(ctx)
    except APIError as exc:
        result["continuation_error"] = {
            "code": exc.code,
            "message": exc.message,
        }
    except Exception:
        logger.error(
            "approval_continuation_failed",
            extra={"fields": {"error_code": "continuation_failed"}},
        )
        result["continuation_error"] = {
            "code": "internal_error",
            "message": "The follow-up reply could not be generated.",
        }
    return result


def _approval_stream_events(
    request: Request,
    *,
    ctx: Any,
    linked: dict[str, Any] | None,
    status: str,
    summary: str,
) -> AsyncIterator[str]:
    turns = _turns(request)

    async def event_stream() -> AsyncIterator[str]:
        if linked is not None:
            yield _sse(
                "tool_finished",
                {
                    "conversation_id": linked["conversation_id"],
                    "assistant_message_id": linked["assistant_message_id"],
                    "tool_call_id": linked["id"],
                    "tool_name": linked["tool_name"],
                    "status": status,
                    "summary": summary,
                    "error_code": None,
                },
            )
        async for event_name, data in turns.stream_turn(ctx):
            yield _sse(event_name, data)

    return event_stream()


@router.get("")
def list_tools(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return _service(request).catalog()


@router.get("/policy")
def get_tool_policy(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    settings = request.app.state.settings
    policy = request.app.state.tool_policy
    payload = policy.public_dict(
        chat_tools_enabled=settings.chat_tools_enabled,
        voice_chat_tools_enabled=settings.voice_chat_tools_enabled,
        timezone=settings.timezone,
    )
    service = _service(request)
    payload["trusted_tools"] = service.trusted_tools()
    payload["trust_offers"] = service.trust_offers()
    payload["trust_threshold"] = service.trust_threshold
    return payload


@router.post("/trust")
def add_trust_rule(
    payload: TrustRuleRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).add_trust_rule(payload.tool_name)
    except ToolError as exc:
        raise _translate(exc) from exc


@router.delete("/trust/{tool_name}")
def remove_trust_rule(
    tool_name: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).remove_trust_rule(tool_name)
    except ToolError as exc:
        raise _translate(exc) from exc


@router.post("/execute")
async def execute_tool(
    payload: ToolExecuteRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return await _service(request).execute_free(
            payload.tool_name, payload.arguments
        )
    except ToolError as exc:
        raise _translate(exc) from exc


@router.get("/approvals")
def list_approvals(
    request: Request,
    status: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100000),
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).list_approvals(
            status=status, limit=limit, offset=offset
        )
    except ToolError as exc:
        raise _translate(exc) from exc


@router.post("/approvals", status_code=201)
def request_approval(
    payload: ToolApprovalRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).request_approval(
            payload.tool_name, payload.arguments
        )
    except ToolError as exc:
        raise _translate(exc) from exc


@router.get("/approvals/{approval_id}")
def get_approval(
    approval_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).get_approval(approval_id)
    except ToolError as exc:
        raise _translate(exc) from exc


@router.post("/approvals/{approval_id}/approve")
def approve_tool(
    approval_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).approve(approval_id)
    except ToolError as exc:
        raise _translate(exc) from exc


def _background_jobs(request: Request) -> Any:
    return getattr(request.app.state, "background_jobs", None)


@router.post("/approvals/{approval_id}/reject")
async def reject_tool(
    approval_id: str,
    request: Request,
    stream: bool = Query(default=False),
    _session: dict[str, Any] = Depends(get_current_session),
) -> Any:
    turns = _turns(request)
    manager = _background_jobs(request)
    linked_job = (
        manager.find_by_approval(approval_id) if manager is not None else None
    )
    if linked_job is not None:
        service = _service(request)
        try:
            rejection = service.reject(approval_id)
        except ToolError as exc:
            raise _translate(exc) from exc
        job = manager.handle_approval_rejected(
            linked_job["id"], approval_id
        )
        return {
            "approval": rejection.get("approval"),
            "background_job": (
                manager.get_for_conversation(
                    linked_job["id"], linked_job["conversation_id"]
                )
                if job is None
                else job
            ),
        }
    try:
        rejection, ctx = await turns.reject_approval_and_prepare_continuation(
            approval_id
        )
    except ToolError as exc:
        raise _translate(exc) from exc
    if ctx is None:
        return rejection
    linked = _linked_call(request, approval_id)
    if stream:
        return _sse_response(
            _approval_stream_events(
                request,
                ctx=ctx,
                linked=linked,
                status="rejected",
                summary="Rejected by user.",
            )
        )
    return await _with_continuation(turns, ctx, rejection)


@router.post("/approvals/{approval_id}/execute")
async def execute_approved_tool(
    approval_id: str,
    request: Request,
    stream: bool = Query(default=False),
    _session: dict[str, Any] = Depends(get_current_session),
) -> Any:
    turns = _turns(request)
    manager = _background_jobs(request)
    linked_job = (
        manager.find_by_approval(approval_id) if manager is not None else None
    )
    if linked_job is not None:
        service = _service(request)
        try:
            approval = service.get_approval(approval_id)
        except ToolError as exc:
            raise _translate(exc) from exc
        record = (approval.get("approval") or {}) if approval else {}
        status = record.get("status")
        if status == "expired":
            raise _translate(ToolApprovalExpiredError())
        if status == "executed" or record.get("executed_at"):
            raise APIError(
                409,
                "tool_approval_already_used",
                "This approval request has already been executed.",
            )
        if status == "pending":
            raise APIError(
                409,
                "tool_approval_required",
                "This approval request has not been approved yet.",
            )
        if status != "approved":
            raise APIError(
                409,
                "tool_approval_invalid_state",
                "This approval request cannot be executed.",
            )
        if linked_job["status"] != "waiting_approval":
            if linked_job["status"] == "failed":
                raise APIError(
                    409,
                    "tool_approval_expired",
                    "This approval request has expired.",
                )
            raise APIError(
                409,
                "tool_approval_invalid_state",
                "This background task is not waiting for approval.",
            )
        job = manager.resume_from_approval(linked_job["id"], approval_id)
        if job is None:
            current = manager.find_by_approval(approval_id) or linked_job
            raise APIError(
                409,
                "tool_approval_invalid_state",
                "This background task is not waiting for approval.",
            )
        return {
            "approval": record,
            "background_job": job,
        }
    try:
        execution, ctx = await turns.execute_approval_and_prepare_continuation(
            approval_id
        )
    except ToolError as exc:
        raise _translate(exc) from exc
    if ctx is None:
        return execution
    linked = _linked_call(request, approval_id)
    if stream:
        return _sse_response(
            _approval_stream_events(
                request,
                ctx=ctx,
                linked=linked,
                status="completed",
                summary="Tool executed successfully.",
            )
        )
    return await _with_continuation(turns, ctx, execution)
