"""Protected storage and validation for a user-configured OpenAI-compatible provider.

The API key lives only in a gitignored JSON file with owner-only permissions.
It is never stored in SQLite, returned from HTTP endpoints, or included in logs.
"""

from __future__ import annotations

import json
import logging
import os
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
_MAX_BASE_URL_CHARS = 2048
_MAX_MODEL_ID_CHARS = 200
_MAX_LABEL_CHARS = 120
_MAX_API_KEY_CHARS = 4096
_MAX_MODELS_RESPONSE_BYTES = 512 * 1024
_MAX_LISTED_MODELS = 250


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
        raise CustomProviderError(
            "invalid_label", "Label must be text."
        )
    cleaned = value.strip()
    if not cleaned:
        return model_id
    if len(cleaned) > _MAX_LABEL_CHARS or _has_control_chars(cleaned):
        raise CustomProviderError(
            "invalid_label", "Label must not contain control characters."
        )
    return cleaned


def normalize_api_key(value: Any, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise CustomProviderError(
                "api_key_required", "Enter an API key for this provider."
            )
        return None
    if not isinstance(value, str):
        raise CustomProviderError(
            "invalid_api_key", "Enter a valid API key."
        )
    cleaned = value.strip()
    if not cleaned:
        if required:
            raise CustomProviderError(
                "api_key_required", "Enter an API key for this provider."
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


@dataclass(frozen=True)
class CustomProviderRecord:
    base_url: str
    model_id: str
    label: str
    api_key: str
    timeout_seconds: float
    supports_tool_calling: bool
    updated_at: str

    def __repr__(self) -> str:
        return (
            "CustomProviderRecord("
            f"base_url={self.base_url!r}, model_id={self.model_id!r}, "
            f"label={self.label!r}, timeout_seconds={self.timeout_seconds!r}, "
            f"supports_tool_calling={self.supports_tool_calling!r}, "
            f"updated_at={self.updated_at!r})"
        )


class CustomProviderStore:
    """Read/write the gitignored custom provider credential file safely."""

    VERSION = 1

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _prepare_parent(self) -> None:
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass

    def load(self) -> CustomProviderRecord | None:
        """Load the stored record, or None when absent or invalid."""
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
        if not isinstance(payload, dict) or payload.get("version") != self.VERSION:
            logger.error("custom_provider_store_invalid_shape")
            return None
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
        updated_at = payload.get("updated_at")
        if not isinstance(updated_at, str) or not updated_at.strip():
            updated_at = utc_now_iso()
        assert api_key is not None
        return CustomProviderRecord(
            base_url=base_url,
            model_id=model_id,
            label=label,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            supports_tool_calling=supports_tool_calling,
            updated_at=updated_at.strip(),
        )

    def save(self, record: CustomProviderRecord) -> None:
        """Atomically persist the custom provider settings with 0600 permissions."""
        self._prepare_parent()
        payload = {
            "version": self.VERSION,
            "base_url": record.base_url,
            "model_id": record.model_id,
            "label": record.label,
            "api_key": record.api_key,
            "timeout_seconds": record.timeout_seconds,
            "supports_tool_calling": record.supports_tool_calling,
            "updated_at": record.updated_at or utc_now_iso(),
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
    record: CustomProviderRecord | None,
) -> dict[str, Any]:
    """Return the non-secret custom provider state for the dashboard."""
    if record is None:
        return {
            "configured": False,
            "provider_id": CUSTOM_PROVIDER_ID,
            "model_key": CUSTOM_MODEL_KEY,
            "label": None,
            "base_url": None,
            "model_id": None,
            "timeout_seconds": None,
            "supports_tool_calling": False,
            "api_key_configured": False,
            "updated_at": None,
        }
    return {
        "configured": True,
        "provider_id": CUSTOM_PROVIDER_ID,
        "model_key": CUSTOM_MODEL_KEY,
        "label": record.label,
        "base_url": record.base_url,
        "model_id": record.model_id,
        "timeout_seconds": record.timeout_seconds,
        "supports_tool_calling": record.supports_tool_calling,
        "api_key_configured": True,
        "updated_at": record.updated_at,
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
