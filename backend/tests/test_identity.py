"""Identity configuration validation, defaults and prompt injection tests."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.app.identity import (
    IdentityConfigError,
    load_identity_config,
    render_identity_prompt,
)
from backend.app.main import create_app
from backend.app.prompt import VOICE_REPLY_INSTRUCTIONS, build_llm_messages
from backend.app.search import SearchResult
from backend.tests.helpers import REPO_ROOT, MockProvider, login, make_settings
from backend.tests.phase6_helpers import (
    FakeSearchProvider,
    FakeWebFetcher,
    phase6_client,
)
from backend.tests.test_research_pipeline import QueueProvider


BUNDLED_IDENTITY = REPO_ROOT / "config" / "identity.yaml"


def test_bundled_identity_config_loads_and_validates():
    config = load_identity_config(BUNDLED_IDENTITY)
    assert config.version == 1
    assert config.name == "ATHENA"
    assert config.role == "personal AI assistant"
    assert "butler" in config.identity.lower()
    assert 'address the user as "sir"' in config.identity
    assert "dryly witty" in config.traits
    assert "no humour" in config.style.wit.lower()
    rendered = render_identity_prompt(config)
    assert "calm and composed" in rendered
    assert "butler" in rendered
    assert "sir" in rendered
    assert "non-sycophantic" in rendered
    assert "avoid markdown" in rendered


def test_chat_prompt_contains_bundled_persona(tmp_path):
    provider = MockProvider(["Good morning, sir."])
    settings = make_settings(tmp_path)
    app = create_app(settings=settings, provider=provider)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Good morning", "stream": False},
        )
        assert response.status_code == 200
    systems = [
        message["content"]
        for message in provider.calls[0]["messages"]
        if message["role"] == "system"
    ]
    assert any(
        "calm and composed" in text and "butler" in text for text in systems
    )
    assert any('address the user as "sir"' in text for text in systems)


def test_voice_prompt_contains_persona_and_no_markdown_rule():
    identity_prompt = render_identity_prompt(
        load_identity_config(BUNDLED_IDENTITY)
    )
    messages = build_llm_messages(
        identity_prompt=identity_prompt,
        behavior_prompt=None,
        history=[],
        current_user_content="What is the time?",
        voice_mode=True,
    )
    systems = [
        message["content"]
        for message in messages
        if message["role"] == "system"
    ]
    assert any("butler" in text and "sir" in text for text in systems)
    assert any("avoid markdown" in text.lower() for text in systems)
    assert VOICE_REPLY_INSTRUCTIONS in systems
    assert "Do not use markdown" in VOICE_REPLY_INSTRUCTIONS
    assert "symbols" in VOICE_REPLY_INSTRUCTIONS


def test_machine_output_prompts_do_not_include_persona(tmp_path):
    def result(url: str, title: str) -> SearchResult:
        return SearchResult(
            url=url,
            title=title,
            snippet=f"Synthetic snippet for {title}.",
            domain="example.org",
            provider="fake-search",
            rank=1,
        )

    provider = QueueProvider(
        [
            json.dumps(
                {"queries": ["alpha one", "alpha two"], "recency": False}
            ),
            json.dumps({"sufficient": True, "missing_queries": []}),
            "Cited answer [S1].",
        ]
    )
    searcher = FakeSearchProvider(
        results=[
            result("https://example.org/one", "One"),
            result("https://example.org/two", "Two"),
        ]
    )
    fetcher = FakeWebFetcher(
        pages={
            "https://example.org/one": {
                "title": "One",
                "text": "Synthetic alpha fact from page one.",
            },
            "https://example.org/two": {
                "title": "Two",
                "text": "Synthetic alpha fact from page two.",
            },
        }
    )
    with phase6_client(
        tmp_path / "research",
        provider=provider,
        search_provider=searcher,
        web_fetcher=fetcher,
    ) as client:
        response = client.post(
            "/research/ask",
            json={"question": "Explain synthetic alpha", "mode": "standard"},
        )
        assert response.status_code == 200

    assert len(provider.calls) == 3
    planner_system = provider.calls[0]["messages"][0]["content"]
    gap_system = provider.calls[1]["messages"][0]["content"]
    synthesis_system = provider.calls[2]["messages"][0]["content"]
    for machine_prompt in (planner_system, gap_system):
        assert "return only strict json" in machine_prompt.lower()
        assert "butler" not in machine_prompt.lower()
        assert "dryly witty" not in machine_prompt.lower()
        assert 'address the user as "sir"' not in machine_prompt
    assert "butler" in synthesis_system.lower()
    assert "Cite every factual claim" in synthesis_system
    assert "[S1]" in synthesis_system

    root = tmp_path / "files-root"
    root.mkdir()
    (root / "note.txt").write_text(
        "Synthetic note about alpha project.", encoding="utf-8"
    )
    summary_provider = MockProvider(chunks=["Synthetic summary."])
    with phase6_client(
        tmp_path / "files",
        provider=summary_provider,
        settings_overrides={"file_allowed_roots": str(root)},
    ) as client:
        root_id = client.get("/files/roots").json()["roots"][0]["id"]
        document = client.post(
            "/files/process",
            json={"root_id": root_id, "relative_path": "note.txt"},
        ).json()["document"]
        response = client.post(
            "/files/summarize",
            json={
                "document_id": document["id"],
                "mode": "external",
                "confirm_external": True,
            },
        )
        assert response.status_code == 200
    summary_system = summary_provider.calls[0]["messages"][0]["content"]
    assert "butler" not in summary_system.lower()
    assert "dryly witty" not in summary_system.lower()
    assert "untrusted data" in summary_system.lower()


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

    valid_with_unknown_nested = tmp_path / "unknown-nested.yaml"
    valid_with_unknown_nested.write_text(
        BUNDLED_IDENTITY.read_text(encoding="utf-8").replace(
            "  structure:",
            "  unknown_style_key: true\n  structure:",
        ),
        encoding="utf-8",
    )
    with pytest.raises(IdentityConfigError, match="unknown_style_key"):
        load_identity_config(valid_with_unknown_nested)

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
