"""Protected model registry, routing, health and custom provider endpoints."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.app.auth import get_current_session
from backend.app.custom_provider import (
    CUSTOM_MODEL_KEY,
    CUSTOM_PROVIDER_ID,
    CustomConnection,
    CustomModel,
    CustomProviderConfig,
    CustomProviderError,
    CustomProviderRecord,
    CustomProviderStoreError,
    config_from_record,
    custom_provider_public_payload,
    fetch_openai_models,
    generate_connection_id,
    generate_model_key,
    normalize_api_key,
    normalize_base_url,
    normalize_connection_name,
    normalize_label,
    normalize_model_id,
    normalize_timeout_seconds,
)
from backend.app.errors import APIError
from backend.app.schemas import (
    CustomProviderConnectionCreateRequest,
    CustomProviderConnectionUpdateRequest,
    CustomProviderFetchModelsRequest,
    CustomProviderModelUpdateRequest,
    CustomProviderModelsAddRequest,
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
    config: CustomProviderConfig,
    base_url: str,
    api_key: str | None,
    connection_id: str | None = None,
) -> str:
    if api_key is not None:
        return api_key
    if connection_id is not None:
        connection = config.connection(connection_id)
        if connection is not None and connection.base_url == base_url:
            return connection.api_key
    for connection in config.connections:
        if connection.base_url == base_url:
            return connection.api_key
    raise CustomProviderError(
        "api_key_required",
        "Enter an API key for this connection. A saved key is only reused for the same base URL.",
    )


def _commit_config(
    request: Request,
    config: CustomProviderConfig,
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
        if config.is_empty:
            store.delete()
        else:
            store.save(config)
        model_router.apply_custom_provider_config(config)
    except CustomProviderStoreError as exc:
        raise APIError(
            500, "custom_provider_storage_error", exc.public_message
        ) from exc
    request.app.state.model_registry = model_router.registry
    request.app.state.providers = model_router.providers
    return custom_provider_public_payload(None if config.is_empty else config)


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


@router.post("/custom-provider/connections")
def create_custom_provider_connection(
    payload: CustomProviderConnectionCreateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    try:
        if len(config.connections) >= 100:
            raise CustomProviderError(
                "connection_limit_reached",
                "Too many custom connections are configured.",
            )
        base_url = normalize_base_url(payload.base_url)
        api_key = normalize_api_key(payload.api_key, required=True)
        assert api_key is not None
        name = normalize_connection_name(payload.name, base_url=base_url)
        now = utc_now_iso()
        connection = CustomConnection(
            id=generate_connection_id(
                {item.id for item in config.connections}
            ),
            name=name,
            base_url=base_url,
            api_key=api_key,
            created_at=now,
            updated_at=now,
        )
        updated = CustomProviderConfig(
            connections=(*config.connections, connection),
            models=config.models,
        )
        public = _commit_config(request, updated)
    except CustomProviderError as exc:
        raise _api_error(exc) from exc
    logger.info(
        "custom_provider_connection_created",
        extra={"fields": {"connection_id": connection.id}},
    )
    return {"custom_provider": public}


@router.put("/custom-provider/connections/{connection_id}")
def update_custom_provider_connection(
    connection_id: str,
    payload: CustomProviderConnectionUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    connection = config.connection(connection_id)
    if connection is None:
        raise APIError(
            404, "custom_connection_not_found", "Custom connection not found."
        )
    try:
        base_url = (
            normalize_base_url(payload.base_url)
            if payload.base_url is not None
            else connection.base_url
        )
        new_key = normalize_api_key(payload.api_key, required=False)
        api_key = new_key if new_key is not None else connection.api_key
        name = (
            normalize_connection_name(payload.name, base_url=base_url)
            if payload.name is not None
            else connection.name
        )
        updated_connection = CustomConnection(
            id=connection.id,
            name=name,
            base_url=base_url,
            api_key=api_key,
            created_at=connection.created_at,
            updated_at=utc_now_iso(),
        )
        updated = CustomProviderConfig(
            connections=tuple(
                updated_connection if item.id == connection.id else item
                for item in config.connections
            ),
            models=config.models,
        )
        public = _commit_config(request, updated)
    except CustomProviderError as exc:
        raise _api_error(exc) from exc
    logger.info(
        "custom_provider_connection_updated",
        extra={
            "fields": {
                "connection_id": connection_id,
                "key_replaced": new_key is not None,
            }
        },
    )
    return {"custom_provider": public}


@router.delete("/custom-provider/connections/{connection_id}")
def remove_custom_provider_connection(
    connection_id: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    if config.connection(connection_id) is None:
        raise APIError(
            404, "custom_connection_not_found", "Custom connection not found."
        )
    updated = CustomProviderConfig(
        connections=tuple(
            item for item in config.connections if item.id != connection_id
        ),
        models=tuple(
            model
            for model in config.models
            if model.connection_id != connection_id
        ),
    )
    public = _commit_config(request, updated)
    logger.info(
        "custom_provider_connection_removed",
        extra={"fields": {"connection_id": connection_id}},
    )
    return {"custom_provider": public}


@router.post("/custom-provider/connections/{connection_id}/models")
def add_custom_provider_models(
    connection_id: str,
    payload: CustomProviderModelsAddRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    connection = config.connection(connection_id)
    if connection is None:
        raise APIError(
            404, "custom_connection_not_found", "Custom connection not found."
        )
    try:
        timeout_seconds = normalize_timeout_seconds(payload.timeout_seconds)
        existing_routes = {
            (model.connection_id, model.model_id) for model in config.models
        }
        existing_keys = {model.key for model in config.models}
        new_models: list[CustomModel] = []
        for raw_model_id in payload.model_ids:
            model_id = normalize_model_id(raw_model_id)
            route = (connection_id, model_id)
            if route in existing_routes:
                raise CustomProviderError(
                    "model_already_configured",
                    f"Model {model_id} is already configured on this connection.",
                )
            if len(config.models) + len(new_models) >= 500:
                raise CustomProviderError(
                    "model_limit_reached",
                    "Too many custom models are configured.",
                )
            now = utc_now_iso()
            key = generate_model_key(existing_keys)
            existing_keys.add(key)
            existing_routes.add(route)
            new_models.append(
                CustomModel(
                    key=key,
                    connection_id=connection_id,
                    model_id=model_id,
                    label=normalize_label(None, model_id=model_id),
                    timeout_seconds=timeout_seconds,
                    supports_tool_calling=payload.supports_tool_calling,
                    created_at=now,
                    updated_at=now,
                )
            )
        updated = CustomProviderConfig(
            connections=config.connections,
            models=(*config.models, *new_models),
        )
        public = _commit_config(request, updated)
    except CustomProviderError as exc:
        raise _api_error(exc) from exc
    logger.info(
        "custom_provider_models_added",
        extra={
            "fields": {
                "connection_id": connection_id,
                "model_count": len(new_models),
            }
        },
    )
    return {"custom_provider": public}


@router.put("/custom-provider/models/{model_key}")
def update_custom_provider_model(
    model_key: str,
    payload: CustomProviderModelUpdateRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    model = config.model(model_key)
    if model is None:
        raise APIError(
            404, "custom_model_not_found", "Custom model not found."
        )
    try:
        label = (
            normalize_label(payload.label, model_id=model.model_id)
            if payload.label is not None
            else model.label
        )
        timeout_seconds = (
            normalize_timeout_seconds(payload.timeout_seconds)
            if payload.timeout_seconds is not None
            else model.timeout_seconds
        )
        supports_tool_calling = (
            payload.supports_tool_calling
            if payload.supports_tool_calling is not None
            else model.supports_tool_calling
        )
        updated_model = CustomModel(
            key=model.key,
            connection_id=model.connection_id,
            model_id=model.model_id,
            label=label,
            timeout_seconds=timeout_seconds,
            supports_tool_calling=supports_tool_calling,
            created_at=model.created_at,
            updated_at=utc_now_iso(),
        )
        updated = CustomProviderConfig(
            connections=config.connections,
            models=tuple(
                updated_model if item.key == model.key else item
                for item in config.models
            ),
        )
        public = _commit_config(request, updated)
    except CustomProviderError as exc:
        raise _api_error(exc) from exc
    logger.info(
        "custom_provider_model_updated",
        extra={
            "fields": {
                "model_key": model.key,
                "tool_calling": updated_model.supports_tool_calling,
            }
        },
    )
    return {"custom_provider": public}


@router.delete("/custom-provider/models/{model_key}")
def remove_custom_provider_model(
    model_key: str,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    if config.model(model_key) is None:
        raise APIError(
            404, "custom_model_not_found", "Custom model not found."
        )
    updated = CustomProviderConfig(
        connections=config.connections,
        models=tuple(item for item in config.models if item.key != model_key),
    )
    public = _commit_config(request, updated)
    logger.info(
        "custom_provider_model_removed",
        extra={"fields": {"model_key": model_key}},
    )
    return {"custom_provider": public}


@router.put("/custom-provider")
def save_custom_provider(
    payload: CustomProviderSaveRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    """Legacy single-model upsert kept for older clients."""
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    try:
        base_url = normalize_base_url(payload.base_url)
        model_id = normalize_model_id(payload.model_id)
        label = normalize_label(payload.label, model_id=model_id)
        timeout_seconds = normalize_timeout_seconds(payload.timeout_seconds)
        new_key = normalize_api_key(payload.api_key, required=False)
        existing_connection = config.connection(CUSTOM_PROVIDER_ID)
        if existing_connection is None:
            if new_key is None:
                raise CustomProviderError(
                    "api_key_required",
                    "Enter an API key for this provider.",
                )
            now = utc_now_iso()
            connection = CustomConnection(
                id=(
                    CUSTOM_PROVIDER_ID
                    if config.connection(CUSTOM_PROVIDER_ID) is None
                    else generate_connection_id(
                        {item.id for item in config.connections}
                    )
                ),
                name=normalize_connection_name(None, base_url=base_url),
                base_url=base_url,
                api_key=new_key,
                created_at=now,
                updated_at=now,
            )
        else:
            if existing_connection.base_url == base_url:
                api_key = (
                    new_key if new_key is not None else existing_connection.api_key
                )
            else:
                if new_key is None:
                    raise CustomProviderError(
                        "api_key_required",
                        "Enter an API key for this provider. A saved key is only reused for the same base URL.",
                    )
                api_key = new_key
            connection = CustomConnection(
                id=existing_connection.id,
                name=existing_connection.name,
                base_url=base_url,
                api_key=api_key,
                created_at=existing_connection.created_at,
                updated_at=utc_now_iso(),
            )
        existing_model = config.model(CUSTOM_MODEL_KEY)
        if existing_model is not None and existing_model.connection_id == connection.id:
            model = CustomModel(
                key=CUSTOM_MODEL_KEY,
                connection_id=connection.id,
                model_id=model_id,
                label=label,
                timeout_seconds=timeout_seconds,
                supports_tool_calling=payload.supports_tool_calling,
                created_at=existing_model.created_at,
                updated_at=utc_now_iso(),
            )
            models = tuple(
                model if item.key == CUSTOM_MODEL_KEY else item
                for item in config.models
            )
        else:
            model = CustomModel(
                key=(
                    CUSTOM_MODEL_KEY
                    if config.model(CUSTOM_MODEL_KEY) is None
                    else generate_model_key({item.key for item in config.models})
                ),
                connection_id=connection.id,
                model_id=model_id,
                label=label,
                timeout_seconds=timeout_seconds,
                supports_tool_calling=payload.supports_tool_calling,
                created_at=utc_now_iso(),
                updated_at=utc_now_iso(),
            )
            models = (*config.models, model)
        updated = CustomProviderConfig(
            connections=tuple(
                connection if item.id == connection.id else item
                for item in config.connections
            )
            if existing_connection is not None
            else (*config.connections, connection),
            models=models,
        )
        public = _commit_config(request, updated)
    except CustomProviderError as exc:
        raise _api_error(exc) from exc
    record = CustomProviderRecord(
        base_url=connection.base_url,
        model_id=model.model_id,
        label=model.label,
        api_key=connection.api_key,
        timeout_seconds=model.timeout_seconds,
        supports_tool_calling=model.supports_tool_calling,
        updated_at=model.updated_at,
        key=model.key,
        connection_id=connection.id,
        connection_name=connection.name,
    )
    logger.info(
        "custom_provider_saved",
        extra={
            "fields": {
                "provider": "custom-openai",
                "model_key": model.key,
                "tool_calling": record.supports_tool_calling,
            }
        },
    )
    return {"custom_provider": public}


@router.delete("/custom-provider")
def remove_custom_provider(
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    public = _commit_config(request, CustomProviderConfig())
    return {"custom_provider": public}


@router.post("/custom-provider/fetch-models")
async def fetch_custom_provider_models(
    payload: CustomProviderFetchModelsRequest,
    request: Request,
    _session: dict[str, Any] = Depends(get_current_session),
) -> dict[str, Any]:
    store = request.app.state.custom_provider_store
    config = store.load() or CustomProviderConfig()
    try:
        base_url = normalize_base_url(payload.base_url)
        api_key = _stored_key_for_url(
            config,
            base_url,
            normalize_api_key(payload.api_key, required=False),
            payload.connection_id,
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
