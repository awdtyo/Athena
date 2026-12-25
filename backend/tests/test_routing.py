"""Offline routing, fallback, override, cooldown and API behavior tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.db import Database
from backend.app.main import create_app
from backend.app.routing_heuristics import analyze_message, wants_web_search
from backend.llm.base import ProviderRateLimitError, ProviderTemporaryError
from backend.llm.registry import TASK_CATEGORIES, ModelRegistry
from backend.tests.helpers import (
    DEFAULT_API_KEY,
    MockProvider,
    PartialThenFailProvider,
    PartialThenHangProvider,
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
        },
        "gemini": {
            "label": "Gemini Test",
            "adapter": "openai_compatible",
            "base_url": "https://gemini.example.invalid/v1",
            "credential": "gemini_api_key",
            "enabled": True,
            "data_policy": "Synthetic test policy.",
            "warnings": ["Synthetic free-tier warning."],
        },
    }


def _model(
    key: str,
    *,
    priority: int = 10,
    tasks: list[str] | None = None,
    provider: str = "groq",
    capabilities: list[str] | None = None,
    enabled: bool = True,
    timeout_seconds: float = 1.0,
) -> dict[str, Any]:
    return {
        "key": key,
        "provider": provider,
        "model_id": f"vendor/{key}",
        "label": f"Model {key}",
        "description": "Synthetic routing test model.",
        "enabled": enabled,
        "billing": "free",
        "priority": priority,
        "timeout_seconds": timeout_seconds,
        "capabilities": (
            capabilities
            if capabilities is not None
            else ["text", "streaming", "tool_calling"]
        ),
        "tasks": tasks or ["everyday_conversation"],
        "warnings": [],
    }


def _write_registry(
    tmp_path: Path, models: list[dict[str, Any]]
) -> Path:
    path = tmp_path / "models-test.yaml"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "providers": _provider_defs(),
                "models": models,
            }
        ),
        encoding="utf-8",
    )
    return path


def _make_app(
    tmp_path: Path,
    registry_path: Path,
    providers: dict[str, Any] | None = None,
    **settings_overrides: Any,
):
    settings = make_settings(
        tmp_path, models_config_file=registry_path, **settings_overrides
    )
    registry = ModelRegistry.load(registry_path)
    app = create_app(
        settings=settings, model_registry=registry, providers=providers
    )
    return app, settings, registry


def _conversation(client: TestClient) -> str:
    assert login(client).status_code == 200
    return client.post("/conversations", json={}).json()["conversation"]["id"]


def _send_nonstream(
    client: TestClient, conversation_id: str, **extra: Any
):
    payload = {
        "content": "Synthetic question",
        "stream": False,
        **extra,
    }
    return client.post(
        f"/conversations/{conversation_id}/messages", json=payload
    )


def _parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.strip().split("\n\n"):
        event_name = None
        data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: ") :])
        if event_name is not None and data is not None:
            events.append((event_name, data))
    return events


def test_auto_route_priority_capability_and_disabled_filtering(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [
            _model(
                "alpha",
                priority=10,
                tasks=["everyday_conversation", "coding"],
            ),
            _model(
                "beta",
                priority=20,
                tasks=["everyday_conversation", "coding"],
                capabilities=["text", "streaming"],
            ),
            _model(
                "gamma",
                priority=30,
                enabled=False,
                tasks=["everyday_conversation"],
            ),
            _model("delta", priority=5, tasks=["tool_action_planning"]),
            _model(
                "epsilon",
                priority=50,
                capabilities=["text"],
                tasks=["everyday_conversation"],
            ),
        ],
    )
    providers = {
        key: MockProvider(name=key, model=key, chunks=[key])
        for key in ["alpha", "beta", "gamma", "delta", "epsilon"]
    }
    app, _, _ = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        router = app.state.model_router
        everyday = router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert [target.model_key for target in everyday.targets] == [
            "beta",
            "alpha",
        ]
        tool = router.plan_request(
            task_category="tool_action_planning",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert [target.model_key for target in tool.targets] == ["delta"]

        conversation_id = _conversation(client)
        response = _send_nonstream(client, conversation_id)
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] == "beta"
        assert assistant["model_key"] == "beta"
        assert assistant["provider_id"] == "groq"
        assert assistant["model_id"] == "vendor/beta"
        assert assistant["route_mode"] == "auto"
        assert assistant["task_category"] == "everyday_conversation"
        assert assistant["fallback_used"] is False
        assert providers["beta"].calls


def test_auto_fallback_is_bounded_and_keeps_one_turn(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [
            _model("first", priority=40),
            _model("second", priority=30),
            _model("third", priority=20),
            _model("fourth", priority=10),
        ],
    )
    providers = {
        "first": MockProvider(
            name="first", model="first", error=ProviderRateLimitError()
        ),
        "second": MockProvider(
            name="second", model="second", error=ProviderTemporaryError()
        ),
        "third": MockProvider(
            name="third", model="third", chunks=["third", " reply"]
        ),
        "fourth": MockProvider(
            name="fourth", model="fourth", chunks=["never"]
        ),
    }
    app, settings, _ = _make_app(
        tmp_path, registry_path, providers, routing_max_attempts=3
    )
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        response = _send_nonstream(client, conversation_id)
        assert response.status_code == 200
        body = response.json()
        assistant = body["assistant_message"]
        assert assistant["content"] == "third reply"
        assert assistant["model_key"] == "third"
        assert assistant["route_mode"] == "auto"
        assert assistant["fallback_used"] is True
        assert len(providers["first"].calls) == 1
        assert len(providers["second"].calls) == 1
        assert len(providers["third"].calls) == 1
        assert providers["fourth"].calls == []

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert [message["role"] for message in messages] == [
            "user",
            "assistant",
        ]
        assert messages[1]["content"] == "third reply"
        assert messages[1]["fallback_used"] is True

        intelligence = client.get("/intelligence").json()
        models = {
            model["key"]: model
            for model in intelligence["registry"]["models"]
        }
        assert models["first"]["health"]["status"] == "cooldown"
        assert models["first"]["health"]["quota"] == "unknown"
        assert (
            models["first"]["health"]["last_error_code"]
            == "provider_rate_limited"
        )
        assert models["second"]["availability_reason"] == "cooldown"
        assert models["third"]["health"]["status"] == "healthy"
        assert models["third"]["health"]["last_latency_ms"] >= 0
        assert models["third"]["health"]["last_success_at"] is not None
        assert models["fourth"]["health"]["status"] == "unknown"
        assert models["fourth"]["health"]["quota"] == "unknown"
        assert (
            intelligence["task_routes"]["everyday_conversation"][
                "available_model_keys"
            ]
            == ["third"]
        )
        assert settings.routing_max_attempts == 3


def test_max_attempts_stops_fallback_and_marks_single_error_row(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [
            _model("first", priority=40),
            _model("second", priority=30),
            _model("third", priority=20),
            _model("fourth", priority=10),
        ],
    )
    providers = {
        "first": MockProvider(
            name="first", model="first", error=ProviderRateLimitError()
        ),
        "second": MockProvider(
            name="second", model="second", error=ProviderRateLimitError()
        ),
        "third": MockProvider(
            name="third", model="third", error=ProviderRateLimitError()
        ),
        "fourth": MockProvider(
            name="fourth", model="fourth", chunks=["never"]
        ),
    }
    app, _, _ = _make_app(
        tmp_path, registry_path, providers, routing_max_attempts=2
    )
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        response = _send_nonstream(client, conversation_id)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "provider_rate_limited"
        assert len(providers["first"].calls) == 1
        assert len(providers["second"].calls) == 1
        assert providers["third"].calls == []
        assert providers["fourth"].calls == []
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert [message["role"] for message in messages] == [
            "user",
            "assistant",
        ]
        assistant = messages[1]
        assert assistant["status"] == "error"
        assert assistant["content"] == ""
        assert assistant["model_key"] == "second"
        assert assistant["fallback_used"] is True


def test_non_retryable_auth_skips_same_provider_but_tries_other_provider(
    tmp_path,
):
    registry_path = _write_registry(
        tmp_path,
        [
            _model("groq-first", priority=30, provider="groq"),
            _model("groq-second", priority=20, provider="groq"),
            _model("gemini-third", priority=10, provider="gemini"),
        ],
    )
    providers = {
        "groq-first": MockProvider(
            name="groq-first",
            model="groq-first",
            error=ProviderTemporaryError(),
        ),
        "groq-second": MockProvider(
            name="groq-second",
            model="groq-second",
            chunks=["wrong"],
        ),
        "gemini-third": MockProvider(
            name="gemini-third",
            model="gemini-third",
            chunks=["gemini"],
        ),
    }
    from backend.llm.base import ProviderAuthenticationError

    providers["groq-first"].error = ProviderAuthenticationError()
    app, _, _ = _make_app(
        tmp_path,
        registry_path,
        providers,
        gemini_api_key=SecretStr("AIzaSyntheticKey_1234567890abcd"),
    )
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        response = _send_nonstream(client, conversation_id)
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] == "gemini"
        assert assistant["model_key"] == "gemini-third"
        assert assistant["provider_id"] == "gemini"
        assert assistant["fallback_used"] is True
        assert len(providers["groq-first"].calls) == 1
        assert providers["groq-second"].calls == []
        assert len(providers["gemini-third"].calls) == 1


def test_timeout_non_streaming_discards_partial_and_falls_back(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [
            _model("first", priority=20, timeout_seconds=0.05),
            _model("second", priority=10),
        ],
    )
    providers = {
        "first": PartialThenHangProvider(name="first", model="first"),
        "second": MockProvider(
            name="second", model="second", chunks=["final"]
        ),
    }
    app, _, _ = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        response = _send_nonstream(client, conversation_id)
        assert response.status_code == 200
        assistant = response.json()["assistant_message"]
        assert assistant["content"] == "final"
        assert assistant["model_key"] == "second"
        assert assistant["fallback_used"] is True
        assert len(providers["first"].calls) == 1
        assert len(providers["second"].calls) == 1
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert messages[1]["content"] == "final"
        assert len(messages) == 2


def test_streaming_fallback_before_first_delta(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [_model("first", priority=20), _model("second", priority=10)],
    )
    providers = {
        "first": MockProvider(
            name="first", model="first", error=ProviderRateLimitError()
        ),
        "second": MockProvider(
            name="second", model="second", chunks=["hel", "lo"]
        ),
    }
    app, _, _ = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic stream", "stream": True},
        )
        assert response.status_code == 200
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == [
            "start",
            "delta",
            "delta",
            "done",
        ]
        done = events[-1][1]
        assistant = done["assistant_message"]
        assert assistant["content"] == "hello"
        assert assistant["model_key"] == "second"
        assert assistant["fallback_used"] is True
        assert providers["second"].calls


def test_streaming_partial_failure_does_not_fall_back(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [_model("first", priority=20), _model("second", priority=10)],
    )
    providers = {
        "first": PartialThenFailProvider(
            ProviderTemporaryError(), name="first", model="first"
        ),
        "second": MockProvider(
            name="second", model="second", chunks=["never"]
        ),
    }
    app, _, _ = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        response = client.post(
            f"/conversations/{conversation_id}/messages",
            json={"content": "Synthetic stream", "stream": True},
        )
        events = _parse_sse(response.text)
        assert [name for name, _ in events] == [
            "start",
            "delta",
            "error",
        ]
        error = events[-1][1]
        assert error["code"] == "provider_unavailable"
        assert error["assistant_message"]["content"] == "partial"
        assert error["assistant_message"]["status"] == "error"
        assert error["assistant_message"]["model_key"] == "first"
        assert error["assistant_message"]["fallback_used"] is False
        assert providers["second"].calls == []


def test_manual_temporary_and_conversation_override_precedence(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [_model("alpha", priority=20), _model("beta", priority=10)],
    )
    providers = {
        "alpha": MockProvider(name="alpha", model="alpha", chunks=["A"]),
        "beta": MockProvider(name="beta", model="beta", chunks=["B"]),
    }
    app, settings, registry = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        mode_response = client.put(
            "/intelligence/mode",
            json={"mode": "manual", "manual_model_key": "alpha"},
        )
        assert mode_response.status_code == 200
        assert mode_response.json()["mode"]["mode"] == "manual"

        assert _send_nonstream(client, conversation_id).json()[
            "assistant_message"
        ]["model_key"] == "alpha"

        temporary = _send_nonstream(
            client, conversation_id, temporary_model_key="beta"
        ).json()["assistant_message"]
        assert temporary["content"] == "B"
        assert temporary["model_key"] == "beta"
        assert temporary["route_mode"] == "temporary_override"

        reverted = _send_nonstream(client, conversation_id).json()[
            "assistant_message"
        ]
        assert reverted["content"] == "A"
        assert reverted["model_key"] == "alpha"
        assert reverted["route_mode"] == "manual"

        override = client.put(
            f"/conversations/{conversation_id}/override",
            json={"model_key": "beta"},
        )
        assert override.status_code == 200
        assert (
            override.json()["conversation"]["override_model_key"] == "beta"
        )
        conversation_override = _send_nonstream(
            client, conversation_id
        ).json()["assistant_message"]
        assert conversation_override["model_key"] == "beta"
        assert (
            conversation_override["route_mode"] == "conversation_override"
        )

        temporary_wins = _send_nonstream(
            client, conversation_id, temporary_model_key="alpha"
        ).json()["assistant_message"]
        assert temporary_wins["model_key"] == "alpha"
        assert temporary_wins["route_mode"] == "temporary_override"

        assert _send_nonstream(client, conversation_id).json()[
            "assistant_message"
        ]["model_key"] == "beta"

        cleared = client.put(
            f"/conversations/{conversation_id}/override",
            json={"model_key": None},
        )
        assert cleared.status_code == 200
        assert (
            cleared.json()["conversation"]["override_model_key"] is None
        )
        assert _send_nonstream(client, conversation_id).json()[
            "assistant_message"
        ]["model_key"] == "alpha"

    restarted = create_app(
        settings=settings,
        model_registry=registry,
        providers={
            "alpha": MockProvider(name="alpha", model="alpha", chunks=["A"]),
            "beta": MockProvider(name="beta", model="beta", chunks=["B"]),
        },
    )
    with TestClient(restarted) as client:
        login(client)
        intelligence = client.get("/intelligence").json()
        assert intelligence["mode"]["mode"] == "manual"
        assert intelligence["mode"]["manual_model_key"] == "alpha"


def test_explicit_unavailable_selection_fails_without_creating_turn(
    tmp_path,
):
    registry_path = _write_registry(
        tmp_path,
        [
            _model("alpha", priority=20),
            _model("beta", priority=10, tasks=["coding"]),
            _model("disabled-model", priority=30, enabled=False),
        ],
    )
    providers = {
        key: MockProvider(name=key, model=key, chunks=[key])
        for key in ["alpha", "beta", "disabled-model"]
    }
    app, _, _ = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        conversation_id = _conversation(client)

        manual = client.put(
            "/intelligence/mode",
            json={"mode": "manual", "manual_model_key": "disabled-model"},
        )
        assert manual.status_code == 409
        assert manual.json()["error"]["code"] == "model_unavailable"

        disabled = client.put(
            f"/conversations/{conversation_id}/override",
            json={"model_key": "disabled-model"},
        )
        assert disabled.status_code == 409
        unknown = client.put(
            f"/conversations/{conversation_id}/override",
            json={"model_key": "ghost"},
        )
        assert unknown.status_code == 422
        assert unknown.json()["error"]["code"] == "invalid_model_selection"

        temp_disabled = _send_nonstream(
            client,
            conversation_id,
            temporary_model_key="disabled-model",
        )
        assert temp_disabled.status_code == 409
        assert temp_disabled.json()["error"]["code"] == "model_unavailable"

        temp_wrong_task = _send_nonstream(
            client, conversation_id, temporary_model_key="beta"
        )
        assert temp_wrong_task.status_code == 409
        assert temp_wrong_task.json()["error"]["code"] == "model_unavailable"

        app.state.routing_repo.record_failure(
            "alpha", "provider_rate_limited", 60
        )
        temp_cooldown = _send_nonstream(
            client, conversation_id, temporary_model_key="alpha"
        )
        assert temp_cooldown.status_code == 409
        assert "cooling down" in temp_cooldown.json()["error"]["message"]

        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert messages == []


def test_cooldown_filters_and_persists_across_restart(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [_model("first", priority=20), _model("second", priority=10)],
    )
    providers = {
        "first": MockProvider(
            name="first", model="first", error=ProviderRateLimitError()
        ),
        "second": MockProvider(
            name="second", model="second", chunks=["second"]
        ),
    }
    app, settings, registry = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        conversation_id = _conversation(client)
        response = _send_nonstream(client, conversation_id)
        assert response.status_code == 200
        assert response.json()["assistant_message"]["model_key"] == "second"

    restarted = create_app(
        settings=settings,
        model_registry=registry,
        providers={
            "first": MockProvider(
                name="first", model="first", error=ProviderRateLimitError()
            ),
            "second": MockProvider(
                name="second", model="second", chunks=["second"]
            ),
        },
    )
    with TestClient(restarted) as client:
        plan = restarted.state.model_router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert [target.model_key for target in plan.targets] == ["second"]

        with Database(settings.database_path).connect() as conn:
            with conn:
                conn.execute(
                    "UPDATE model_health SET cooldown_until = ? WHERE model_key = ?",
                    ("2000-01-01T00:00:00+00:00", "first"),
                )
        plan_after = restarted.state.model_router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert [target.model_key for target in plan_after.targets] == [
            "first",
            "second",
        ]


def test_custom_task_route_persists_and_can_be_reset(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [_model("alpha", priority=20), _model("beta", priority=10)],
    )
    providers = {
        "alpha": MockProvider(name="alpha", model="alpha", chunks=["A"]),
        "beta": MockProvider(name="beta", model="beta", chunks=["B"]),
    }
    app, settings, registry = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        login(client)
        updated = client.put(
            "/intelligence/tasks/everyday_conversation",
            json={"model_keys": ["beta", "alpha"]},
        )
        assert updated.status_code == 200
        assert updated.json()["task_route"]["model_keys"] == [
            "beta",
            "alpha",
        ]
        plan = app.state.model_router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert [target.model_key for target in plan.targets] == [
            "beta",
            "alpha",
        ]
        invalid = client.put(
            "/intelligence/tasks/everyday_conversation",
            json={"model_keys": ["ghost"]},
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "invalid_task_route"
        missing_category = client.put(
            "/intelligence/tasks/unknown_category",
            json={"model_keys": []},
        )
        assert missing_category.status_code == 404
        assert (
            missing_category.json()["error"]["code"]
            == "task_category_not_found"
        )

    restarted = create_app(
        settings=settings,
        model_registry=registry,
        providers=providers,
    )
    with TestClient(restarted) as client:
        login(client)
        intelligence = client.get("/intelligence").json()
        route = intelligence["task_routes"]["everyday_conversation"]
        assert route["model_keys"] == ["beta", "alpha"]
        assert route["custom_model_keys"] == ["beta", "alpha"]
        reset = client.put(
            "/intelligence/tasks/everyday_conversation",
            json={"model_keys": []},
        )
        assert reset.status_code == 200
        assert reset.json()["task_route"]["model_keys"] == [
            "alpha",
            "beta",
        ]
        assert reset.json()["task_route"]["custom_model_keys"] is None


def test_model_test_action_is_mocked_bounded_and_safe(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [
            _model("alpha", priority=20),
            _model("disabled-model", priority=10, enabled=False),
        ],
    )
    alpha = MockProvider(name="alpha", model="alpha", chunks=["OK"])
    providers = {
        "alpha": alpha,
        "disabled-model": MockProvider(
            name="disabled-model", model="disabled-model"
        ),
    }
    app, _, _ = _make_app(tmp_path, registry_path, providers)
    with TestClient(app) as client:
        login(client)
        success = client.post("/intelligence/models/alpha/test")
        assert success.status_code == 200
        body = success.json()
        assert body["ok"] is True
        assert body["sample"] == "OK"
        assert body["quota"] == "unknown"
        assert body["health"]["status"] == "healthy"
        assert alpha.calls[0]["messages"] == [
            {"role": "user", "content": "Reply with the single word OK."}
        ]
        assert alpha.calls[0]["max_output_tokens"] <= 16
        assert alpha.calls[0]["temperature"] == 0.0

        unknown = client.post("/intelligence/models/ghost/test")
        assert unknown.status_code == 404
        assert unknown.json()["error"]["code"] == "model_not_found"

        disabled = client.post(
            "/intelligence/models/disabled-model/test"
        )
        assert disabled.status_code == 409
        assert disabled.json()["error"]["code"] == "model_unavailable"

        alpha.error = ProviderTemporaryError()
        failed = client.post("/intelligence/models/alpha/test")
        assert failed.status_code == 200
        result = failed.json()
        assert result["ok"] is False
        assert result["code"] == "provider_unavailable"
        assert result["quota"] == "unknown"
        assert result["health"]["status"] == "cooldown"
        assert result["health"]["last_error_code"] == "provider_unavailable"


def test_invalid_registry_degrades_without_crashing_auth(tmp_path):
    bad_registry = tmp_path / "broken-models.yaml"
    bad_registry.write_text("version: 1\nproviders: [\n", encoding="utf-8")
    settings = make_settings(tmp_path, models_config_file=bad_registry)
    app = create_app(settings=settings)
    with TestClient(app) as client:
        ready = client.get("/ready")
        assert ready.status_code == 503
        provider_check = ready.json()["checks"]["llm_provider"]
        assert provider_check["configured"] is False
        assert provider_check["reason"] == "invalid_model_registry"
        assert provider_check["provider"] == "groq"
        assert provider_check["model"] == "openai/gpt-oss-120b"

        assert login(client).status_code == 200
        intelligence = client.get("/intelligence")
        assert intelligence.status_code == 503
        assert intelligence.json()["error"]["code"] == "model_registry_invalid"

        created = client.post("/conversations", json={})
        assert created.status_code == 201
        conversation_id = created.json()["conversation"]["id"]
        response = _send_nonstream(client, conversation_id)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "model_registry_invalid"
        messages = client.get(
            f"/conversations/{conversation_id}/messages"
        ).json()["messages"]
        assert messages == []


def test_intelligence_payload_reflects_state_without_secrets(tmp_path):
    registry_path = _write_registry(
        tmp_path,
        [
            _model(
                "alpha",
                priority=20,
                provider="groq",
                tasks=list(TASK_CATEGORIES),
            ),
            _model(
                "beta",
                priority=10,
                provider="gemini",
                enabled=False,
                tasks=list(TASK_CATEGORIES),
            ),
        ],
    )
    settings = make_settings(
        tmp_path,
        models_config_file=registry_path,
        groq_api_key=SecretStr("gsk_synthetic_primary_123456"),
        gemini_api_key=SecretStr("AIzaSyntheticKey_1234567890abcd"),
    )
    registry = ModelRegistry.load(registry_path)
    app = create_app(settings=settings, model_registry=registry)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        response = client.get("/intelligence")
        assert response.status_code == 200
        body = response.json()
        serialized = json.dumps(body)
        for secret in (
            DEFAULT_API_KEY,
            "gsk_synthetic_primary_123456",
            "AIzaSyntheticKey_1234567890abcd",
            settings.auth_password_hash.get_secret_value(),
        ):
            assert secret not in serialized

        models = {
            model["key"]: model
            for model in body["registry"]["models"]
        }
        assert models["alpha"]["available"] is True
        assert models["alpha"]["configured"] is True
        assert models["alpha"]["health"]["status"] == "unknown"
        assert models["alpha"]["health"]["quota"] == "unknown"
        assert models["beta"]["available"] is False
        assert models["beta"]["availability_reason"] == "model_disabled"
        assert models["beta"]["configured"] is True
        assert models["beta"]["warnings"]

        providers = {
            provider["id"]: provider
            for provider in body["registry"]["providers"]
        }
        assert providers["groq"]["configured"] is True
        assert providers["gemini"]["configured"] is True
        assert "credential" not in providers["groq"]
        assert body["mode"]["mode"] == "auto"
        assert body["mode"]["manual_model_key"] is None
        assert body["task_categories"] == list(TASK_CATEGORIES)
        assert set(body["task_routes"]) == set(TASK_CATEGORIES)
        assert body["routing"]["max_attempts"] == 3
        assert body["routing"]["quota"] == "unknown"

        log_text = (settings.log_dir / "athena.log").read_text(
            encoding="utf-8"
        )
        assert "gsk_synthetic_primary_123456" not in log_text
        assert "AIzaSyntheticKey_1234567890abcd" not in log_text


def test_research_heuristics_recognize_explicit_web_search_intent():
    for content in (
        "Search the internet, particularly YouTube and give me the links.",
        "Search some videos online on YouTube and all about synth music.",
        "can you search the web for synthetic examples",
        "google the latest synthetic weather news",
        "browse online for a website link",
    ):
        hint = analyze_message(content)
        assert hint.task_category == "research_analysis", content
        assert "research" in hint.signals, content

    for content in ("hello", "thanks", "what do you think?"):
        hint = analyze_message(content)
        assert hint.task_category == "everyday_conversation", content
        assert hint.signals == (), content

    assert wants_web_search("Search the internet for synthetic links.") is True
    assert wants_web_search("can you google this for me") is True
    assert wants_web_search("browse the website and read the url") is True
    assert wants_web_search("please search my saved notes") is True
    assert wants_web_search("hello") is False
    assert wants_web_search("thanks") is False
    assert wants_web_search("what do you think?") is False
    assert wants_web_search("linked lists explained") is False
    assert wants_web_search("idk brainstorm more Research:") is False
