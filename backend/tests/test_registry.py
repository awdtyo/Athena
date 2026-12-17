"""Registry validation and provider-building tests (offline only)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import SecretStr

from backend.app.config import Settings
from backend.llm.registry import ModelRegistry, ModelRegistryError

REPO_ROOT = Path(__file__).resolve().parents[2]


def _base_config() -> dict:
    return {
        "version": 1,
        "providers": {
            "groq": {
                "label": "Groq",
                "adapter": "openai_compatible",
                "base_url": "https://groq.example.invalid/v1",
                "credential": "groq_api_key",
                "enabled": True,
                "data_policy": "Synthetic policy.",
                "warnings": [],
            }
        },
        "models": [
            {
                "key": "model-alpha",
                "provider": "groq",
                "model_id": "vendor/model-alpha",
                "label": "Model Alpha",
                "description": "Synthetic registry test model.",
                "enabled": True,
                "billing": "free",
                "priority": 10,
                "timeout_seconds": 5,
                "capabilities": ["text", "streaming"],
                "tasks": ["everyday_conversation"],
                "warnings": [],
            }
        ],
    }


def _write_config(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_default_registry_is_valid_free_and_optional_gemini_is_disabled():
    registry = ModelRegistry.load(REPO_ROOT / "config" / "models.yaml")
    assert {model.key for model in registry.models} == {
        "groq-gpt-oss-120b",
        "groq-gpt-oss-20b",
        "gemini-3-5-flash-lite",
    }
    assert all(model.billing == "free" for model in registry.models)
    gemini = registry.get_model("gemini-3-5-flash-lite")
    assert gemini is not None
    assert gemini.enabled is False
    assert registry.default_task_order("everyday_conversation")[0].key == (
        "groq-gpt-oss-120b"
    )
    settings = Settings(
        _env_file=None,
        groq_api_key=SecretStr("gsk_synthetic_123456"),
    )
    providers = registry.build_providers(settings)
    assert providers["groq-gpt-oss-120b"].is_configured is True
    assert providers["groq-gpt-oss-20b"].is_configured is True
    assert providers["gemini-3-5-flash-lite"].is_configured is False


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data["models"][0].update({"billing": "paid"}),
        lambda data: data["models"].append(dict(data["models"][0])),
        lambda data: data["models"][0].update({"provider": "missing"}),
        lambda data: data["providers"]["groq"].update(
            {"base_url": "https://user:pass@example.invalid/v1"}
        ),
        lambda data: data["providers"]["groq"].update(
            {"credential": "auth_password_hash"}
        ),
        lambda data: data["models"][0].update({"tasks": []}),
        lambda data: data["models"][0].update({"capabilities": []}),
    ],
)
def test_registry_rejects_invalid_or_paid_configuration(tmp_path, mutate):
    data = _base_config()
    mutate(data)
    path = _write_config(tmp_path, data)
    with pytest.raises(ModelRegistryError):
        ModelRegistry.load(path)


def test_registry_rejects_missing_and_malformed_files(tmp_path):
    with pytest.raises(ModelRegistryError):
        ModelRegistry.load(tmp_path / "missing.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("version: 1\nproviders: [\n", encoding="utf-8")
    with pytest.raises(ModelRegistryError):
        ModelRegistry.load(bad)


def test_registry_rejects_duplicate_provider_model_pair(tmp_path):
    data = _base_config()
    duplicate = dict(data["models"][0])
    duplicate["key"] = "model-beta"
    data["models"].append(duplicate)
    path = _write_config(tmp_path, data)
    with pytest.raises(ModelRegistryError):
        ModelRegistry.load(path)
