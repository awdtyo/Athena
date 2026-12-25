"""Offline tests for local embedding cache handling."""

from __future__ import annotations

import os
import sys
import types

from backend.app.embeddings import (
    LocalEmbeddingProvider,
    prepare_local_embedding_cache,
)


def test_prepare_local_embedding_cache_sets_writable_home(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    cache = tmp_path / "hf_cache"

    prepare_local_embedding_cache(cache)

    assert cache.is_dir()
    assert os.environ["HF_HOME"] == str(cache)
    assert os.environ["HF_HUB_CACHE"] == str(cache / "hub")


def test_prepare_local_embedding_cache_preserves_explicit_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "custom"))
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "custom_hub"))

    prepare_local_embedding_cache(tmp_path / "default")

    assert os.environ["HF_HOME"] == str(tmp_path / "custom")
    assert os.environ["HF_HUB_CACHE"] == str(tmp_path / "custom_hub")


def test_local_provider_sets_cache_before_import_and_uses_cache(tmp_path, monkeypatch):
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    calls: list[dict] = []

    class FakeModel:
        dim = 2

        def encode(self, texts, show_progress_bar=False):
            return [[1.0, 0.0] for _ in texts]

    class FakeStaticModel:
        @classmethod
        def from_pretrained(cls, model_name, **kwargs):
            calls.append({"model_name": model_name, "kwargs": kwargs})
            return FakeModel()

    fake_module = types.ModuleType("model2vec")
    fake_module.StaticModel = FakeStaticModel  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "model2vec", fake_module)

    provider = LocalEmbeddingProvider(
        "minishlab/potion-base-8M", cache_dir=tmp_path / "hf_cache"
    )
    assert provider.preload() is True
    assert calls == [
        {
            "model_name": "minishlab/potion-base-8M",
            "kwargs": {"force_download": False},
        }
    ]
    assert os.environ["HF_HOME"] == str(tmp_path / "hf_cache")
    assert provider.embed_one("hello") == [1.0, 0.0]
