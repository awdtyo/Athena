"""Deterministic model routing, bounded fallback helpers and health reporting."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

from backend.app.config import Settings
from backend.app.custom_provider import (
    CUSTOM_CREDENTIAL,
    CUSTOM_MODEL_KEY,
    CUSTOM_PROVIDER_ID,
    CustomConnection,
    CustomModel,
    CustomProviderConfig,
    CustomProviderRecord,
    config_from_record,
)
from backend.app.errors import APIError
from backend.app.logging_config import register_secret
from backend.app.routing_repository import RoutingRepository
from backend.llm.base import (
    LLMProvider,
    ProviderError,
    ProviderTimeoutError,
)
from backend.llm.openai_compatible import OpenAICompatibleProvider
from backend.llm.registry import (
    TASK_CATEGORIES,
    ModelDefinition,
    ModelRegistry,
    ProviderDefinition,
)

logger = logging.getLogger("athena")


@dataclass(frozen=True)
class RouteTarget:
    model_key: str
    model: ModelDefinition
    provider_def: ProviderDefinition
    provider: LLMProvider


@dataclass(frozen=True)
class RoutePlan:
    mode: str
    task_category: str
    targets: tuple[RouteTarget, ...]
    route_reason: str | None = None


@dataclass(frozen=True)
class FailureInfo:
    code: str
    message: str
    retryable: bool
    internal: bool = False


def required_capabilities(
    task_category: str, *, requires_vision: bool = False
) -> set[str]:
    required = {"text", "streaming"}
    if task_category == "tool_action_planning":
        required.add("tool_calling")
    if requires_vision:
        required.add("vision")
    return required


def classify_failure(exc: Exception) -> FailureInfo:
    if isinstance(exc, TimeoutError):
        return FailureInfo(
            "provider_timeout", ProviderTimeoutError.public_message, True
        )
    if isinstance(exc, ProviderError):
        return FailureInfo(
            str(getattr(exc, "code", "provider_error")),
            str(
                getattr(
                    exc, "public_message", "The provider request failed."
                )
            ),
            bool(getattr(exc, "retryable", False)),
        )
    return FailureInfo("internal_error", "Internal server error.", False, True)


def provider_error_status(code: str) -> int:
    if code == "internal_error":
        return 500
    if code == "provider_not_configured":
        return 503
    if code == "provider_timeout":
        return 504
    if code == "provider_request_too_large":
        return 413
    if code == "provider_model_unavailable":
        return 503
    if code in {"provider_rate_limited", "provider_unavailable"}:
        return 503
    return 502


def availability_message(reason: str | None) -> str:
    if reason == "cooldown":
        return "Selected model is cooling down after a recent failure."
    if reason == "model_disabled":
        return "Selected model is disabled."
    if reason == "provider_disabled":
        return "Selected model provider is disabled."
    if reason == "missing_credentials":
        return "Selected model provider is not configured."
    if reason == "task_not_supported":
        return "Selected model does not support this task category."
    if reason == "missing_capability":
        return "Selected model lacks required capabilities for this task."
    return "Selected model is unavailable."


class ModelRouter:
    """Coordinates registry eligibility, overrides, health and model tests."""

    def __init__(
        self,
        settings: Settings,
        registry: ModelRegistry | None,
        providers: dict[str, LLMProvider],
        routing_repo: RoutingRepository,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.providers = dict(providers)
        self.routing_repo = routing_repo
        self.custom_provider_transport: httpx.AsyncBaseTransport | None = None

    @staticmethod
    def _custom_warnings(base_url: str) -> list[str]:
        warnings = [
            "Custom provider models are opt-in only and are never used by automatic fallback unless you select them or add them to a task route.",
            "The custom endpoint's data handling and retention policy are unknown. Send personal data only if you trust this provider.",
        ]
        if base_url.lower().startswith("http://"):
            warnings.insert(
                0,
                "This custom endpoint uses unencrypted HTTP. Use HTTPS unless it is a trusted local endpoint.",
            )
        return warnings

    def _clear_existing_custom_definitions(self) -> list[str]:
        registry = self.registry
        if registry is None:
            return []
        provider_ids = {
            provider_def.id
            for provider_def in registry.providers.values()
            if provider_def.credential == CUSTOM_CREDENTIAL
            or provider_def.id == CUSTOM_PROVIDER_ID
            or provider_def.id.startswith(f"{CUSTOM_PROVIDER_ID}-")
        }
        old_keys = [
            model.key
            for model in registry.models
            if model.provider in provider_ids
        ]
        for provider_id in provider_ids:
            registry.remove_provider(provider_id)
        for key in old_keys:
            self.providers.pop(key, None)
        return old_keys

    def _cleanup_removed_model_references(
        self, removed_keys: list[str]
    ) -> None:
        if not removed_keys:
            return
        removed_set = set(removed_keys)
        mode_record = self.routing_repo.get_mode()
        if (
            mode_record.get("mode") == "manual"
            and mode_record.get("manual_model_key") in removed_set
        ):
            self.routing_repo.set_mode("auto", None)
        for category in TASK_CATEGORIES:
            custom = self.routing_repo.get_task_route(category)
            if custom is None:
                continue
            retained = [
                key for key in custom if key not in removed_set
            ]
            if retained != list(custom):
                self.routing_repo.set_task_route(category, retained)
        self.routing_repo.clear_conversation_overrides(removed_keys)

    def _apply_custom_model(
        self,
        registry: Any,
        connection: CustomConnection,
        model: CustomModel,
    ) -> ModelDefinition:
        warnings = self._custom_warnings(connection.base_url)
        provider_def = ProviderDefinition(
            id=connection.id,
            label=connection.name,
            adapter="openai_compatible",
            base_url=connection.base_url,
            credential=CUSTOM_CREDENTIAL,
            enabled=True,
            data_policy="Unknown; review the custom provider's own data policy.",
            warnings=tuple(warnings),
        )
        capabilities = ["text", "streaming"]
        if model.supports_tool_calling:
            capabilities.append("tool_calling")
        model_def = ModelDefinition(
            key=model.key,
            provider=connection.id,
            model_id=model.model_id,
            label=model.label,
            description="User-configured OpenAI-compatible model.",
            enabled=True,
            billing="custom",
            priority=0,
            timeout_seconds=model.timeout_seconds,
            capabilities=tuple(capabilities),
            tasks=TASK_CATEGORIES,
            warnings=tuple(warnings),
            auto_eligible=False,
        )
        provider = OpenAICompatibleProvider(
            name=connection.id,
            api_key=connection.api_key,
            model=model.model_id,
            base_url=connection.base_url,
            timeout_seconds=model.timeout_seconds,
            connect_timeout_seconds=self.settings.llm_connect_timeout_seconds,
            max_output_tokens=self.settings.llm_max_output_tokens,
            temperature=self.settings.llm_temperature,
            transport=self.custom_provider_transport,
        )
        registry.replace_provider_model(provider_def, model_def)
        self.providers[model.key] = provider
        return model_def

    def apply_custom_provider_config(
        self, config: CustomProviderConfig
    ) -> list[ModelDefinition]:
        """Synchronize all configured custom endpoints with the registry."""
        registry = self._require_registry()
        old_keys = self._clear_existing_custom_definitions()
        new_keys: set[str] = set()
        applied: list[ModelDefinition] = []
        connections_by_id = {
            connection.id: connection for connection in config.connections
        }
        for connection in config.connections:
            register_secret(connection.api_key)
        for model in config.models:
            connection = connections_by_id.get(model.connection_id)
            if connection is None:
                continue
            applied.append(
                self._apply_custom_model(registry, connection, model)
            )
            new_keys.add(model.key)
        removed_keys = [key for key in old_keys if key not in new_keys]
        self._cleanup_removed_model_references(removed_keys)
        logger.info(
            "custom_provider_applied",
            extra={
                "fields": {
                    "provider": CUSTOM_PROVIDER_ID,
                    "connection_count": len(config.connections),
                    "model_count": len(applied),
                }
            },
        )
        return applied

    def apply_custom_provider(
        self, record: CustomProviderRecord
    ) -> ModelDefinition:
        """Add or replace a single legacy custom provider record."""
        config = config_from_record(record)
        applied = self.apply_custom_provider_config(config)
        model_key = record.key or CUSTOM_MODEL_KEY
        model = self.registry.get_model(model_key) if self.registry else None
        if model is not None:
            return model
        if applied:
            return applied[0]
        raise APIError(
            503,
            "model_registry_invalid",
            "The model registry is unavailable or invalid.",
        )

    def remove_custom_provider(self) -> list[str]:
        """Remove all in-memory custom providers and clean explicit references."""
        removed_keys = self._clear_existing_custom_definitions()
        if not removed_keys:
            removed_keys = [CUSTOM_MODEL_KEY]
        self._cleanup_removed_model_references(removed_keys)
        logger.info(
            "custom_provider_removed",
            extra={"fields": {"provider": CUSTOM_PROVIDER_ID}},
        )
        return removed_keys

    def _require_registry(self) -> ModelRegistry:
        if self.registry is None:
            raise APIError(
                503,
                "model_registry_invalid",
                "The model registry is unavailable or invalid.",
            )
        return self.registry

    def _provider_def(
        self, registry: ModelRegistry, model: ModelDefinition
    ) -> ProviderDefinition | None:
        return registry.providers.get(model.provider)

    def _model_configured(self, model: ModelDefinition) -> bool:
        provider = self.providers.get(model.key)
        return bool(provider is not None and provider.is_configured)

    def _provider_configured(self, provider_def: ProviderDefinition) -> bool:
        registry = self.registry
        if registry is None:
            return False
        for model in registry.models:
            if model.provider == provider_def.id:
                if self._model_configured(model):
                    return True
        if not any(
            model.provider == provider_def.id for model in registry.models
        ):
            return (
                self.settings.credential_value(provider_def.credential)
                is not None
            )
        return False

    @staticmethod
    def _parse_time(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed

    def _cooldown_active(self, model_key: str) -> bool:
        health = self.routing_repo.get_health(model_key)
        if not health:
            return False
        until = self._parse_time(health.get("cooldown_until"))
        return bool(until is not None and until > datetime.now(timezone.utc))

    def availability(
        self,
        model_key: str,
        *,
        task_category: str | None = None,
        check_cooldown: bool = True,
        requires_vision: bool = False,
    ) -> tuple[bool, str | None]:
        registry = self._require_registry()
        model = registry.get_model(model_key)
        if model is None:
            return False, "model_not_found"
        if not model.enabled:
            return False, "model_disabled"
        provider_def = self._provider_def(registry, model)
        if provider_def is None or not provider_def.enabled:
            return False, "provider_disabled"
        provider = self.providers.get(model.key)
        if provider is None or not provider.is_configured:
            return False, "missing_credentials"
        if check_cooldown and self._cooldown_active(model.key):
            return False, "cooldown"
        if task_category is not None:
            if task_category not in model.tasks:
                return False, "task_not_supported"
            if not required_capabilities(
                task_category, requires_vision=requires_vision
            ) <= set(model.capabilities):
                return False, "missing_capability"
        elif requires_vision and "vision" not in model.capabilities:
            return False, "missing_capability"
        return True, None

    def vision_availability(self) -> tuple[bool, str | None, str | None]:
        """Return whether any enabled, configured model declares vision."""
        from backend.app.images import vision_hint

        registry = self.registry
        if registry is None:
            return False, None, vision_hint()
        for model in registry.models:
            if "vision" not in model.capabilities:
                continue
            available, _reason = self.availability(model.key)
            if available:
                return True, model.key, None
        return False, None, vision_hint()

    def _validate_explicit_model(
        self,
        model_key: str,
        *,
        task_category: str | None = None,
        check_cooldown: bool = True,
        requires_vision: bool = False,
    ) -> ModelDefinition:
        registry = self._require_registry()
        key = model_key.strip() if isinstance(model_key, str) else ""
        if not key:
            raise APIError(
                422, "invalid_model_selection", "Unknown model selection."
            )
        model = registry.get_model(key)
        if model is None:
            raise APIError(
                422, "invalid_model_selection", "Unknown model selection."
            )
        available, reason = self.availability(
            key,
            task_category=task_category,
            check_cooldown=check_cooldown,
            requires_vision=requires_vision,
        )
        if not available:
            raise APIError(
                409, "model_unavailable", availability_message(reason)
            )
        return model

    def _make_target(
        self, registry: ModelRegistry, model: ModelDefinition
    ) -> RouteTarget:
        provider_def = registry.providers[model.provider]
        provider = self.providers.get(model.key)
        if provider is None:
            raise APIError(
                503,
                "model_unavailable",
                "No eligible model is available for this task.",
            )
        return RouteTarget(
            model_key=model.key,
            model=model,
            provider_def=provider_def,
            provider=provider,
        )

    def _explicit_plan(
        self,
        model: ModelDefinition,
        *,
        route_mode: str,
        task_category: str,
        route_reason: str | None = None,
    ) -> RoutePlan:
        registry = self._require_registry()
        return RoutePlan(
            mode=route_mode,
            task_category=task_category,
            targets=(self._make_target(registry, model),),
            route_reason=route_reason,
        )

    def plan_request(
        self,
        *,
        task_category: str,
        temporary_model_key: str | None,
        conversation_override_key: str | None,
        route_reason: str | None = None,
        requires_vision: bool = False,
    ) -> RoutePlan:
        registry = self._require_registry()
        if task_category not in TASK_CATEGORIES:
            raise APIError(
                422, "invalid_task_category", "Unknown task category."
            )

        if temporary_model_key is not None:
            model = self._validate_explicit_model(
                temporary_model_key,
                task_category=task_category,
                requires_vision=requires_vision,
            )
            return self._explicit_plan(
                model,
                route_mode="temporary_override",
                task_category=task_category,
                route_reason=route_reason,
            )
        if conversation_override_key is not None:
            model = self._validate_explicit_model(
                conversation_override_key,
                task_category=task_category,
                requires_vision=requires_vision,
            )
            return self._explicit_plan(
                model,
                route_mode="conversation_override",
                task_category=task_category,
                route_reason=route_reason,
            )

        mode_record = self.routing_repo.get_mode()
        if mode_record["mode"] == "manual":
            manual_key = mode_record.get("manual_model_key")
            if not manual_key:
                raise APIError(
                    409,
                    "model_unavailable",
                    "No manual model is configured.",
                )
            model = self._validate_explicit_model(
                str(manual_key),
                task_category=task_category,
                requires_vision=requires_vision,
            )
            return self._explicit_plan(
                model,
                route_mode="manual",
                task_category=task_category,
                route_reason=route_reason,
            )

        custom_keys = self.routing_repo.get_task_route(task_category)
        if custom_keys is not None:
            ordered_keys = list(custom_keys)
        else:
            ordered_keys = [
                model.key
                for model in registry.default_task_order(task_category)
            ]

        models_in_order: list[ModelDefinition] = []
        for key in ordered_keys:
            model = registry.get_model(key)
            if model is not None:
                models_in_order.append(model)

        enabled_candidates: list[ModelDefinition] = []
        configured_candidates: list[ModelDefinition] = []
        for model in models_in_order:
            provider_def = self._provider_def(registry, model)
            if (
                model.enabled
                and provider_def is not None
                and provider_def.enabled
            ):
                enabled_candidates.append(model)
                if self._model_configured(model):
                    configured_candidates.append(model)
        if not enabled_candidates:
            raise APIError(
                503,
                "model_unavailable",
                "No enabled model is available for this task.",
            )
        if not configured_candidates:
            raise APIError(
                503,
                "provider_not_configured",
                "No LLM provider is configured.",
            )

        targets: list[RouteTarget] = []
        for model in models_in_order:
            available, _ = self.availability(
                model.key,
                task_category=task_category,
                requires_vision=requires_vision,
            )
            if available:
                targets.append(self._make_target(registry, model))
        if not targets:
            raise APIError(
                503,
                "model_unavailable",
                "No eligible model is available for this task.",
            )
        return RoutePlan(
            mode="auto",
            task_category=task_category,
            targets=tuple(targets),
            route_reason=route_reason,
        )

    def record_target_success(
        self, target: RouteTarget, latency_ms: int
    ) -> None:
        self.routing_repo.record_success(target.model_key, int(latency_ms))

    def record_target_failure(
        self,
        target: RouteTarget,
        info: FailureInfo,
        *,
        stream: bool,
    ) -> None:
        if info.internal:
            logger.error(
                "provider_unexpected_error",
                extra={
                    "fields": {
                        "provider": target.provider_def.id,
                        "model": target.model.model_id,
                        "model_key": target.model_key,
                        "stream": stream,
                    }
                },
            )
            return
        cooldown = (
            self.settings.routing_cooldown_seconds
            if info.retryable
            and info.code
            not in {
                "provider_request_too_large",
                "provider_empty_response",
            }
            else None
        )
        self.routing_repo.record_failure(
            target.model_key, info.code, cooldown
        )
        logger.warning(
            "provider_request_failed",
            extra={
                "fields": {
                    "provider": target.provider_def.id,
                    "model": target.model.model_id,
                    "model_key": target.model_key,
                    "error_code": info.code,
                    "stream": stream,
                }
            },
        )

    def health_payload(self, model_key: str) -> dict[str, Any]:
        health = self.routing_repo.get_health(model_key)
        status = "unknown"
        cooldown_until: str | None = None
        if health:
            active_cooldown = self._cooldown_active(model_key)
            if active_cooldown:
                status = "cooldown"
                cooldown_until = health.get("cooldown_until")
            elif health.get("last_result") == "success":
                status = "healthy"
            elif health.get("last_result") == "error":
                status = "degraded"
        return {
            "model_key": model_key,
            "status": status,
            "quota": "unknown",
            "last_result": health.get("last_result") if health else None,
            "last_latency_ms": (
                health.get("last_latency_ms") if health else None
            ),
            "last_success_at": (
                health.get("last_success_at") if health else None
            ),
            "last_failure_at": (
                health.get("last_failure_at") if health else None
            ),
            "last_error_code": (
                health.get("last_error_code") if health else None
            ),
            "consecutive_failures": (
                int(health.get("consecutive_failures") or 0)
                if health
                else 0
            ),
            "cooldown_until": cooldown_until,
        }

    @staticmethod
    def _combined_warnings(
        model: ModelDefinition, provider_def: ProviderDefinition
    ) -> list[str]:
        warnings: list[str] = []
        for item in (*model.warnings, *provider_def.warnings):
            if item not in warnings:
                warnings.append(item)
        return warnings

    def mode_payload(self) -> dict[str, Any]:
        return self.routing_repo.get_mode()

    def set_mode(
        self, mode: str, manual_model_key: str | None
    ) -> dict[str, Any]:
        self._require_registry()
        if mode == "manual":
            if manual_model_key is None or not manual_model_key.strip():
                raise APIError(
                    422,
                    "invalid_model_selection",
                    "A manual model must be selected.",
                )
            model = self._validate_explicit_model(manual_model_key)
            return self.routing_repo.set_mode("manual", model.key)
        if mode == "auto":
            return self.routing_repo.set_mode("auto", None)
        raise APIError(422, "invalid_mode", "Unknown routing mode.")

    def task_route_payload(self, task_category: str) -> dict[str, Any]:
        registry = self._require_registry()
        custom = self.routing_repo.get_task_route(task_category)
        if custom is not None:
            model_keys = list(custom)
        else:
            model_keys = [
                model.key
                for model in registry.default_task_order(task_category)
            ]
        available_model_keys: list[str] = []
        for key in model_keys:
            available, _ = self.availability(
                key, task_category=task_category
            )
            if available and self.health_payload(key)["status"] == "healthy":
                available_model_keys.append(key)
        return {
            "task_category": task_category,
            "model_keys": model_keys,
            "custom_model_keys": custom,
            "available_model_keys": available_model_keys,
        }

    def update_task_route(
        self, task_category: str, model_keys: list[str]
    ) -> dict[str, Any]:
        registry = self._require_registry()
        if task_category not in TASK_CATEGORIES:
            raise APIError(
                404, "task_category_not_found", "Task category not found."
            )
        if model_keys:
            cleaned: list[str] = []
            for raw_key in model_keys:
                key = raw_key.strip() if isinstance(raw_key, str) else ""
                if not key:
                    raise APIError(
                        422,
                        "invalid_task_route",
                        "Task route contains an invalid model key.",
                    )
                model = registry.get_model(key)
                if model is None or task_category not in model.tasks:
                    raise APIError(
                        422,
                        "invalid_task_route",
                        "Task route contains an unknown or unsupported model.",
                    )
                if key in cleaned:
                    raise APIError(
                        422,
                        "invalid_task_route",
                        "Task route contains duplicate model keys.",
                    )
                cleaned.append(key)
            self.routing_repo.set_task_route(task_category, cleaned)
        else:
            self.routing_repo.set_task_route(task_category, [])
        return self.task_route_payload(task_category)

    def intelligence_payload(self) -> dict[str, Any]:
        registry = self._require_registry()
        providers_payload: list[dict[str, Any]] = []
        for provider_def in registry.providers.values():
            providers_payload.append(
                {
                    "id": provider_def.id,
                    "label": provider_def.label,
                    "adapter": provider_def.adapter,
                    "base_url": provider_def.base_url,
                    "enabled": provider_def.enabled,
                    "configured": self._provider_configured(provider_def),
                    "data_policy": provider_def.data_policy,
                    "warnings": list(provider_def.warnings),
                }
            )

        models_payload: list[dict[str, Any]] = []
        for model in registry.models:
            provider_def = registry.providers[model.provider]
            available, reason = self.availability(model.key)
            models_payload.append(
                {
                    "key": model.key,
                    "provider": model.provider,
                    "model_id": model.model_id,
                    "label": model.label,
                    "description": model.description,
                    "enabled": model.enabled,
                    "billing": model.billing,
                    "priority": model.priority,
                    "timeout_seconds": model.timeout_seconds,
                    "capabilities": list(model.capabilities),
                    "tasks": list(model.tasks),
                    "warnings": self._combined_warnings(model, provider_def),
                    "configured": self._model_configured(model),
                    "available": available,
                    "availability_reason": reason,
                    "health": self.health_payload(model.key),
                }
            )

        task_routes = {
            category: self.task_route_payload(category)
            for category in TASK_CATEGORIES
        }
        return {
            "registry": {
                "version": registry.version,
                "providers": providers_payload,
                "models": models_payload,
            },
            "mode": self.mode_payload(),
            "task_categories": list(TASK_CATEGORIES),
            "task_routes": task_routes,
            "routing": {
                "max_attempts": self.settings.routing_max_attempts,
                "cooldown_seconds": self.settings.routing_cooldown_seconds,
                "quota": "unknown",
            },
        }

    def ready_status(self) -> dict[str, Any]:
        registry = self.registry
        if registry is None:
            return {
                "configured": False,
                "provider": self.settings.llm_provider,
                "model": self.settings.llm_model,
                "reason": "invalid_model_registry",
            }
        ordered = sorted(
            registry.models, key=lambda model: (-model.priority, model.key)
        )
        for model in ordered:
            provider_def = registry.providers.get(model.provider)
            if (
                model.enabled
                and provider_def is not None
                and provider_def.enabled
                and self._model_configured(model)
            ):
                return {
                    "configured": True,
                    "provider": provider_def.id,
                    "model": model.model_id,
                    "reason": None,
                }
        for model in ordered:
            provider_def = registry.providers.get(model.provider)
            if (
                model.enabled
                and provider_def is not None
                and provider_def.enabled
            ):
                return {
                    "configured": False,
                    "provider": provider_def.id,
                    "model": model.model_id,
                    "reason": "missing_provider_credentials",
                }
        return {
            "configured": False,
            "provider": self.settings.llm_provider,
            "model": self.settings.llm_model,
            "reason": "no_enabled_model",
        }

    async def test_model(self, model_key: str) -> dict[str, Any]:
        registry = self._require_registry()
        key = model_key.strip() if isinstance(model_key, str) else ""
        model = registry.get_model(key) if key else None
        if model is None:
            raise APIError(404, "model_not_found", "Model not found.")
        available, reason = self.availability(key, check_cooldown=False)
        if not available:
            raise APIError(
                409, "model_unavailable", availability_message(reason)
            )
        target = self._make_target(registry, model)
        started = time.perf_counter()
        chunks: list[str] = []
        try:
            async with asyncio.timeout(model.timeout_seconds):
                async for delta in target.provider.stream_chat(
                    [
                        {
                            "role": "user",
                            "content": "Reply with the single word OK.",
                        }
                    ],
                    max_output_tokens=min(
                        16, self.settings.llm_max_output_tokens
                    ),
                    temperature=0.0,
                ):
                    chunks.append(delta)
        except Exception as exc:
            latency_ms = round((time.perf_counter() - started) * 1000)
            info = classify_failure(exc)
            self.record_target_failure(target, info, stream=False)
            return {
                "model_key": key,
                "ok": False,
                "code": info.code,
                "message": info.message,
                "latency_ms": latency_ms,
                "sample": "",
                "quota": "unknown",
                "health": self.health_payload(key),
            }
        latency_ms = round((time.perf_counter() - started) * 1000)
        self.routing_repo.record_success(key, latency_ms)
        sample = "".join(chunks).strip()[:200]
        return {
            "model_key": key,
            "ok": True,
            "code": None,
            "message": "Model test succeeded.",
            "latency_ms": latency_ms,
            "sample": sample,
            "quota": "unknown",
            "health": self.health_payload(key),
        }
