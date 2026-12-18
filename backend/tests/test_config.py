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
    assert settings.models_config_file.as_posix() == "config/models.yaml"
    assert settings.routing_max_attempts == 3
    assert settings.routing_cooldown_seconds == 60
    assert settings.groq_api_key is None
    assert settings.gemini_api_key is None
    assert settings.llm_provider == "groq"
    assert settings.llm_model == "openai/gpt-oss-120b"
    assert settings.llm_base_url == "https://api.groq.com/openai/v1"
    assert settings.auth_configured is False
    assert settings.provider_configured is False
    assert settings.database_path.as_posix() == "data/athena.db"


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "localhost",
        "::1",
        "0.0.0.0",
        "::",
        "192.168.1.10",
        "100.101.102.103",
        "athena-laptop.tailnet-example.ts.net",
    ],
)
def test_bind_hosts_accept_loopback_network_and_tailscale_addresses(host):
    assert Settings(_env_file=None, host=host).host


@pytest.mark.parametrize(
    "host",
    ["https://example.com", "example.com/path", "user@example.com", "bad host", ""],
)
def test_invalid_bind_hosts_rejected(host):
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


def test_invalid_models_config_file_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, models_config_file="   ")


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


def test_provider_credentials_precedence_and_redaction_inputs(tmp_path, monkeypatch):
    _clear_athena_env(monkeypatch)
    env_file = tmp_path / ".env.keys"
    env_file.write_text(
        "\n".join(
            [
                "ATHENA_LLM_API_KEY=gsk_legacy_synthetic_123456",
                "ATHENA_GROQ_API_KEY=gsk_primary_synthetic_123456",
                "ATHENA_GEMINI_API_KEY=AIzaSyntheticKey_1234567890abcd",
            ]
        ),
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.provider_api_key == "gsk_primary_synthetic_123456"
    assert (
        settings.gemini_provider_api_key
        == "AIzaSyntheticKey_1234567890abcd"
    )
    assert settings.credential_value("groq_api_key") == settings.provider_api_key
    assert (
        settings.credential_value("gemini_api_key")
        == settings.gemini_provider_api_key
    )
    # Arbitrary settings names are rejected by the allowlist.
    assert settings.credential_value("auth_password_hash") is None
    assert settings.credential_value("unknown") is None
    for secret in (
        "gsk_legacy_synthetic_123456",
        "gsk_primary_synthetic_123456",
        "AIzaSyntheticKey_1234567890abcd",
    ):
        assert secret in settings.secret_values
        assert secret not in repr(settings)


def test_provider_not_configured_without_key():
    settings = Settings(_env_file=None, llm_api_key=SecretStr(""))
    assert settings.provider_configured is False


def test_voice_defaults_and_validation():
    settings = Settings(_env_file=None)
    assert settings.voice_enabled is True
    assert settings.voice_stt_provider == "groq"
    assert settings.voice_stt_model == "whisper-large-v3-turbo"
    assert settings.voice_tts_provider == "browser"
    assert settings.voice_tts_model == "canopylabs/orpheus-v1-english"
    assert settings.voice_tts_voice == "autumn"
    assert settings.voice_max_audio_bytes == 10 * 1024 * 1024
    assert settings.voice_max_recording_seconds == 60
    assert settings.voice_max_session_seconds == 90
    assert settings.voice_max_active_sessions == 2
    with pytest.raises(ValidationError):
        Settings(_env_file=None, voice_stt_provider="other")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, voice_tts_provider="other")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, voice_stt_model="bad model")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, voice_tts_base_url="https://user:pass@example.com/v1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, voice_max_active_sessions=0)


def test_voice_credentials_fallback_override_and_redaction(tmp_path, monkeypatch):
    _clear_athena_env(monkeypatch)
    env_file = tmp_path / ".env.voice"
    env_file.write_text(
        "\n".join(
            [
                "ATHENA_LLM_API_KEY=gsk_shared_synthetic_123456",
                "ATHENA_VOICE_STT_API_KEY=gsk_stt_synthetic_987654",
                "ATHENA_VOICE_TTS_API_KEY=gsk_tts_synthetic_123456",
            ]
        ),
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.voice_stt_provider_api_key == "gsk_stt_synthetic_987654"
    assert settings.voice_tts_provider_api_key == "gsk_tts_synthetic_123456"
    for secret in (
        "gsk_shared_synthetic_123456",
        "gsk_stt_synthetic_987654",
        "gsk_tts_synthetic_123456",
    ):
        assert secret in settings.secret_values
        assert secret not in repr(settings)

    fallback = Settings(
        _env_file=None, llm_api_key=SecretStr("gsk_shared_synthetic_123456")
    )
    assert fallback.voice_stt_provider_api_key == "gsk_shared_synthetic_123456"
    assert fallback.voice_tts_provider_api_key == "gsk_shared_synthetic_123456"
