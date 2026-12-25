"""Pluggable, offline-capable embedding providers with graceful fallback.

The default local provider uses model2vec (numpy-only static embeddings). If
the library or model is unavailable, every provider method returns ``None`` and
callers transparently fall back to FTS5/keyword retrieval. An optional custom
OpenAI-compatible ``/embeddings`` endpoint reuses the existing custom-provider
configuration and is OFF unless explicitly selected.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Sequence

import httpx

from backend.app.vectors import fit_dimension, normalize_vector

logger = logging.getLogger("athena")

DEFAULT_LOCAL_MODEL = "minishlab/potion-base-8M"


def prepare_local_embedding_cache(cache_dir: str | Path | None) -> None:
    """Point Hugging Face/model2vec at a writable cache before import.

    ``huggingface_hub`` resolves its cache paths from environment variables at
    import time. Setting them here (before ``model2vec`` is imported) keeps
    model loading working under systemd sandboxes where ``HOME`` is hidden.
    Explicit operator-provided variables are preserved.
    """
    if not cache_dir:
        return
    try:
        path = Path(cache_dir).expanduser()
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        path = Path(cache_dir).expanduser()
    if not os.environ.get("HF_HOME"):
        os.environ["HF_HOME"] = str(path)
    if not os.environ.get("HF_HUB_CACHE"):
        hf_home = os.environ.get("HF_HOME") or str(path)
        os.environ["HF_HUB_CACHE"] = str(Path(hf_home).expanduser() / "hub")


class EmbeddingProvider(ABC):
    """Minimal interface implemented by every embedding backend."""

    provider_id: str = "off"
    model_id: str = "off"
    dim: int = 0

    @property
    def enabled(self) -> bool:
        return self.provider_id != "off"

    @property
    def available(self) -> bool:
        return self.enabled

    @property
    def is_ready(self) -> bool:
        """True when embedding can run now without blocking on a model load."""
        return self.available

    @abstractmethod
    def embed(
        self, texts: Sequence[str], *, allow_load: bool = False
    ) -> list[list[float]] | None:
        """Return one vector per input text, or None when unavailable."""

    def embed_one(
        self, text: str, *, allow_load: bool = False
    ) -> list[float] | None:
        vectors = self.embed([text], allow_load=allow_load)
        if not vectors:
            return None
        return vectors[0]

    def preload(self) -> bool:
        """Optionally warm up the backend; return True when ready."""
        return self.is_ready

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.provider_id,
            "model_id": self.model_id,
            "dim": self.dim,
            "enabled": self.enabled,
            "available": self.available,
            "ready": self.is_ready,
        }


class UnavailableEmbeddingProvider(EmbeddingProvider):
    """No-op provider used when embeddings are disabled or unconfigured."""

    def __init__(self, reason: str = "off", *, model_id: str = "off") -> None:
        self.provider_id = "off"
        self.model_id = model_id
        self.reason = reason
        self.dim = 0

    @property
    def enabled(self) -> bool:
        return False

    @property
    def available(self) -> bool:
        return False

    def embed(
        self, texts: Sequence[str], *, allow_load: bool = False
    ) -> list[list[float]] | None:
        return None

    def status(self) -> dict[str, Any]:
        payload = super().status()
        payload["reason"] = self.reason
        return payload


class LocalEmbeddingProvider(EmbeddingProvider):
    """Offline local embeddings backed by model2vec static models."""

    provider_id = "local"

    def __init__(
        self,
        model_name: str = DEFAULT_LOCAL_MODEL,
        *,
        dim: int = 0,
        max_chars: int = 2000,
        cooldown_seconds: float = 60.0,
        cache_dir: str | Path | None = None,
    ) -> None:
        self.model_name = model_name.strip() or DEFAULT_LOCAL_MODEL
        self.model_id = f"local:{self.model_name}"
        self.dim = max(0, int(dim))
        self.max_chars = max(100, int(max_chars))
        self.cache_dir = str(cache_dir) if cache_dir else None
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self._model: Any = None
        self._native_dim: int = self.dim
        self._load_failed = False
        self._disabled_until = 0.0
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        if self._load_failed:
            return False
        return time.monotonic() >= self._disabled_until

    @property
    def is_ready(self) -> bool:
        return self._model is not None and self.available

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            if self._load_failed:
                return None
            prepare_local_embedding_cache(self.cache_dir)
            try:
                from model2vec import StaticModel  # type: ignore[import-not-found]
            except Exception as exc:
                self._load_failed = True
                logger.warning(
                    "embeddings_local_unavailable",
                    extra={"fields": {"error_type": type(exc).__name__}},
                )
                return None
            try:
                # Reuse a cached model without hitting the Hub on every
                # startup; model2vec still downloads it on first use.
                try:
                    model = StaticModel.from_pretrained(
                        self.model_name, force_download=False
                    )
                except TypeError as exc:
                    if "force_download" not in str(exc):
                        raise
                    model = StaticModel.from_pretrained(self.model_name)
            except Exception as exc:
                self._load_failed = True
                fields: dict[str, Any] = {"error_type": type(exc).__name__}
                if isinstance(exc, OSError):
                    if exc.errno is not None:
                        fields["errno"] = exc.errno
                    if exc.filename:
                        fields["path"] = str(exc.filename)
                logger.warning(
                    "embeddings_local_load_failed",
                    extra={"fields": fields},
                )
                return None
            native = int(getattr(model, "dim", 0) or 0)
            if native <= 0:
                try:
                    sample = model.encode(["dimension probe"], show_progress_bar=False)
                    native = len(sample[0])
                except Exception:
                    native = 0
            self._native_dim = native or self.dim
            if self.dim <= 0:
                self.dim = self._native_dim
            self._model = model
            return model

    def preload(self) -> bool:
        model = self._ensure_model()
        return model is not None

    def embed(
        self, texts: Sequence[str], *, allow_load: bool = False
    ) -> list[list[float]] | None:
        if not texts or not self.available:
            return None
        if self._model is None and not allow_load:
            return None
        model = self._ensure_model()
        if model is None:
            return None
        cleaned = [str(text)[: self.max_chars] for text in texts]
        try:
            encoded = model.encode(cleaned, show_progress_bar=False)
            vectors: list[list[float]] = []
            for row in encoded:
                values = [float(value) for value in row]
                if self.dim > 0 and len(values) != self.dim:
                    values = fit_dimension(values, self.dim)
                else:
                    values = normalize_vector(values)
                vectors.append(values)
            return vectors
        except Exception as exc:
            self._disabled_until = time.monotonic() + self.cooldown_seconds
            logger.warning(
                "embeddings_local_encode_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return None

    def status(self) -> dict[str, Any]:
        payload = super().status()
        payload["model_name"] = self.model_name
        return payload


class CustomEmbeddingProvider(EmbeddingProvider):
    """Optional OpenAI-compatible remote ``/embeddings`` endpoint."""

    provider_id = "custom"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        dim: int = 0,
        timeout_seconds: float = 5.0,
        max_chars: int = 2000,
        cooldown_seconds: float = 30.0,
    ) -> None:
        cleaned_base = (base_url or "").strip().rstrip("/")
        cleaned_model = (model or "").strip()
        self.base_url = cleaned_base
        self.model_id = f"custom:{cleaned_model}" if cleaned_model else "custom:"
        self._model_name = cleaned_model
        self._api_key = (api_key or "").strip() or None
        self.dim = max(0, int(dim))
        self.timeout_seconds = max(0.1, float(timeout_seconds))
        self.max_chars = max(100, int(max_chars))
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self._disabled_until = 0.0
        self._configured = bool(cleaned_base and cleaned_model)

    @property
    def available(self) -> bool:
        if not self._configured:
            return False
        return time.monotonic() >= self._disabled_until

    @property
    def is_ready(self) -> bool:
        return self.available

    def embed(
        self, texts: Sequence[str], *, allow_load: bool = False
    ) -> list[list[float]] | None:
        if not texts or not self.available:
            return None
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        payload = {
            "model": self._model_name,
            "input": [str(text)[: self.max_chars] for text in texts],
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    f"{self.base_url}/embeddings",
                    headers=headers,
                    json=payload,
                )
            response.raise_for_status()
            body = response.json()
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, list) or len(data) != len(texts):
                raise ValueError("unexpected embeddings response")
            ordered = sorted(
                data, key=lambda item: int(item.get("index", 0))
            )
            vectors: list[list[float]] = []
            for item in ordered:
                raw = item.get("embedding") if isinstance(item, dict) else None
                if not isinstance(raw, list) or not raw:
                    raise ValueError("missing embedding vector")
                values = [float(value) for value in raw]
                if self.dim > 0 and len(values) != self.dim:
                    values = fit_dimension(values, self.dim)
                else:
                    values = normalize_vector(values)
                vectors.append(values)
            if vectors and self.dim <= 0:
                self.dim = len(vectors[0])
            return vectors
        except Exception as exc:
            self._disabled_until = time.monotonic() + self.cooldown_seconds
            logger.warning(
                "embeddings_custom_failed",
                extra={"fields": {"error_type": type(exc).__name__}},
            )
            return None

    def status(self) -> dict[str, Any]:
        payload = super().status()
        payload["configured"] = self._configured
        return payload


def build_embedding_provider(
    settings: Any,
    *,
    custom_provider_store: Any | None = None,
) -> EmbeddingProvider:
    """Build the configured provider; never raises for missing backends."""
    provider = str(getattr(settings, "embeddings_provider", "local") or "off").lower()
    dim = int(getattr(settings, "embeddings_dim", 0) or 0)
    max_chars = int(getattr(settings, "embeddings_max_chars", 2000) or 2000)
    timeout = float(getattr(settings, "embeddings_timeout_seconds", 5.0) or 5.0)
    if provider == "off":
        return UnavailableEmbeddingProvider("disabled")
    if provider == "local":
        model_name = str(
            getattr(settings, "embeddings_model", DEFAULT_LOCAL_MODEL)
            or DEFAULT_LOCAL_MODEL
        )
        data_dir = getattr(settings, "data_dir", None)
        cache_dir = (Path(data_dir) / "hf_cache") if data_dir else None
        return LocalEmbeddingProvider(
            model_name,
            dim=dim,
            max_chars=max_chars,
            cache_dir=cache_dir,
        )
    if provider == "custom":
        base_url = str(getattr(settings, "embeddings_custom_base_url", "") or "")
        model = str(getattr(settings, "embeddings_custom_model", "") or "")
        api_key = None
        secret = getattr(settings, "embeddings_custom_api_key", None)
        if secret is not None:
            if hasattr(secret, "get_secret_value"):
                api_key = secret.get_secret_value()
            else:
                api_key = str(secret)
        if (not base_url or not model) and custom_provider_store is not None:
            try:
                config = custom_provider_store.load()
            except Exception:
                config = None
            if config is not None and getattr(config, "connections", None):
                connection = config.connections[0]
                base_url = base_url or connection.base_url
                api_key = api_key or connection.api_key
                if not model:
                    models = getattr(config, "models", ()) or ()
                    for item in models:
                        if item.connection_id == connection.id:
                            model = item.model_id
                            break
        return CustomEmbeddingProvider(
            base_url=base_url,
            model=model,
            api_key=api_key,
            dim=dim,
            timeout_seconds=timeout,
            max_chars=max_chars,
        )
    return UnavailableEmbeddingProvider("unknown_provider")
