"""Authenticated read-only system monitoring and disabled restart guard."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.schemas import SystemRestartRequest

router = APIRouter(prefix="/system", tags=["system"])
logger = logging.getLogger("athena")


@router.get("/status")
def system_status(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    return request.app.state.system.status()


@router.post("/restart")
def system_restart(
    payload: SystemRestartRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    settings = request.app.state.settings
    if payload.service.strip() != settings.service_name:
        raise APIError(
            403,
            "service_not_allowed",
            "Only the configured ATHENA service may be targeted.",
        )
    if payload.confirm is not True:
        raise APIError(
            409,
            "confirmation_required",
            "Explicit confirmation is required for a service restart.",
        )
    logger.info(
        "system_restart_denied",
        extra={
            "fields": {
                "service": settings.service_name,
                "reason": "restart_disabled",
            }
        },
    )
    raise APIError(
        403,
        "restart_disabled",
        "Service restart is disabled. Run the documented SSH command manually.",
    )
