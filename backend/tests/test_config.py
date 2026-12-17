"""Configuration validation and secret handling tests."""

from __future__ import annotations

import os

import pytest
from pydantic import SecretStr, ValidationError

from backend.app.config import Settings, format_settings_error
from backend.app.passwords import hash_password


def _clear_athena_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("ATHENA_"):
            monkeypatch.delenv(key, raising=False)


def test_defaults_are_safe(monkeypatch):
    _clear_athena_env(monkeypatch)
    settings = Settings(_env_file=None)
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.timezone == "Asia/Kolkata"
    assert settings.data_dir.as_posix() == "data"
    assert settings.llm_provider == "groq"
    assert settings.llm_model == "openai/gpt-oss-120b"
    assert settings.llm_base_url == "https://api.groq.com/openai/v1"
    assert settings.auth_configured is False
    assert settings.provider_configured is False
    assert settings.database_path.as_posix() == "data/athena.db"


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "example.com"])
def test_non_loopback_hosts_rejected(host):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, host=host)


def test_invalid_timezone_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, timezone="Not/AZone")


def test_invalid_llm_base_url_and_model_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_base_url="https://user:pass@example.com/v1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_model="bad model")


def test_invalid_provider_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_provider="other")


def test_invalid_password_hash_rejected_without_echoing_value():
    invalid_secret = "not-a-valid-hash-super-secret-value"
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, auth_password_hash=invalid_secret)
    formatted = format_settings_error(exc_info.value)
    assert "auth_password_hash" in formatted
    assert invalid_secret not in formatted


def test_env_file_loading_and_secret_masking(tmp_path, monkeypatch):
    _clear_athena_env(monkeypatch)
    password_hash = hash_password("synthetic-password")
    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "\n".join(
            [
                "ATHENA_PORT=8123",
                "ATHENA_LLM_API_KEY=gsk_env_secret_987654321",
                f"ATHENA_AUTH_PASSWORD_HASH={password_hash}",
                "ATHENA_DATA_DIR=/tmp/athena-synthetic-data",
            ]
        ),
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.port == 8123
    assert settings.provider_configured is True
    assert settings.auth_configured is True
    assert isinstance(settings.llm_api_key, SecretStr)
    assert "gsk_env_secret_987654321" not in repr(settings)
    assert password_hash not in repr(settings)
    assert settings.secret_values


def test_provider_not_configured_without_key():
    settings = Settings(_env_file=None, llm_api_key=SecretStr(""))
    assert settings.provider_configured is False
