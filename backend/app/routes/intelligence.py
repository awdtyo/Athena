"""Protected model registry, routing, health and custom provider endpoints."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session
from backend.app.custom_provider import (
    CustomProviderError,
    CustomProviderRecord,
    CustomProviderStoreError,
    custom_provider_public_payload,
    fetch_openai_models,
    normalize_api_key,
    normalize_base_url,
    normalize_label,
    normalize_model_id,
    normalize_timeout_seconds,
)
from backend.app.errors import APIError
from backend.app.schemas import (
    CustomProviderFetchModelsRequest,
    CustomProviderSaveRequest,
    ModeUpdateRequest,
    TaskRouteUpdateRequest,
)
from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


def _api_error(exc: CustomProviderError) -> APIError:
    return APIError(exc.status_code, exc.code, exc.message)


def _stored_key_for_url(
    store: Any, base_url: str, api_key: str | None
) -> str:
    if api_key is not None:
        return api_key
    stored = store.load()
    if stored is not None and stored.base_url == base_url:
        return stored.api_key
    raise CustomProviderError(
        "api_key_required",
        "Enter an API key for this provider. A saved key is only reused for the same base URL.",
    )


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


@router.get("/custom-provider")
def get_custom_provider(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    return {"custom_provider": custom_provider_public_payload(store.load())}


@router.put("/custom-provider")
def save_custom_provider(
    payload: CustomProviderSaveRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    model_router = request.app.state.model_router
    if model_router.registry is None:
        raise APIError(
            503,
            "model_registry_invalid",
            "The model registry is unavailable or invalid.",
        )
    try:
        base_url = normalize_base_url(payload.base_url)
        model_id = normalize_model_id(payload.model_id)
        label = normalize_label(payload.label, model_id=model_id)
        timeout_seconds = normalize_timeout_seconds(payload.timeout_seconds)
        api_key = _stored_key_for_url(
            store,
            base_url,
            normalize_api_key(payload.api_key, required=False),
        )
        record = CustomProviderRecord(
            base_url=base_url,
            model_id=model_id,
            label=label,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            supports_tool_calling=payload.supports_tool_calling,
            updated_at=utc_now_iso(),
        )
        store.save(record)
        model_router.apply_custom_provider(record)
    except CustomProviderError as exc:
        raise _api_error(exc) from exc
    except CustomProviderStoreError as exc:
        raise APIError(
            500, "custom_provider_storage_error", exc.public_message
        ) from exc
    request.app.state.model_registry = model_router.registry
    request.app.state.providers = model_router.providers
    logger.info(
        "custom_provider_saved",
        extra={
            "fields": {
                "provider": "custom-openai",
                "model_key": "custom-openai",
                "tool_calling": record.supports_tool_calling,
            }
        },
    )
    return {"custom_provider": custom_provider_public_payload(record)}


@router.delete("/custom-provider")
def remove_custom_provider(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    model_router = request.app.state.model_router
    try:
        store.delete()
        model_router.remove_custom_provider()
    except CustomProviderStoreError as exc:
        raise APIError(
            500, "custom_provider_storage_error", exc.public_message
        ) from exc
    request.app.state.model_registry = model_router.registry
    request.app.state.providers = model_router.providers
    return {"custom_provider": custom_provider_public_payload(None)}


@router.post("/custom-provider/fetch-models")
async def fetch_custom_provider_models(
    payload: CustomProviderFetchModelsRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    try:
        base_url = normalize_base_url(payload.base_url)
        api_key = _stored_key_for_url(
            store,
            base_url,
            normalize_api_key(payload.api_key, required=False),
        )
        models = await fetch_openai_models(
            base_url,
            api_key,
            transport=getattr(
                request.app.state, "custom_provider_transport", None
            ),
        )
    except CustomProviderError as exc:
        raise _api_error(exc) from exc
    logger.info(
        "custom_provider_models_fetched",
        extra={"fields": {"model_count": len(models)}},
    )
    return {"models": models}
