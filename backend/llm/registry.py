"""Validated non-secret model registry loaded from YAML."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from backend.app.config import PROVIDER_CREDENTIAL_FIELDS, Settings
from backend.llm.base import LLMProvider
from backend.llm.openai_compatible import OpenAICompatibleProvider

TASK_CATEGORIES: tuple[str, ...] = (
    "everyday_conversation",
    "reasoning",
    "coding",
    "research_analysis",
    "research_planning",
    "summarization",
    "tool_action_planning",
)
ALLOWED_CAPABILITIES = frozenset({"text", "streaming", "tool_calling", "vision"})
ALLOWED_REQUEST_PARAMS: dict[str, set[str]] = {
    "reasoning_effort": {"low", "medium", "high"},
}
_MODEL_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")


class ModelRegistryError(ValueError):
    """Raised when the model registry is missing or invalid."""


@dataclass(frozen=True)
class ProviderDefinition:
    id: str
    label: str
    adapter: str
    base_url: str
    credential: str
    enabled: bool
    data_policy: str
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class ModelDefinition:
    key: str
    provider: str
    model_id: str
    label: str
    description: str
    enabled: bool
    billing: str
    priority: int
    timeout_seconds: float
    capabilities: tuple[str, ...]
    tasks: tuple[str, ...]
    warnings: tuple[str, ...]
    auto_eligible: bool = True
    max_input_tokens: int | None = None
    max_output_tokens_research: int | None = None
    request_params: dict[str, Any] = field(default_factory=dict)


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ModelRegistryError(f"{label} must be a mapping.")
    return value


def _require_string(value: Any, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ModelRegistryError(f"{label} must be a string.")
    cleaned = value.strip()
    if not cleaned and not allow_empty:
        raise ModelRegistryError(f"{label} must not be empty.")
    return cleaned


def _require_bool(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise ModelRegistryError(f"{label} must be a boolean.")
    return value


def _string_list(value: Any, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ModelRegistryError(f"{label} must be a list of non-empty strings.")
    return tuple(item.strip() for item in value)


def _validate_base_url(value: str, label: str) -> str:
    cleaned = value.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ModelRegistryError(f"{label} must be an HTTPS URL.")
    if parsed.username or parsed.password:
        raise ModelRegistryError(f"{label} must not embed credentials.")
    if parsed.query or parsed.fragment:
        raise ModelRegistryError(f"{label} must not include query or fragment.")
    return cleaned


class ModelRegistry:
    """Validated providers and models with deterministic ordering helpers."""

    def __init__(
        self,
        *,
        version: int,
        providers: dict[str, ProviderDefinition],
        models: tuple[ModelDefinition, ...] | list[ModelDefinition],
    ) -> None:
        self.version = version
        self.providers = dict(providers)
        self.models = tuple(models)

    @classmethod
    def load(cls, path: Path | str) -> ModelRegistry:
        config_path = Path(path)
        try:
            raw_text = config_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ModelRegistryError("Model registry file could not be read.") from exc
        try:
            data = yaml.safe_load(raw_text)
        except yaml.YAMLError as exc:
            raise ModelRegistryError("Model registry YAML is malformed.") from exc
        root = _require_mapping(data, "Model registry")
        version = root.get("version")
        if version != 1:
            raise ModelRegistryError("Model registry version must be 1.")

        raw_providers = _require_mapping(root.get("providers"), "providers")
        if not raw_providers:
            raise ModelRegistryError("providers must not be empty.")
        providers: dict[str, ProviderDefinition] = {}
        for provider_id, raw_provider in raw_providers.items():
            if not isinstance(provider_id, str) or not _MODEL_KEY_RE.fullmatch(
                provider_id
            ):
                raise ModelRegistryError("Invalid provider id.")
            entry = _require_mapping(raw_provider, f"provider {provider_id}")
            label = _require_string(entry.get("label"), "provider label")
            adapter = _require_string(entry.get("adapter"), "provider adapter")
            if adapter != "openai_compatible":
                raise ModelRegistryError("Unsupported provider adapter.")
            base_url = _validate_base_url(
                _require_string(entry.get("base_url"), "provider base_url"),
                "provider base_url",
            )
            credential = _require_string(
                entry.get("credential"), "provider credential"
            )
            if credential not in PROVIDER_CREDENTIAL_FIELDS:
                raise ModelRegistryError(
                    "Provider credential is not in the allowlist."
                )
            enabled = _require_bool(entry.get("enabled"), "provider enabled")
            data_policy = _require_string(
                entry.get("data_policy"), "provider data_policy"
            )
            warnings = _string_list(entry.get("warnings", []), "provider warnings")
            providers[provider_id] = ProviderDefinition(
                id=provider_id,
                label=label,
                adapter=adapter,
                base_url=base_url,
                credential=credential,
                enabled=enabled,
                data_policy=data_policy,
                warnings=warnings,
            )

        raw_models = root.get("models")
        if not isinstance(raw_models, list) or not raw_models:
            raise ModelRegistryError("models must be a non-empty list.")
        models: list[ModelDefinition] = []
        seen_keys: set[str] = set()
        seen_routes: set[tuple[str, str]] = set()
        for raw_model in raw_models:
            entry = _require_mapping(raw_model, "model")
            key = _require_string(entry.get("key"), "model key")
            if not _MODEL_KEY_RE.fullmatch(key):
                raise ModelRegistryError("Invalid model key.")
            if key in seen_keys:
                raise ModelRegistryError("Duplicate model key.")
            seen_keys.add(key)
            provider_id = _require_string(entry.get("provider"), "model provider")
            if provider_id not in providers:
                raise ModelRegistryError("Model references an unknown provider.")
            model_id = _require_string(entry.get("model_id"), "model_id")
            if any(char.isspace() for char in model_id):
                raise ModelRegistryError("model_id must not contain whitespace.")
            route = (provider_id, model_id)
            if route in seen_routes:
                raise ModelRegistryError("Duplicate provider/model pair.")
            seen_routes.add(route)
            label = _require_string(entry.get("label"), "model label")
            description = _require_string(
                entry.get("description"), "model description"
            )
            enabled = _require_bool(entry.get("enabled"), "model enabled")
            billing = _require_string(entry.get("billing"), "model billing")
            if billing != "free":
                raise ModelRegistryError("Only free billing models are allowed.")
            priority = entry.get("priority")
            if isinstance(priority, bool) or not isinstance(priority, int):
                raise ModelRegistryError("Model priority must be an integer.")
            timeout_seconds = entry.get("timeout_seconds")
            if (
                isinstance(timeout_seconds, bool)
                or not isinstance(timeout_seconds, (int, float))
                or timeout_seconds <= 0
                or timeout_seconds > 600
            ):
                raise ModelRegistryError(
                    "Model timeout_seconds must be between 0 and 600."
                )
            capabilities = _string_list(
                entry.get("capabilities"), "model capabilities"
            )
            if not capabilities or not set(capabilities) <= ALLOWED_CAPABILITIES:
                raise ModelRegistryError("Model capabilities are invalid.")
            tasks = _string_list(entry.get("tasks"), "model tasks")
            if not tasks or not set(tasks) <= set(TASK_CATEGORIES):
                raise ModelRegistryError("Model tasks are invalid.")
            warnings = _string_list(entry.get("warnings", []), "model warnings")
            max_input_tokens = entry.get("max_input_tokens")
            if max_input_tokens is not None:
                if (
                    isinstance(max_input_tokens, bool)
                    or not isinstance(max_input_tokens, int)
                    or max_input_tokens < 256
                    or max_input_tokens > 2_000_000
                ):
                    raise ModelRegistryError(
                        "Model max_input_tokens must be between 256 and 2000000."
                    )
            max_output_tokens_research = entry.get("max_output_tokens_research")
            if max_output_tokens_research is not None:
                if (
                    isinstance(max_output_tokens_research, bool)
                    or not isinstance(max_output_tokens_research, int)
                    or max_output_tokens_research < 64
                    or max_output_tokens_research > 32768
                ):
                    raise ModelRegistryError(
                        "Model max_output_tokens_research must be between 64 and 32768."
                    )
            raw_request_params = entry.get("request_params", {})
            if not isinstance(raw_request_params, dict):
                raise ModelRegistryError("Model request_params must be a mapping.")
            request_params: dict[str, Any] = {}
            for param_name, param_value in raw_request_params.items():
                if param_name not in ALLOWED_REQUEST_PARAMS:
                    raise ModelRegistryError(
                        "Model request_params contains an unsupported parameter."
                    )
                if (
                    not isinstance(param_value, str)
                    or param_value not in ALLOWED_REQUEST_PARAMS[param_name]
                ):
                    raise ModelRegistryError(
                        "Model request_params contains an invalid value."
                    )
                request_params[param_name] = param_value
            models.append(
                ModelDefinition(
                    key=key,
                    provider=provider_id,
                    model_id=model_id,
                    label=label,
                    description=description,
                    enabled=enabled,
                    billing=billing,
                    priority=priority,
                    timeout_seconds=float(timeout_seconds),
                    capabilities=capabilities,
                    tasks=tasks,
                    warnings=warnings,
                    max_input_tokens=max_input_tokens,
                    max_output_tokens_research=max_output_tokens_research,
                    request_params=request_params,
                )
            )

        return cls(version=version, providers=providers, models=models)

    @classmethod
    def for_single_provider(
        cls, provider: LLMProvider, *, timeout_seconds: float
    ) -> ModelRegistry:
        """Build a minimal in-memory registry for an injected legacy provider."""
        provider_id = getattr(provider, "name", "provider") or "provider"
        if not _MODEL_KEY_RE.fullmatch(provider_id):
            provider_id = "provider"
        model_id = getattr(provider, "model", "model") or "model"
        key = provider_id
        provider_def = ProviderDefinition(
            id=provider_id,
            label=provider_id,
            adapter="openai_compatible",
            base_url="https://example.invalid/v1",
            credential="groq_api_key",
            enabled=True,
            data_policy="Injected test provider.",
            warnings=(),
        )
        model_def = ModelDefinition(
            key=key,
            provider=provider_id,
            model_id=model_id,
            label=model_id,
            description="Injected provider model.",
            enabled=True,
            billing="free",
            priority=10,
            timeout_seconds=float(timeout_seconds),
            capabilities=("text", "streaming", "tool_calling"),
            tasks=TASK_CATEGORIES,
            warnings=(),
        )
        return cls(
            version=1,
            providers={provider_id: provider_def},
            models=(model_def,),
        )

    def get_model(self, model_key: str) -> ModelDefinition | None:
        for model in self.models:
            if model.key == model_key:
                return model
        return None

    def default_task_order(self, task_category: str) -> list[ModelDefinition]:
        matches = [
            model
            for model in self.models
            if model.auto_eligible and task_category in model.tasks
        ]
        matches.sort(key=lambda model: (-model.priority, model.key))
        return matches

    def replace_provider_model(
        self, provider_def: ProviderDefinition, model_def: ModelDefinition
    ) -> None:
        """Replace or append one in-memory model, keeping sibling models."""
        self.providers[provider_def.id] = provider_def
        retained = [
            model for model in self.models if model.key != model_def.key
        ]
        self.models = tuple([*retained, model_def])

    def remove_model(self, model_key: str) -> list[str]:
        """Remove a single in-memory model, dropping its provider if unused."""
        target = self.get_model(model_key)
        if target is None:
            return []
        self.models = tuple(
            model for model in self.models if model.key != model_key
        )
        if not any(model.provider == target.provider for model in self.models):
            self.providers.pop(target.provider, None)
        return [model_key]

    def remove_provider(self, provider_id: str) -> list[str]:
        """Remove all in-memory models for a provider; return removed keys."""
        removed = [
            model.key for model in self.models if model.provider == provider_id
        ]
        self.providers.pop(provider_id, None)
        self.models = tuple(
            model for model in self.models if model.provider != provider_id
        )
        return removed

    def remove_provider_model(
        self, provider_id: str, model_key: str
    ) -> list[str]:
        """Remove an in-memory provider and its model; return removed keys."""
        removed = [
            model.key
            for model in self.models
            if model.key == model_key or model.provider == provider_id
        ]
        self.providers.pop(provider_id, None)
        self.models = tuple(
            model
            for model in self.models
            if model.key != model_key and model.provider != provider_id
        )
        return removed

    def build_providers(self, settings: Settings) -> dict[str, LLMProvider]:
        providers: dict[str, LLMProvider] = {}
        for model in self.models:
            provider_def = self.providers[model.provider]
            providers[model.key] = OpenAICompatibleProvider(
                name=provider_def.id,
                api_key=settings.credential_value(provider_def.credential),
                model=model.model_id,
                base_url=provider_def.base_url,
                timeout_seconds=model.timeout_seconds,
                connect_timeout_seconds=settings.llm_connect_timeout_seconds,
                max_output_tokens=settings.llm_max_output_tokens,
                temperature=settings.llm_temperature,
                request_params=model.request_params,
            )
        return providers
