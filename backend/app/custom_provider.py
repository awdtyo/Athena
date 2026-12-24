"""Protected storage and validation for user-configured OpenAI-compatible endpoints.

API keys live only in a gitignored JSON file with owner-only permissions. They
are never stored in SQLite, returned from HTTP endpoints, or included in logs.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from backend.app.time_utils import utc_now_iso

logger = logging.getLogger("athena")

CUSTOM_PROVIDER_ID = "custom-openai"
CUSTOM_MODEL_KEY = "custom-openai"
CUSTOM_CREDENTIAL = "custom_provider_api_key"
_MAX_BASE_URL_CHARS = 2048
_MAX_MODEL_ID_CHARS = 200
_MAX_LABEL_CHARS = 120
_MAX_NAME_CHARS = 120
_MAX_API_KEY_CHARS = 4096
_MAX_MODELS_RESPONSE_BYTES = 512 * 1024
_MAX_LISTED_MODELS = 250
_MAX_CONNECTIONS = 100
_MAX_MODELS = 500
_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")


class CustomProviderError(Exception):
    """A safe, user-facing error for custom provider operations."""

    def __init__(self, code: str, message: str, status_code: int = 422) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class CustomProviderStoreError(Exception):
    """Raised when the protected custom provider file cannot be written."""

    def __init__(
        self, message: str = "The custom provider settings could not be saved."
    ) -> None:
        self.public_message = message
        super().__init__(message)


def _has_control_chars(value: str) -> bool:
    return any(ord(char) < 32 or ord(char) == 127 for char in value)


def normalize_base_url(value: Any) -> str:
    if not isinstance(value, str):
        raise CustomProviderError(
            "invalid_base_url", "Enter a valid http(s) base URL."
        )
    cleaned = value.strip().rstrip("/")
    if not cleaned or len(cleaned) > _MAX_BASE_URL_CHARS:
        raise CustomProviderError(
            "invalid_base_url", "Enter a valid http(s) base URL."
        )
    if _has_control_chars(cleaned) or any(char.isspace() for char in cleaned):
        raise CustomProviderError(
            "invalid_base_url", "The base URL must not contain whitespace."
        )
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise CustomProviderError(
            "invalid_base_url", "Enter a valid http(s) base URL."
        )
    if parsed.username or parsed.password:
        raise CustomProviderError(
            "invalid_base_url", "The base URL must not contain credentials."
        )
    if parsed.query or parsed.fragment:
        raise CustomProviderError(
            "invalid_base_url", "The base URL must not contain a query or fragment."
        )
    if not parsed.hostname:
        raise CustomProviderError(
            "invalid_base_url", "Enter a valid http(s) base URL."
        )
    try:
        parsed.port
    except ValueError as exc:
        raise CustomProviderError(
            "invalid_base_url", "The base URL contains an invalid port."
        ) from exc
    return cleaned


def normalize_model_id(value: Any) -> str:
    if not isinstance(value, str):
        raise CustomProviderError(
            "invalid_model_id", "Enter a model ID provided by your endpoint."
        )
    cleaned = value.strip()
    if (
        not cleaned
        or len(cleaned) > _MAX_MODEL_ID_CHARS
        or any(char.isspace() for char in cleaned)
        or _has_control_chars(cleaned)
    ):
        raise CustomProviderError(
            "invalid_model_id",
            "Model ID must be a single non-empty value without whitespace.",
        )
    return cleaned


def normalize_label(value: Any, *, model_id: str) -> str:
    if value is None:
        return model_id
    if not isinstance(value, str):
        raise CustomProviderError("invalid_label", "Label must be text.")
    cleaned = value.strip()
    if not cleaned:
        return model_id
    if len(cleaned) > _MAX_LABEL_CHARS or _has_control_chars(cleaned):
        raise CustomProviderError(
            "invalid_label", "Label must not contain control characters."
        )
    return cleaned


def normalize_connection_name(value: Any, *, base_url: str) -> str:
    if value is None:
        hostname = urlparse(base_url).hostname or "Custom connection"
        return hostname[: _MAX_NAME_CHARS]
    if not isinstance(value, str):
        raise CustomProviderError("invalid_name", "Connection name must be text.")
    cleaned = value.strip()
    if not cleaned:
        hostname = urlparse(base_url).hostname or "Custom connection"
        return hostname[: _MAX_NAME_CHARS]
    if len(cleaned) > _MAX_NAME_CHARS or _has_control_chars(cleaned):
        raise CustomProviderError(
            "invalid_name",
            "Connection name must not contain control characters.",
        )
    return cleaned


def normalize_api_key(value: Any, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise CustomProviderError(
                "api_key_required", "Enter an API key for this connection."
            )
        return None
    if not isinstance(value, str):
        raise CustomProviderError("invalid_api_key", "Enter a valid API key.")
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise CustomProviderError(
                "api_key_required", "Enter an API key for this connection."
            )
        return None
    if len(cleaned) > _MAX_API_KEY_CHARS or _has_control_chars(cleaned):
        raise CustomProviderError(
            "invalid_api_key", "The API key contains unsupported characters."
        )
    return cleaned


def normalize_timeout_seconds(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CustomProviderError(
            "invalid_timeout", "Timeout must be between 1 and 600 seconds."
        )
    timeout = float(value)
    if timeout < 1 or timeout > 600:
        raise CustomProviderError(
            "invalid_timeout", "Timeout must be between 1 and 600 seconds."
        )
    return timeout


def _timestamp(value: Any) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return utc_now_iso()


@dataclass(frozen=True)
class CustomConnection:
    id: str
    name: str
    base_url: str
    api_key: str
    created_at: str
    updated_at: str

    def __repr__(self) -> str:
        return (
            "CustomConnection("
            f"id={self.id!r}, name={self.name!r}, "
            f"base_url={self.base_url!r}, "
            f"created_at={self.created_at!r}, updated_at={self.updated_at!r})"
        )


@dataclass(frozen=True)
class CustomModel:
    key: str
    connection_id: str
    model_id: str
    label: str
    timeout_seconds: float
    supports_tool_calling: bool
    created_at: str
    updated_at: str

    def __repr__(self) -> str:
        return (
            "CustomModel("
            f"key={self.key!r}, connection_id={self.connection_id!r}, "
            f"model_id={self.model_id!r}, label={self.label!r}, "
            f"timeout_seconds={self.timeout_seconds!r}, "
            f"supports_tool_calling={self.supports_tool_calling!r}, "
            f"created_at={self.created_at!r}, updated_at={self.updated_at!r})"
        )


@dataclass(frozen=True)
class CustomProviderConfig:
    connections: tuple[CustomConnection, ...] = ()
    models: tuple[CustomModel, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.connections and not self.models

    def connection(self, connection_id: str) -> CustomConnection | None:
        for connection in self.connections:
            if connection.id == connection_id:
                return connection
        return None

    def model(self, model_key: str) -> CustomModel | None:
        for model in self.models:
            if model.key == model_key:
                return model
        return None

    def connection_for_model(
        self, model: CustomModel
    ) -> CustomConnection | None:
        return self.connection(model.connection_id)


@dataclass(frozen=True)
class CustomProviderRecord:
    """Legacy single-model projection kept for compatibility."""

    base_url: str
    model_id: str
    label: str
    api_key: str
    timeout_seconds: float
    supports_tool_calling: bool
    updated_at: str
    key: str = CUSTOM_MODEL_KEY
    connection_id: str = CUSTOM_PROVIDER_ID
    connection_name: str | None = None

    def __repr__(self) -> str:
        return (
            "CustomProviderRecord("
            f"base_url={self.base_url!r}, model_id={self.model_id!r}, "
            f"label={self.label!r}, timeout_seconds={self.timeout_seconds!r}, "
            f"supports_tool_calling={self.supports_tool_calling!r}, "
            f"updated_at={self.updated_at!r}, key={self.key!r}, "
            f"connection_id={self.connection_id!r})"
        )


def config_from_record(record: CustomProviderRecord) -> CustomProviderConfig:
    connection_id = record.connection_id or CUSTOM_PROVIDER_ID
    connection = CustomConnection(
        id=connection_id,
        name=normalize_connection_name(
            record.connection_name, base_url=record.base_url
        ),
        base_url=record.base_url,
        api_key=record.api_key,
        created_at=record.updated_at,
        updated_at=record.updated_at,
    )
    model = CustomModel(
        key=record.key or CUSTOM_MODEL_KEY,
        connection_id=connection_id,
        model_id=record.model_id,
        label=record.label,
        timeout_seconds=record.timeout_seconds,
        supports_tool_calling=record.supports_tool_calling,
        created_at=record.updated_at,
        updated_at=record.updated_at,
    )
    return CustomProviderConfig(connections=(connection,), models=(model,))


def record_from_config(
    config: CustomProviderConfig, model: CustomModel
) -> CustomProviderRecord | None:
    connection = config.connection_for_model(model)
    if connection is None:
        return None
    return CustomProviderRecord(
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


def generate_connection_id(existing: set[str]) -> str:
    for _ in range(20):
        candidate = f"custom-openai-{secrets.token_hex(4)}"
        if candidate not in existing and _KEY_RE.fullmatch(candidate):
            return candidate
    raise CustomProviderError(
        "connection_limit_reached",
        "Could not allocate a new connection identifier.",
        500,
    )


def generate_model_key(existing: set[str]) -> str:
    for _ in range(20):
        candidate = f"custom-{secrets.token_hex(5)}"
        if candidate not in existing and _KEY_RE.fullmatch(candidate):
            return candidate
    raise CustomProviderError(
        "model_limit_reached",
        "Could not allocate a new model key.",
        500,
    )


class CustomProviderStore:
    """Read/write the gitignored custom provider credential file safely."""

    VERSION = 2
    LEGACY_VERSION = 1

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _prepare_parent(self) -> None:
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass

    def _load_legacy(self, payload: dict[str, Any]) -> CustomProviderConfig | None:
        try:
            base_url = normalize_base_url(payload.get("base_url"))
            model_id = normalize_model_id(payload.get("model_id"))
            label = normalize_label(payload.get("label"), model_id=model_id)
            api_key = normalize_api_key(payload.get("api_key"), required=True)
            timeout_seconds = normalize_timeout_seconds(
                payload.get("timeout_seconds", 30.0)
            )
        except CustomProviderError:
            logger.error("custom_provider_store_invalid_record")
            return None
        supports_tool_calling = payload.get("supports_tool_calling", False)
        if not isinstance(supports_tool_calling, bool):
            logger.error("custom_provider_store_invalid_record")
            return None
        updated_at = _timestamp(payload.get("updated_at"))
        assert api_key is not None
        record = CustomProviderRecord(
            base_url=base_url,
            model_id=model_id,
            label=label,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            supports_tool_calling=supports_tool_calling,
            updated_at=updated_at,
            key=CUSTOM_MODEL_KEY,
            connection_id=CUSTOM_PROVIDER_ID,
            connection_name=normalize_connection_name(None, base_url=base_url),
        )
        return config_from_record(record)

    def _load_v2(self, payload: dict[str, Any]) -> CustomProviderConfig | None:
        raw_connections = payload.get("connections")
        raw_models = payload.get("models")
        if not isinstance(raw_connections, list) or not isinstance(
            raw_models, list
        ):
            logger.error("custom_provider_store_invalid_shape")
            return None
        if len(raw_connections) > _MAX_CONNECTIONS or len(raw_models) > _MAX_MODELS:
            logger.error("custom_provider_store_invalid_record")
            return None
        connections: list[CustomConnection] = []
        connection_ids: set[str] = set()
        for item in raw_connections:
            if not isinstance(item, dict):
                logger.error("custom_provider_store_invalid_record")
                return None
            connection_id = item.get("id")
            if (
                not isinstance(connection_id, str)
                or not _KEY_RE.fullmatch(connection_id)
                or connection_id in connection_ids
            ):
                logger.error("custom_provider_store_invalid_record")
                return None
            try:
                base_url = normalize_base_url(item.get("base_url"))
                name = normalize_connection_name(
                    item.get("name"), base_url=base_url
                )
                api_key = normalize_api_key(item.get("api_key"), required=True)
            except CustomProviderError:
                logger.error("custom_provider_store_invalid_record")
                return None
            assert api_key is not None
            connection_ids.add(connection_id)
            created_at = _timestamp(item.get("created_at"))
            connections.append(
                CustomConnection(
                    id=connection_id,
                    name=name,
                    base_url=base_url,
                    api_key=api_key,
                    created_at=created_at,
                    updated_at=_timestamp(item.get("updated_at")),
                )
            )
        models: list[CustomModel] = []
        model_keys: set[str] = set()
        routes: set[tuple[str, str]] = set()
        for item in raw_models:
            if not isinstance(item, dict):
                logger.error("custom_provider_store_invalid_record")
                return None
            key = item.get("key")
            connection_id = item.get("connection_id")
            if (
                not isinstance(key, str)
                or not _KEY_RE.fullmatch(key)
                or key in model_keys
                or not isinstance(connection_id, str)
                or connection_id not in connection_ids
            ):
                logger.error("custom_provider_store_invalid_record")
                return None
            try:
                model_id = normalize_model_id(item.get("model_id"))
                label = normalize_label(item.get("label"), model_id=model_id)
                timeout_seconds = normalize_timeout_seconds(
                    item.get("timeout_seconds", 30.0)
                )
            except CustomProviderError:
                logger.error("custom_provider_store_invalid_record")
                return None
            supports_tool_calling = item.get("supports_tool_calling", False)
            if not isinstance(supports_tool_calling, bool):
                logger.error("custom_provider_store_invalid_record")
                return None
            route = (connection_id, model_id)
            if route in routes:
                logger.error("custom_provider_store_invalid_record")
                return None
            routes.add(route)
            model_keys.add(key)
            models.append(
                CustomModel(
                    key=key,
                    connection_id=connection_id,
                    model_id=model_id,
                    label=label,
                    timeout_seconds=timeout_seconds,
                    supports_tool_calling=supports_tool_calling,
                    created_at=_timestamp(item.get("created_at")),
                    updated_at=_timestamp(item.get("updated_at")),
                )
            )
        if not connections and not models:
            return None
        return CustomProviderConfig(
            connections=tuple(connections), models=tuple(models)
        )

    def load(self) -> CustomProviderConfig | None:
        """Load the stored config, migrating a legacy v1 file when found."""
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            logger.error(
                "custom_provider_store_unreadable",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return None
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            logger.error("custom_provider_store_invalid_json")
            return None
        if not isinstance(payload, dict):
            logger.error("custom_provider_store_invalid_shape")
            return None
        version = payload.get("version")
        if version == self.LEGACY_VERSION:
            config = self._load_legacy(payload)
            if config is not None:
                try:
                    self.save(config)
                    logger.info("custom_provider_store_migrated")
                except CustomProviderStoreError:
                    pass
            return config
        if version != self.VERSION:
            logger.error("custom_provider_store_invalid_shape")
            return None
        return self._load_v2(payload)

    def save(
        self, config: CustomProviderConfig | CustomProviderRecord
    ) -> None:
        """Atomically persist connections/models with 0600 permissions."""
        if isinstance(config, CustomProviderRecord):
            config = config_from_record(config)
        self._prepare_parent()
        payload = {
            "version": self.VERSION,
            "connections": [
                {
                    "id": connection.id,
                    "name": connection.name,
                    "base_url": connection.base_url,
                    "api_key": connection.api_key,
                    "created_at": connection.created_at or utc_now_iso(),
                    "updated_at": connection.updated_at or utc_now_iso(),
                }
                for connection in config.connections
            ],
            "models": [
                {
                    "key": model.key,
                    "connection_id": model.connection_id,
                    "model_id": model.model_id,
                    "label": model.label,
                    "timeout_seconds": model.timeout_seconds,
                    "supports_tool_calling": model.supports_tool_calling,
                    "created_at": model.created_at or utc_now_iso(),
                    "updated_at": model.updated_at or utc_now_iso(),
                }
                for model in config.models
            ],
        }
        encoded = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        temp_path: str | None = None
        try:
            fd, temp_path = tempfile.mkstemp(
                prefix=".custom-provider-",
                suffix=".tmp",
                dir=str(self.path.parent),
            )
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, self.path)
            temp_path = None
            os.chmod(self.path, 0o600)
        except OSError as exc:
            logger.error(
                "custom_provider_store_write_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            raise CustomProviderStoreError() from exc
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass

    def delete(self) -> bool:
        """Delete the stored file. Returns True when a file was removed."""
        try:
            self.path.unlink()
            return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            logger.error(
                "custom_provider_store_delete_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            raise CustomProviderStoreError(
                "The custom provider settings could not be removed."
            ) from exc

    @property
    def exists(self) -> bool:
        try:
            return self.path.is_file()
        except OSError:
            return False


def custom_provider_public_payload(
    config: CustomProviderConfig | CustomProviderRecord | None,
) -> dict[str, Any]:
    """Return the non-secret custom provider state for the dashboard."""
    if isinstance(config, CustomProviderRecord):
        config = config_from_record(config)
    if config is None or config.is_empty:
        return {
            "configured": False,
            "provider_id": CUSTOM_PROVIDER_ID,
            "connections": [],
            "models": [],
            "model_key": CUSTOM_MODEL_KEY,
            "label": None,
            "base_url": None,
            "model_id": None,
            "timeout_seconds": None,
            "supports_tool_calling": False,
            "api_key_configured": False,
            "updated_at": None,
        }
    models_by_connection: dict[str, int] = {}
    for model in config.models:
        models_by_connection[model.connection_id] = (
            models_by_connection.get(model.connection_id, 0) + 1
        )
    connections_payload = [
        {
            "id": connection.id,
            "name": connection.name,
            "base_url": connection.base_url,
            "api_key_configured": True,
            "model_count": models_by_connection.get(connection.id, 0),
            "created_at": connection.created_at,
            "updated_at": connection.updated_at,
        }
        for connection in config.connections
    ]
    models_payload = [
        {
            "key": model.key,
            "connection_id": model.connection_id,
            "model_id": model.model_id,
            "label": model.label,
            "timeout_seconds": model.timeout_seconds,
            "supports_tool_calling": model.supports_tool_calling,
            "created_at": model.created_at,
            "updated_at": model.updated_at,
        }
        for model in config.models
    ]
    primary_model = config.models[0] if config.models else None
    primary_connection = (
        config.connection_for_model(primary_model)
        if primary_model is not None
        else (config.connections[0] if config.connections else None)
    )
    updated_times = [
        item.updated_at for item in (*config.connections, *config.models)
    ]
    updated_at = max(updated_times) if updated_times else None
    return {
        "configured": bool(config.connections or config.models),
        "provider_id": CUSTOM_PROVIDER_ID,
        "connections": connections_payload,
        "models": models_payload,
        "model_key": primary_model.key if primary_model else CUSTOM_MODEL_KEY,
        "label": primary_model.label if primary_model else None,
        "base_url": primary_connection.base_url if primary_connection else None,
        "model_id": primary_model.model_id if primary_model else None,
        "timeout_seconds": (
            primary_model.timeout_seconds if primary_model else None
        ),
        "supports_tool_calling": (
            primary_model.supports_tool_calling if primary_model else False
        ),
        "api_key_configured": bool(config.connections),
        "updated_at": updated_at,
    }


async def fetch_openai_models(
    base_url: str,
    api_key: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout_seconds: float = 15.0,
) -> list[str]:
    """List model IDs from a provider's OpenAI-compatible /models endpoint."""
    url = f"{base_url.rstrip('/')}/models"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
    }
    client_kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(
            timeout_seconds, connect=min(5.0, timeout_seconds)
        ),
        "follow_redirects": False,
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            async with client.stream("GET", url, headers=headers) as response:
                if response.status_code in {401, 403}:
                    raise CustomProviderError(
                        "provider_authentication_failed",
                        "The provider rejected the API key.",
                        502,
                    )
                if response.status_code == 429:
                    raise CustomProviderError(
                        "provider_rate_limited",
                        "The provider rate-limited the model list request.",
                        503,
                    )
                if response.status_code >= 500:
                    raise CustomProviderError(
                        "provider_unavailable",
                        "The provider is temporarily unavailable.",
                        502,
                    )
                if response.status_code != 200:
                    raise CustomProviderError(
                        "provider_models_unavailable",
                        "The provider could not list models. Check that the base URL supports /models.",
                        502,
                    )
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > _MAX_MODELS_RESPONSE_BYTES:
                        raise CustomProviderError(
                            "provider_models_invalid",
                            "The provider returned a model list that is too large.",
                            502,
                        )
                    chunks.append(chunk)
    except CustomProviderError:
        raise
    except httpx.TimeoutException as exc:
        raise CustomProviderError(
            "provider_timeout",
            "The provider timed out while listing models.",
            504,
        ) from exc
    except httpx.RequestError as exc:
        raise CustomProviderError(
            "provider_unavailable",
            "Could not reach the provider to list models.",
            502,
        ) from exc

    try:
        payload = json.loads(b"".join(chunks).decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise CustomProviderError(
            "provider_models_invalid",
            "The provider returned an unreadable model list.",
            502,
        ) from exc
    raw_items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw_items, list):
        raise CustomProviderError(
            "provider_models_invalid",
            "The provider returned an unreadable model list.",
            502,
        )
    models: list[str] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id")
        if not isinstance(model_id, str):
            continue
        cleaned = model_id.strip()
        if (
            not cleaned
            or len(cleaned) > _MAX_MODEL_ID_CHARS
            or any(char.isspace() for char in cleaned)
            or _has_control_chars(cleaned)
        ):
            continue
        if cleaned not in models:
            models.append(cleaned)
        if len(models) >= _MAX_LISTED_MODELS:
            break
    return models
