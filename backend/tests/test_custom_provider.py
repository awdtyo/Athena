"""Offline tests for the user-configured OpenAI-compatible provider."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend.app.custom_provider import (
    CustomProviderRecord,
    CustomProviderStore,
    custom_provider_public_payload,
    fetch_openai_models,
    normalize_base_url,
    normalize_model_id,
)
from backend.app.main import create_app
from backend.llm.base import TextDelta
from backend.llm.openai_compatible import OpenAICompatibleProvider
from backend.llm.registry import ModelRegistry
from backend.tests.helpers import login, make_settings

TEST_KEY = "synthetic-custom-secret-key-0123456789"


def _write_registry(tmp_path: Path) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "providers": {
                    "groq": {
                        "label": "Groq Test",
                        "adapter": "openai_compatible",
                        "base_url": "https://groq.example.invalid/v1",
                        "credential": "groq_api_key",
                        "enabled": True,
                        "data_policy": "Synthetic test policy.",
                        "warnings": [],
                    }
                },
                "models": [
                    {
                        "key": "groq-default",
                        "provider": "groq",
                        "model_id": "vendor/default",
                        "label": "Groq Default",
                        "description": "Synthetic default model.",
                        "enabled": True,
                        "billing": "free",
                        "priority": 10,
                        "timeout_seconds": 2.0,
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
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


def _sse_text(text: str) -> bytes:
    chunks = [
        {"choices": [{"delta": {"content": text}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]
    return b"".join(
        f"data: {json.dumps(chunk)}\n\n".encode("utf-8") for chunk in chunks
    ) + b"data: [DONE]\n\n"


def _mock_transport(
    requests_seen: list[httpx.Request],
    payloads_seen: list[dict[str, Any]],
    *,
    fallback_max_tokens: bool = True,
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        if request.method == "GET" and request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "synthetic-model-a"},
                        {"id": "synthetic-model-b"},
                        {"id": "synthetic-model-a"},
                    ]
                },
            )
        if request.method == "POST" and request.url.path.endswith(
            "/chat/completions"
        ):
            body = json.loads(request.content.decode("utf-8"))
            payloads_seen.append(body)
            if fallback_max_tokens and "max_completion_tokens" in body:
                return httpx.Response(
                    400, json={"error": {"message": "Synthetic unsupported field"}}
                )
            if not fallback_max_tokens:
                return httpx.Response(400, json={"error": {"message": "bad"}})
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=_sse_text("OK"),
            )
        return httpx.Response(404, json={"error": {"message": "not found"}})

    return httpx.MockTransport(handler)


def _make_app(tmp_path: Path, transport: httpx.AsyncBaseTransport | None = None):
    registry_path = _write_registry(tmp_path)
    settings = make_settings(tmp_path, models_config_file=registry_path)
    registry = ModelRegistry.load(registry_path)
    app = create_app(
        settings=settings,
        model_registry=registry,
        custom_provider_transport=transport,
    )
    return app, settings


def test_store_round_trip_permissions_and_public_payload(tmp_path):
    path = tmp_path / "credentials" / "custom_provider.json"
    store = CustomProviderStore(path)
    assert store.load() is None
    assert custom_provider_public_payload(None)["configured"] is False

    record = CustomProviderRecord(
        base_url="https://provider.example/v1",
        model_id="vendor/model",
        label="Vendor Model",
        api_key=TEST_KEY,
        timeout_seconds=45.0,
        supports_tool_calling=True,
        updated_at="2026-01-01T00:00:00+00:00",
    )
    store.save(record)
    assert path.exists()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    raw = path.read_text(encoding="utf-8")
    assert TEST_KEY in raw
    assert store.load() == record
    assert TEST_KEY not in repr(record)

    public = custom_provider_public_payload(record)
    assert public["configured"] is True
    assert public["api_key_configured"] is True
    assert public["supports_tool_calling"] is True
    assert TEST_KEY not in json.dumps(public)

    assert store.delete() is True
    assert store.delete() is False
    assert store.load() is None


def test_store_invalid_json_does_not_crash(tmp_path):
    path = tmp_path / "credentials" / "custom_provider.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not-json", encoding="utf-8")
    store = CustomProviderStore(path)
    assert store.load() is None


def test_validation_rejects_bad_base_url_and_model_id():
    for value in [
        "not-a-url",
        "ftp://provider.example/v1",
        "https://user:pass@provider.example/v1",
        "https://provider.example/v1?x=1",
        "https://provider.example/v1#frag",
        "https://provider.example/v1/with space",
    ]:
        try:
            normalize_base_url(value)
        except Exception as exc:  # noqa: BLE001
            assert getattr(exc, "code", None) == "invalid_base_url"
        else:
            raise AssertionError(f"expected invalid base url for {value!r}")
    assert normalize_base_url(" http://127.0.0.1:8080/v1/ ") == "http://127.0.0.1:8080/v1"
    try:
        normalize_model_id("bad model id")
    except Exception as exc:  # noqa: BLE001
        assert getattr(exc, "code", None) == "invalid_model_id"
    else:
        raise AssertionError("expected invalid model id")


def test_fetch_models_uses_bearer_key_and_handles_errors():
    requests_seen: list[httpx.Request] = []
    payloads: list[dict[str, Any]] = []
    transport = _mock_transport(requests_seen, payloads)
    import asyncio

    models = asyncio.run(
        fetch_openai_models(
            "https://provider.example/v1", TEST_KEY, transport=transport
        )
    )
    assert models == ["synthetic-model-a", "synthetic-model-b"]
    assert requests_seen[0].url == "https://provider.example/v1/models"
    assert requests_seen[0].headers["authorization"] == f"Bearer {TEST_KEY}"


def test_provider_400_falls_back_to_max_tokens_once():
    requests_seen: list[httpx.Request] = []
    payloads: list[dict[str, Any]] = []
    provider = OpenAICompatibleProvider(
        name="custom-openai",
        api_key=TEST_KEY,
        model="synthetic-model",
        base_url="https://provider.example/v1",
        timeout_seconds=2.0,
        connect_timeout_seconds=1.0,
        max_output_tokens=64,
        temperature=0.0,
        transport=_mock_transport(requests_seen, payloads),
    )

    async def collect():
        return [
            event
            async for event in provider.stream_chat_events(
                [{"role": "user", "content": "Say OK"}],
                max_output_tokens=16,
                temperature=0.0,
            )
        ]

    import asyncio

    events = asyncio.run(collect())
    assert [event.text for event in events if isinstance(event, TextDelta)] == ["OK"]
    assert len(requests_seen) == 2
    assert "max_completion_tokens" in payloads[0]
    assert "max_completion_tokens" not in payloads[1]
    assert "max_tokens" in payloads[1]


def test_custom_provider_api_lifecycle_routing_and_no_key_exposure(tmp_path):
    requests_seen: list[httpx.Request] = []
    payloads: list[dict[str, Any]] = []
    transport = _mock_transport(requests_seen, payloads)
    app, settings = _make_app(tmp_path, transport)

    with TestClient(app) as client:
        assert client.get("/intelligence/custom-provider").status_code == 401
        assert login(client).status_code == 200

        missing = client.get("/intelligence/custom-provider")
        assert missing.status_code == 200
        assert missing.json()["custom_provider"]["configured"] is False

        saved = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://provider.example/v1/",
                "model_id": "synthetic-model",
                "label": "Synthetic Custom",
                "api_key": TEST_KEY,
                "timeout_seconds": 25,
                "supports_tool_calling": True,
            },
        )
        assert saved.status_code == 200
        data = saved.json()["custom_provider"]
        assert data["configured"] is True
        assert data["base_url"] == "https://provider.example/v1"
        assert data["model_key"] == "custom-openai"
        assert data["api_key_configured"] is True
        assert TEST_KEY not in saved.text
        assert settings.custom_provider_file.exists()
        assert stat.S_IMODE(settings.custom_provider_file.stat().st_mode) == 0o600

        fetched = client.post(
            "/intelligence/custom-provider/fetch-models",
            json={"base_url": "https://provider.example/v1"},
        )
        assert fetched.status_code == 200
        assert fetched.json()["models"] == [
            "synthetic-model-a",
            "synthetic-model-b",
        ]
        assert TEST_KEY not in fetched.text
        assert requests_seen[-1].headers["authorization"] == f"Bearer {TEST_KEY}"

        changed_url_without_key = client.post(
            "/intelligence/custom-provider/fetch-models",
            json={"base_url": "https://other.example/v1"},
        )
        assert changed_url_without_key.status_code == 422
        assert changed_url_without_key.json()["error"]["code"] == "api_key_required"

        intelligence = client.get("/intelligence").json()
        model = next(
            item
            for item in intelligence["registry"]["models"]
            if item["key"] == "custom-openai"
        )
        assert model["available"] is True
        assert "tool_calling" in model["capabilities"]
        assert intelligence["task_routes"]["everyday_conversation"]["model_keys"] == [
            "groq-default"
        ]
        provider = next(
            item
            for item in intelligence["registry"]["providers"]
            if item["id"] == "custom-openai"
        )
        assert provider["configured"] is True
        assert TEST_KEY not in json.dumps(intelligence)

        router = app.state.model_router
        auto_plan = router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert auto_plan.targets[0].model_key == "groq-default"
        assert all(
            target.model_key != "custom-openai" for target in auto_plan.targets
        )

        manual = client.put(
            "/intelligence/mode",
            json={"mode": "manual", "manual_model_key": "custom-openai"},
        )
        assert manual.status_code == 200
        assert manual.json()["mode"]["manual_model_key"] == "custom-openai"
        explicit_plan = router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert explicit_plan.targets[0].model_key == "custom-openai"

        tested = client.post("/intelligence/models/custom-openai/test")
        assert tested.status_code == 200
        result = tested.json()
        assert result["ok"] is True
        assert TEST_KEY not in tested.text
        assert len(payloads) == 2
        assert payloads[0]["model"] == "synthetic-model"

        updated = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://provider.example/v1",
                "model_id": "synthetic-model-2",
                "timeout_seconds": 30,
            },
        )
        assert updated.status_code == 200
        assert updated.json()["custom_provider"]["model_id"] == "synthetic-model-2"
        assert updated.json()["custom_provider"]["supports_tool_calling"] is False

        changed_url = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://other.example/v1",
                "model_id": "synthetic-model-2",
            },
        )
        assert changed_url.status_code == 422
        assert changed_url.json()["error"]["code"] == "api_key_required"

        removed = client.delete("/intelligence/custom-provider")
        assert removed.status_code == 200
        assert removed.json()["custom_provider"]["configured"] is False
        assert not settings.custom_provider_file.exists()
        after = client.get("/intelligence").json()
        assert all(
            item["id"] != "custom-openai"
            for item in after["registry"]["providers"]
        )
        assert all(
            item["key"] != "custom-openai"
            for item in after["registry"]["models"]
        )
        assert after["mode"]["mode"] == "auto"
        assert after["mode"]["manual_model_key"] is None


def test_saved_custom_provider_loads_on_startup(tmp_path):
    transport = _mock_transport([], [])
    app, settings = _make_app(tmp_path, transport)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        response = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://provider.example/v1",
                "model_id": "synthetic-model",
                "api_key": TEST_KEY,
            },
        )
        assert response.status_code == 200

    restarted_app = create_app(
        settings=settings,
        model_registry=ModelRegistry.load(settings.models_config_file),
        custom_provider_transport=transport,
    )
    with TestClient(restarted_app) as client:
        assert login(client).status_code == 200
        payload = client.get("/intelligence/custom-provider").json()
        assert payload["custom_provider"]["configured"] is True
        assert payload["custom_provider"]["model_id"] == "synthetic-model"
        intelligence = client.get("/intelligence").json()
        assert any(
            model["key"] == "custom-openai" and model["available"]
            for model in intelligence["registry"]["models"]
        )
