"""Phase 7 UX tests: in-app settings, preferences, checklist and maintenance."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.llm.base import ProviderTemporaryError
from backend.llm.registry import ModelRegistry
from backend.tests.helpers import (
    DEFAULT_API_KEY,
    DEFAULT_PASSWORD,
    MockProvider,
    login,
    make_settings,
)


def _provider_defs() -> dict[str, dict[str, Any]]:
    return {
        "groq": {
            "label": "Groq Test",
            "adapter": "openai_compatible",
            "base_url": "https://groq.example.invalid/v1",
            "credential": "groq_api_key",
            "enabled": True,
            "data_policy": "Synthetic test policy.",
            "warnings": [],
        }
    }


def _model(key: str, *, priority: int = 10) -> dict[str, Any]:
    return {
        "key": key,
        "provider": "groq",
        "model_id": f"vendor/{key}",
        "label": f"Model {key}",
        "description": "Synthetic settings test model.",
        "enabled": True,
        "billing": "free",
        "priority": priority,
        "timeout_seconds": 1.0,
        "capabilities": ["text", "streaming", "tool_calling"],
        "tasks": [
            "everyday_conversation",
            "reasoning",
            "coding",
            "research_analysis",
            "summarization",
            "tool_action_planning",
        ],
        "warnings": [],
    }


def _write_registry(tmp_path: Path) -> Path:
    path = tmp_path / "models-settings.yaml"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "providers": _provider_defs(),
                "models": [_model("alpha", priority=20), _model("beta", priority=10)],
            }
        ),
        encoding="utf-8",
    )
    return path


def _provider_test_client(tmp_path: Path) -> tuple[TestClient, dict[str, MockProvider]]:
    registry_path = _write_registry(tmp_path)
    providers = {
        "alpha": MockProvider(name="alpha", model="alpha", chunks=["OK"]),
        "beta": MockProvider(name="beta", model="beta", chunks=["beta secret text"]),
    }
    settings = make_settings(tmp_path, models_config_file=registry_path)
    registry = ModelRegistry.load(registry_path)
    app = create_app(settings=settings, model_registry=registry, providers=providers)
    client = TestClient(app)
    return client, providers


def test_settings_endpoints_require_auth_and_reject_cross_origin(client) -> None:
    assert client.get("/settings/overview").status_code == 401
    assert client.put(
        "/settings/preferences",
        json={"default_view": "today", "compact_mode": False},
    ).status_code == 401
    assert client.post("/settings/checklist/dismiss").status_code == 401
    assert client.post("/settings/checklist/restore").status_code == 401
    assert client.post("/settings/checklist/complete").status_code == 401
    assert client.post("/settings/timezone/confirm").status_code == 401
    assert client.post("/settings/search-cache/clear").status_code == 401
    assert client.post(
        "/settings/provider-test", json={"model_key": "alpha"}
    ).status_code == 401

    cross_origin = client.put(
        "/settings/preferences",
        json={"default_view": "chat", "compact_mode": True},
        headers={"Origin": "https://evil.example"},
    )
    assert cross_origin.status_code == 403
    assert cross_origin.json()["error"]["code"] == "origin_not_allowed"

    assert login(client).status_code == 200
    for path, body in (
        ("/settings/preferences", {"default_view": "chat", "compact_mode": True}),
        ("/settings/checklist/dismiss", None),
        ("/settings/checklist/restore", None),
        ("/settings/checklist/complete", None),
        ("/settings/timezone/confirm", None),
        ("/settings/search-cache/clear", None),
        ("/settings/provider-test", {"model_key": "alpha"}),
    ):
        blocked = client.post(
            path, json=body, headers={"Origin": "https://evil.example"}
        ) if path != "/settings/preferences" else client.put(
            path, json=body, headers={"Origin": "https://evil.example"}
        )
        assert blocked.status_code == 403, path
        assert blocked.json()["error"]["code"] == "origin_not_allowed"


def test_preferences_defaults_validation_and_persistence(authed_client) -> None:
    client = authed_client
    overview = client.get("/settings/overview")
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["preferences"] == {
        "default_view": "today",
        "compact_mode": False,
    }
    assert body["style_notes"] == []
    assert set(body["search_cache"]) == {"entries", "size_chars", "hits"}
    checklist = body["checklist"]
    assert checklist["dismissed"] is False
    by_id = {item["id"]: item for item in checklist["items"]}
    assert set(by_id) == {
        "auth",
        "provider",
        "timezone",
        "search",
        "first_action",
        "style_notes",
        "google",
        "telegram",
    }
    assert by_id["auth"]["complete"] is True
    assert by_id["provider"]["complete"] is True
    assert by_id["auth"]["optional"] is False
    assert by_id["provider"]["optional"] is False
    assert by_id["search"]["optional"] is True
    assert by_id["auth"]["group"] == "required"
    assert by_id["provider"]["group"] == "required"
    assert by_id["timezone"]["group"] == "recommended"
    assert by_id["search"]["group"] == "recommended"
    assert by_id["first_action"]["group"] == "recommended"
    assert by_id["style_notes"]["group"] == "optional"
    assert by_id["google"]["group"] == "optional"
    assert by_id["telegram"]["group"] == "optional"
    for item in checklist["items"]:
        assert isinstance(item["description"], str) and item["description"]
        assert isinstance(item["detail"], str) and item["detail"]
        assert isinstance(item["step"], int)
        assert item["action"]["kind"] in {"navigate", "focus", "command"}
        assert isinstance(item["action"]["target"], str) and item["action"]["target"]
    # Existing installation with required steps complete is auto-completed.
    assert checklist["onboarding_completed"] is True
    assert checklist["onboarding_completed_at"]
    assert checklist["required_complete"] is True
    assert checklist["ready"] is True
    assert checklist["completed_count"] == sum(
        1 for item in checklist["items"] if item["complete"]
    )
    assert checklist["total_count"] == len(checklist["items"])

    updated = client.put(
        "/settings/preferences",
        json={"default_view": "chat", "compact_mode": True},
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "preferences": {"default_view": "chat", "compact_mode": True}
    }
    assert client.get("/settings/overview").json()["preferences"] == {
        "default_view": "chat",
        "compact_mode": True,
    }

    for payload in (
        {"default_view": "settings", "compact_mode": False},
        {"default_view": "today", "compact_mode": "yes"},
        {"default_view": "today"},
        {"default_view": "today", "compact_mode": False, "extra": 1},
    ):
        invalid = client.put("/settings/preferences", json=payload)
        assert invalid.status_code == 422, payload
        assert invalid.json()["error"]["code"] == "validation_error"
    assert client.get("/settings/overview").json()["preferences"] == {
        "default_view": "chat",
        "compact_mode": True,
    }


def test_checklist_reflects_real_state_and_dismiss_restore(authed_client) -> None:
    client = authed_client
    saved = client.put("/style-notes", json={"notes": ["Use short bullets."]})
    assert saved.status_code == 200
    overview = client.get("/settings/overview").json()
    assert overview["style_notes"] == ["Use short bullets."]
    by_id = {item["id"]: item for item in overview["checklist"]["items"]}
    assert by_id["style_notes"]["complete"] is True

    class FakeGoogle:
        def status(self) -> dict[str, Any]:
            return {"connected": True, "needs_reauth": False, "services": []}

    original_google = client.app.state.google
    client.app.state.google = FakeGoogle()
    try:
        by_id = {
            item["id"]: item
            for item in client.get("/settings/overview").json()["checklist"]["items"]
        }
        assert by_id["google"]["complete"] is True
    finally:
        client.app.state.google = original_google

    dismissed = client.post("/settings/checklist/dismiss")
    assert dismissed.status_code == 200
    assert dismissed.json()["checklist"]["dismissed"] is True
    assert client.get("/settings/overview").json()["checklist"]["dismissed"] is True

    restored = client.post("/settings/checklist/restore")
    assert restored.status_code == 200
    assert restored.json()["checklist"]["dismissed"] is False
    assert client.get("/settings/overview").json()["checklist"]["dismissed"] is False


def test_search_cache_maintenance_action(authed_client) -> None:
    client = authed_client
    repo = client.app.state.search_repo
    assert repo.set_cache(
        "settings-test-key",
        "web",
        {"answer": "synthetic cached value"},
        ttl_seconds=600,
        max_entries=10,
        max_value_chars=1000,
    )
    assert client.get("/settings/overview").json()["search_cache"]["entries"] >= 1

    cleared = client.post("/settings/search-cache/clear")
    assert cleared.status_code == 200, cleared.text
    body = cleared.json()
    assert body["cleared"] >= 1
    assert body["cache"]["entries"] == 0
    assert client.get("/settings/overview").json()["search_cache"]["entries"] == 0

    original = client.app.state.search_repo
    client.app.state.search_repo = None
    try:
        unavailable = client.post("/settings/search-cache/clear")
        assert unavailable.status_code == 409
        assert unavailable.json()["error"]["code"] == "search_cache_unavailable"
    finally:
        client.app.state.search_repo = original


def test_provider_test_safe_result_rate_limit_and_existing_endpoint(
    tmp_path: Path,
) -> None:
    client, providers = _provider_test_client(tmp_path)
    try:
        with client:
            assert login(client).status_code == 200
            result = client.post(
                "/settings/provider-test", json={"model_key": "alpha"}
            )
            assert result.status_code == 200, result.text
            body = result.json()
            assert set(body) == {
                "model_key",
                "ok",
                "code",
                "message",
                "latency_ms",
                "quota",
                "health",
            }
            assert body["model_key"] == "alpha"
            assert body["ok"] is True
            assert "sample" not in body
            assert body["quota"] == "unknown"
            assert isinstance(body["health"], dict)
            assert "Reply with the single word OK." not in json.dumps(body)

            limited = client.post(
                "/settings/provider-test", json={"model_key": "alpha"}
            )
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "rate_limited"
            retry_after = limited.headers.get("Retry-After")
            assert retry_after is not None
            assert 1 <= int(retry_after) <= 60

            # A different target has its own cooldown bucket.
            beta = client.post(
                "/settings/provider-test", json={"model_key": "beta"}
            )
            assert beta.status_code == 200, beta.text
            beta_body = beta.json()
            assert beta_body["ok"] is True
            assert "sample" not in beta_body
            assert "beta secret text" not in json.dumps(beta_body)

            # Existing intelligence route keeps its rapid-call behavior.
            first = client.post("/intelligence/models/alpha/test")
            second = client.post("/intelligence/models/alpha/test")
            assert first.status_code == 200
            assert second.status_code == 200
            assert first.json()["sample"] == "OK"

            # Validation and safe failure reasons.
            assert client.post(
                "/settings/provider-test", json={"model_key": "   "}
            ).status_code == 422
            assert client.post(
                "/settings/provider-test", json={"model_key": ""}
            ).status_code == 422
            assert client.post(
                "/settings/provider-test",
                json={"model_key": "alpha", "extra": True},
            ).status_code == 422
            ghost = client.post(
                "/settings/provider-test", json={"model_key": "ghost"}
            )
            assert ghost.status_code == 404
            assert ghost.json()["error"]["code"] == "model_not_found"

            providers["alpha"].error = ProviderTemporaryError()
            # Clear limiter to simulate a later allowed attempt.
            client.app.state.provider_test_limiter.reset()
            failed = client.post(
                "/settings/provider-test", json={"model_key": "alpha"}
            )
            assert failed.status_code == 200, failed.text
            failed_body = failed.json()
            assert failed_body["ok"] is False
            assert failed_body["code"] == "provider_unavailable"
            assert "sample" not in failed_body
            assert "Synthetic" not in failed_body["message"]
    finally:
        client.close()


def test_settings_responses_and_logs_do_not_leak_secrets(
    tmp_path: Path, caplog
) -> None:
    caplog.set_level(logging.DEBUG, logger="athena")
    client, _providers = _provider_test_client(tmp_path)
    try:
        with client:
            assert login(client).status_code == 200
            assert client.put(
                "/style-notes", json={"notes": ["Private style preference 987."]}
            ).status_code == 200
            updated = client.put(
                "/settings/preferences",
                json={"default_view": "today", "compact_mode": False},
            )
            assert updated.status_code == 200
            overview = client.get("/settings/overview")
            assert overview.status_code == 200
            combined = (
                updated.text
                + overview.text
                + client.post(
                    "/settings/provider-test", json={"model_key": "alpha"}
                ).text
                + client.post("/settings/checklist/dismiss").text
                + client.post("/settings/checklist/complete").text
                + client.post("/settings/timezone/confirm").text
                + client.post("/settings/search-cache/clear").text
            )
            assert DEFAULT_API_KEY not in combined
            assert DEFAULT_PASSWORD not in combined
            log_text = "\n".join(record.getMessage() for record in caplog.records)
            assert DEFAULT_API_KEY not in log_text
            assert DEFAULT_PASSWORD not in log_text
            assert "Private style preference 987." not in log_text
    finally:
        client.close()
