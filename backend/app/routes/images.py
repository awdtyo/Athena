"""Ephemeral raw-body image upload endpoint (Phase 4)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from backend.app.auth import get_current_session
from backend.app.errors import APIError
from backend.app.images import (
    ImageError,
    image_payload,
    validate_image_bytes,
    vision_hint,
)

router = APIRouter(prefix="/images", tags=["images"])


async def _read_bounded_body(request: Request, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > max_bytes:
            raise ImageError(
                "image_too_large",
                f"Image must be {max_bytes} bytes or smaller.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("", status_code=201)
async def upload_image(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    settings = request.app.state.settings
    max_bytes = int(settings.image_max_bytes)
    declared = request.headers.get("content-type")
    if declared:
        declared = declared.split(";", 1)[0].strip().lower() or None
    try:
        data = await _read_bounded_body(request, max_bytes)
        mime_type = await run_in_threadpool(
            lambda: validate_image_bytes(
                data,
                declared_mime=declared,
                max_bytes=max_bytes,
            )
        )
    except ImageError as exc:
        status_code = 413 if exc.code == "image_too_large" else 422
        raise APIError(status_code, exc.code, exc.message) from exc
    store = getattr(request.app.state, "images", None)
    if store is None:
        raise APIError(503, "image_store_unavailable", "Image upload is unavailable.")
    item = store.put(data=data, mime_type=mime_type)
    router_obj = getattr(request.app.state, "model_router", None)
    vision_available = False
    hint: str | None = None
    if router_obj is not None and hasattr(router_obj, "vision_availability"):
        vision_available, _model_key, hint = router_obj.vision_availability()
    if not vision_available and not hint:
        hint = vision_hint()
    payload: dict[str, Any] = {
        "image": image_payload(item),
        "vision_available": bool(vision_available),
    }
    if not vision_available:
        payload["vision_hint"] = hint
    return payload
