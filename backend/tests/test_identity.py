"""Identity configuration validation, defaults and prompt injection tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.identity import (
    IdentityConfigError,
    load_identity_config,
    render_identity_prompt,
)
from backend.app.main import create_app
from backend.app.prompt import build_llm_messages
from backend.tests.helpers import MockProvider, login, make_settings


def test_missing_identity_file_uses_safe_defaults(tmp_path):
    config = load_identity_config(tmp_path / "missing-identity.yaml")
    assert config.name == "ATHENA"
    assert "honest" in " ".join(config.principles + [config.uncertainty]).lower()
    prompt = render_identity_prompt(config)
    assert "ATHENA" in prompt
    assert "uncertainty" in prompt.lower()
    assert "regardless of the model or provider" in prompt


def test_malformed_or_invalid_identity_config_raises_clear_error(tmp_path):
    malformed = tmp_path / "malformed.yaml"
    malformed.write_text("version: [unterminated", encoding="utf-8")
    with pytest.raises(IdentityConfigError, match="malformed"):
        load_identity_config(malformed)

    invalid = tmp_path / "invalid.yaml"
    invalid.write_text(
        "version: 1\nname: ATHENA\nunknown_key: true\n", encoding="utf-8"
    )
    with pytest.raises(IdentityConfigError, match="invalid at"):
        load_identity_config(invalid)

    non_mapping = tmp_path / "list.yaml"
    non_mapping.write_text("- not\n- a\n- mapping\n", encoding="utf-8")
    with pytest.raises(IdentityConfigError):
        load_identity_config(non_mapping)


def test_invalid_identity_config_fails_clear_at_startup(tmp_path):
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text("version: 1\nname: ATHENA\n", encoding="utf-8")
    settings = make_settings(tmp_path, identity_config_file=invalid)
    app = create_app(settings=settings, provider=MockProvider())
    with pytest.raises(RuntimeError, match="Identity configuration is invalid"):
        with TestClient(app):
            pass


def test_prompt_construction_includes_identity_for_every_request():
    messages = build_llm_messages(
        identity_prompt="You are ATHENA. Synthetic identity.",
        behavior_prompt="Synthetic behavior prompt.",
        history=[{"role": "user", "content": "Earlier question"}],
        current_user_content="Current question",
        conversation_summary="Compact summary text.",
        memory_context="Relevant saved user memories.",
    )
    assert messages[0] == {
        "role": "system",
        "content": "Synthetic behavior prompt.",
    }
    assert messages[1] == {
        "role": "system",
        "content": "You are ATHENA. Synthetic identity.",
    }
    assert "Compact summary text." in messages[2]["content"]
    assert messages[3] == {
        "role": "system",
        "content": "Relevant saved user memories.",
    }
    assert messages[4] == {"role": "user", "content": "Earlier question"}
    assert messages[-1] == {"role": "user", "content": "Current question"}


def test_identity_config_is_editable_without_secrets(tmp_path):
    path = tmp_path / "identity.yaml"
    path.write_text(
        """
version: 1
name: ATHENA
role: synthetic test assistant
identity: Synthetic identity text.
traits: [intelligent, composed, confident, thoughtful]
style:
  tone: natural
  default_length: concise
  wit: subtle
  directness: honest and non-sycophantic
  structure: clear
uncertainty: Be honest about uncertainty.
principles: [Be accurate.]
boundaries: [Security is enforced in code.]
""",
        encoding="utf-8",
    )
    settings = make_settings(tmp_path, identity_config_file=path)
    provider = MockProvider(["Synthetic reply"])
    app = create_app(settings=settings, provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic hello", "stream": False},
        )
        assert response.status_code == 200
    systems = [
        message["content"]
        for message in provider.calls[0]["messages"]
        if message["role"] == "system"
    ]
    assert any("synthetic test assistant" in text for text in systems)
    assert any("Synthetic identity text." in text for text in systems)
