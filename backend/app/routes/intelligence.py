"""Protected model registry, routing and health endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from backend.app.auth import get_current_session
from backend.app.schemas import ModeUpdateRequest, TaskRouteUpdateRequest

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


@router.get("")
def get_intelligence(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    model_router = request.app.state.model_router
    return model_router.intelligence_payload()


@router.put("/mode")
def update_mode(
    payload: ModeUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    model_router = request.app.state.model_router
    mode = model_router.set_mode(payload.mode, payload.manual_model_key)
    return {"mode": mode}


@router.put("/tasks/{task_category}")
def update_task_route(
    task_category: str,
    payload: TaskRouteUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    model_router = request.app.state.model_router
    task_route = model_router.update_task_route(
        task_category, payload.model_keys
    )
    return {"task_route": task_route}


@router.post("/models/{model_key}/test")
async def test_model(
    model_key: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    model_router = request.app.state.model_router
    return await model_router.test_model(model_key)
