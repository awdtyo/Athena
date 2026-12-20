"""Tool catalog, free-tool execution and exact-argument approval endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import ToolApprovalRequest, ToolExecuteRequest
from backend.app.tools import ToolError

router = APIRouter(prefix="/tools", tags=["tools"])


def _service(request: Request) -> Any:
    return request.app.state.tools


def _translate(exc: ToolError) -> APIError:
    return APIError(exc.status_code, exc.code, exc.public_message)


@router.get("")
def list_tools(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return _service(request).catalog()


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


@router.post("/approvals/{approval_id}/reject")
def reject_tool(
    approval_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return _service(request).reject(approval_id)
    except ToolError as exc:
        raise _translate(exc) from exc


@router.post("/approvals/{approval_id}/execute")
async def execute_approved_tool(
    approval_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    try:
        return await _service(request).execute_approved(approval_id)
    except ToolError as exc:
        raise _translate(exc) from exc
