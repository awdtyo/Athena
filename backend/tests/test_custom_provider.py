"""Offline tests for user-configured OpenAI-compatible connections and models."""

from __future__ import annotations

import asyncio
import json
import stat
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend.app.custom_provider import (
    CUSTOM_MODEL_KEY,
    CUSTOM_PROVIDER_ID,
    CustomConnection,
    CustomModel,
    CustomProviderConfig,
    CustomProviderRecord,
    CustomProviderStore,
    custom_provider_public_payload,
    fetch_openai_models,
    config_from_record,
    normalize_base_url,
    normalize_model_id,
    record_from_config,
)
from backend.app.main import create_app
from backend.llm.base import TextDelta
from backend.llm.openai_compatible import OpenAICompatibleProvider
from backend.llm.registry import ModelRegistry
from backend.tests.helpers import login, make_settings

TEST_KEY = "synthetic-custom-secret-key-0123456789"
TEST_KEY_TWO = "synthetic-custom-secret-key-two-9876543210"
TEST_KEY_REPLACEMENT = "synthetic-custom-secret-key-replacement-55555"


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


def _sample_config() -> CustomProviderConfig:
    return CustomProviderConfig(
        connections=(
            CustomConnection(
                id="custom-openai-a",
                name="Provider A",
                base_url="https://a.example/v1",
                api_key=TEST_KEY,
                created_at="2026-01-01T00:00:00+00:00",
                updated_at="2026-01-01T00:00:00+00:00",
            ),
            CustomConnection(
                id="custom-openai-b",
                name="Provider B",
                base_url="https://b.example/v1",
                api_key=TEST_KEY_TWO,
                created_at="2026-01-01T00:00:01+00:00",
                updated_at="2026-01-01T00:00:01+00:00",
            ),
        ),
        models=(
            CustomModel(
                key="custom-model-a",
                connection_id="custom-openai-a",
                model_id="vendor/model-a",
                label="Vendor Model A",
                timeout_seconds=45.0,
                supports_tool_calling=True,
                created_at="2026-01-01T00:00:02+00:00",
                updated_at="2026-01-01T00:00:02+00:00",
            ),
            CustomModel(
                key="custom-model-b",
                connection_id="custom-openai-b",
                model_id="vendor/model-b",
                label="Vendor Model B",
                timeout_seconds=30.0,
                supports_tool_calling=False,
                created_at="2026-01-01T00:00:03+00:00",
                updated_at="2026-01-01T00:00:03+00:00",
            ),
        ),
    )


def test_store_round_trip_permissions_and_public_payload(tmp_path):
    path = tmp_path / "credentials" / "custom_provider.json"
    store = CustomProviderStore(path)
    assert store.load() is None
    assert custom_provider_public_payload(None)["configured"] is False

    config = _sample_config()
    store.save(config)
    assert path.exists()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    raw = path.read_text(encoding="utf-8")
    assert TEST_KEY in raw
    assert TEST_KEY_TWO in raw
    assert store.load() == config
    assert TEST_KEY not in repr(config)
    assert TEST_KEY not in repr(config.connections[0])
    assert TEST_KEY_TWO not in repr(config.connections[1])

    public = custom_provider_public_payload(config)
    assert public["configured"] is True
    assert public["api_key_configured"] is True
    assert len(public["connections"]) == 2
    assert len(public["models"]) == 2
    assert public["connections"][0]["model_count"] == 1
    assert public["connections"][1]["model_count"] == 1
    assert public["model_key"] == "custom-model-a"
    assert public["supports_tool_calling"] is True
    serialized = json.dumps(public)
    assert TEST_KEY not in serialized
    assert TEST_KEY_TWO not in serialized

    assert store.delete() is True
    assert store.delete() is False
    assert store.load() is None


def test_store_legacy_record_save_is_supported(tmp_path):
    path = tmp_path / "credentials" / "custom_provider.json"
    store = CustomProviderStore(path)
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
    config = store.load()
    assert config is not None
    connection = config.connection(CUSTOM_PROVIDER_ID)
    assert connection is not None
    assert connection.base_url == "https://provider.example/v1"
    model = config.model(CUSTOM_MODEL_KEY)
    assert model is not None
    assert model.model_id == "vendor/model"
    assert config == config_from_record(record)
    projected = record_from_config(config, model)
    assert projected is not None
    assert projected.base_url == record.base_url
    assert projected.model_id == record.model_id
    assert projected.api_key == record.api_key
    assert projected.connection_name == "provider.example"
    assert TEST_KEY not in repr(record)


def test_store_migrates_legacy_v1_preserving_custom_model(tmp_path):
    path = tmp_path / "credentials" / "custom_provider.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "base_url": "https://legacy.example/v1",
                "model_id": "vendor/legacy-model",
                "label": "Legacy Custom",
                "api_key": TEST_KEY,
                "timeout_seconds": 42.0,
                "supports_tool_calling": True,
                "updated_at": "2025-12-01T12:00:00+00:00",
            }
        ),
        encoding="utf-8",
    )
    store = CustomProviderStore(path)
    config = store.load()
    assert config is not None
    assert len(config.connections) == 1
    connection = config.connection(CUSTOM_PROVIDER_ID)
    assert connection is not None
    assert connection.name == "legacy.example"
    assert connection.base_url == "https://legacy.example/v1"
    assert connection.created_at == "2025-12-01T12:00:00+00:00"
    model = config.model(CUSTOM_MODEL_KEY)
    assert model is not None
    assert model.connection_id == CUSTOM_PROVIDER_ID
    assert model.model_id == "vendor/legacy-model"
    assert model.label == "Legacy Custom"
    assert model.timeout_seconds == 42.0
    assert model.supports_tool_calling is True
    assert model.created_at == "2025-12-01T12:00:00+00:00"

    migrated = json.loads(path.read_text(encoding="utf-8"))
    assert migrated["version"] == 2
    assert migrated["connections"][0]["id"] == CUSTOM_PROVIDER_ID
    assert migrated["models"][0]["key"] == CUSTOM_MODEL_KEY
    assert migrated["connections"][0]["api_key"] == TEST_KEY
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert store.load() == config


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

    events = asyncio.run(collect())
    assert [event.text for event in events if isinstance(event, TextDelta)] == ["OK"]
    assert len(requests_seen) == 2
    assert "max_completion_tokens" in payloads[0]
    assert "max_completion_tokens" not in payloads[1]
    assert "max_tokens" in payloads[1]


def test_custom_provider_api_multi_connection_models_routing_and_secret_safety(
    tmp_path,
):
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

        created_a = client.post(
            "/intelligence/custom-provider/connections",
            json={
                "name": "Provider A",
                "base_url": "https://a.example/v1/",
                "api_key": TEST_KEY,
            },
        )
        assert created_a.status_code == 200
        assert TEST_KEY not in created_a.text
        connection_a = created_a.json()["custom_provider"]["connections"][0]
        connection_a_id = connection_a["id"]
        assert connection_a_id.startswith("custom-openai-")
        assert connection_a["base_url"] == "https://a.example/v1"
        assert connection_a["name"] == "Provider A"
        assert connection_a["api_key_configured"] is True

        created_b = client.post(
            "/intelligence/custom-provider/connections",
            json={
                "name": "Provider B",
                "base_url": "https://b.example/v1",
                "api_key": TEST_KEY_TWO,
            },
        )
        assert created_b.status_code == 200
        connection_b_id = created_b.json()["custom_provider"]["connections"][1][
            "id"
        ]

        models_a = [
            "model-a1",
            "model-a2",
            "model-a3",
            "model-a4",
            "model-a5",
        ]
        models_b = [f"model-b{index}" for index in range(1, 7)]
        added_a = client.post(
            f"/intelligence/custom-provider/connections/{connection_a_id}/models",
            json={
                "model_ids": models_a,
                "timeout_seconds": 25,
                "supports_tool_calling": True,
            },
        )
        assert added_a.status_code == 200
        added_b = client.post(
            f"/intelligence/custom-provider/connections/{connection_b_id}/models",
            json={"model_ids": models_b},
        )
        assert added_b.status_code == 200
        data = added_b.json()["custom_provider"]
        assert data["configured"] is True
        assert len(data["connections"]) == 2
        assert len(data["models"]) == 11
        assert len({model["key"] for model in data["models"]}) == 11
        assert all(
            model["label"] == model["model_id"] for model in data["models"]
        )
        assert TEST_KEY not in added_b.text
        assert TEST_KEY_TWO not in added_b.text
        assert settings.custom_provider_file.exists()
        assert (
            stat.S_IMODE(settings.custom_provider_file.stat().st_mode) == 0o600
        )
        stored = json.loads(
            settings.custom_provider_file.read_text(encoding="utf-8")
        )
        assert stored["version"] == 2
        stored_keys = {item["api_key"] for item in stored["connections"]}
        assert stored_keys == {TEST_KEY, TEST_KEY_TWO}

        duplicate = client.post(
            f"/intelligence/custom-provider/connections/{connection_a_id}/models",
            json={"model_ids": ["model-a1"]},
        )
        assert duplicate.status_code == 422
        assert duplicate.json()["error"]["code"] == "model_already_configured"

        fetched = client.post(
            "/intelligence/custom-provider/fetch-models",
            json={
                "base_url": "https://a.example/v1",
                "connection_id": connection_a_id,
            },
        )
        assert fetched.status_code == 200
        assert fetched.json()["models"] == [
            "synthetic-model-a",
            "synthetic-model-b",
        ]
        assert TEST_KEY not in fetched.text
        assert requests_seen[-1].headers["authorization"] == f"Bearer {TEST_KEY}"

        fetched_new_key = client.post(
            "/intelligence/custom-provider/fetch-models",
            json={
                "base_url": "https://a.example/v1",
                "connection_id": connection_a_id,
                "api_key": TEST_KEY_REPLACEMENT,
            },
        )
        assert fetched_new_key.status_code == 200
        assert (
            requests_seen[-1].headers["authorization"]
            == f"Bearer {TEST_KEY_REPLACEMENT}"
        )

        changed_url_without_key = client.post(
            "/intelligence/custom-provider/fetch-models",
            json={
                "base_url": "https://other.example/v1",
                "connection_id": connection_a_id,
            },
        )
        assert changed_url_without_key.status_code == 422
        assert (
            changed_url_without_key.json()["error"]["code"] == "api_key_required"
        )

        intelligence = client.get("/intelligence").json()
        custom_models = [
            item
            for item in intelligence["registry"]["models"]
            if item["billing"] == "custom"
        ]
        assert len(custom_models) == 11
        assert all(item["available"] is True for item in custom_models)
        model_a1 = next(
            item for item in custom_models if item["model_id"] == "model-a1"
        )
        model_b1 = next(
            item for item in custom_models if item["model_id"] == "model-b1"
        )
        assert model_a1["timeout_seconds"] == 25.0
        assert "tool_calling" in model_a1["capabilities"]
        assert model_b1["timeout_seconds"] == 30.0
        assert "tool_calling" not in model_b1["capabilities"]
        provider_ids = {
            item["id"] for item in intelligence["registry"]["providers"]
        }
        assert connection_a_id in provider_ids
        assert connection_b_id in provider_ids
        assert intelligence["task_routes"]["everyday_conversation"]["model_keys"] == [
            "groq-default"
        ]
        assert TEST_KEY not in json.dumps(intelligence)
        assert TEST_KEY_TWO not in json.dumps(intelligence)

        router = app.state.model_router
        auto_plan = router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert auto_plan.targets[0].model_key == "groq-default"
        custom_keys = {item["key"] for item in custom_models}
        assert all(
            target.model_key not in custom_keys for target in auto_plan.targets
        )

        manual = client.put(
            "/intelligence/mode",
            json={"mode": "manual", "manual_model_key": model_a1["key"]},
        )
        assert manual.status_code == 200
        assert manual.json()["mode"]["manual_model_key"] == model_a1["key"]
        explicit_plan = router.plan_request(
            task_category="everyday_conversation",
            temporary_model_key=None,
            conversation_override_key=None,
        )
        assert explicit_plan.targets[0].model_key == model_a1["key"]

        tested = client.post(
            f"/intelligence/models/{model_a1['key']}/test"
        )
        assert tested.status_code == 200
        result = tested.json()
        assert result["ok"] is True
        assert TEST_KEY not in tested.text
        assert payloads[-1]["model"] == "model-a1"


def test_custom_provider_api_partial_edits_keys_and_model_updates(tmp_path):
    requests_seen: list[httpx.Request] = []
    payloads: list[dict[str, Any]] = []
    transport = _mock_transport(requests_seen, payloads)
    app, _settings = _make_app(tmp_path, transport)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        connection_id = client.post(
            "/intelligence/custom-provider/connections",
            json={
                "name": "Original",
                "base_url": "https://provider.example/v1",
                "api_key": TEST_KEY,
            },
        ).json()["custom_provider"]["connections"][0]["id"]
        added = client.post(
            f"/intelligence/custom-provider/connections/{connection_id}/models",
            json={"model_ids": ["synthetic-model"], "supports_tool_calling": True},
        )
        assert added.status_code == 200
        model_key = added.json()["custom_provider"]["models"][0]["key"]

        renamed = client.put(
            f"/intelligence/custom-provider/connections/{connection_id}",
            json={"name": "Renamed"},
        )
        assert renamed.status_code == 200
        connection = renamed.json()["custom_provider"]["connections"][0]
        assert connection["name"] == "Renamed"
        assert connection["api_key_configured"] is True
        assert TEST_KEY not in renamed.text

        still_saved_key = client.post(
            "/intelligence/custom-provider/fetch-models",
            json={
                "base_url": "https://provider.example/v1",
                "connection_id": connection_id,
            },
        )
        assert still_saved_key.status_code == 200
        assert requests_seen[-1].headers["authorization"] == f"Bearer {TEST_KEY}"

        replaced_key = client.put(
            f"/intelligence/custom-provider/connections/{connection_id}",
            json={"api_key": TEST_KEY_REPLACEMENT},
        )
        assert replaced_key.status_code == 200
        assert TEST_KEY_REPLACEMENT not in replaced_key.text
        after_replace = client.post(
            "/intelligence/custom-provider/fetch-models",
            json={
                "base_url": "https://provider.example/v1",
                "connection_id": connection_id,
            },
        )
        assert after_replace.status_code == 200
        assert (
            requests_seen[-1].headers["authorization"]
            == f"Bearer {TEST_KEY_REPLACEMENT}"
        )

        updated_model = client.put(
            f"/intelligence/custom-provider/models/{model_key}",
            json={
                "label": "Renamed Model",
                "timeout_seconds": 55,
                "supports_tool_calling": False,
            },
        )
        assert updated_model.status_code == 200
        model = updated_model.json()["custom_provider"]["models"][0]
        assert model["label"] == "Renamed Model"
        assert model["timeout_seconds"] == 55.0
        assert model["supports_tool_calling"] is False

        registry_models = client.get("/intelligence").json()["registry"]["models"]
        registry_model = next(
            item for item in registry_models if item["key"] == model_key
        )
        assert registry_model["label"] == "Renamed Model"
        assert registry_model["timeout_seconds"] == 55.0
        assert "tool_calling" not in registry_model["capabilities"]

        legacy_updated = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://provider.example/v1",
                "model_id": "synthetic-model-legacy",
                "api_key": TEST_KEY_REPLACEMENT,
                "timeout_seconds": 30,
            },
        )
        assert legacy_updated.status_code == 200
        legacy_data = legacy_updated.json()["custom_provider"]
        legacy_connection = next(
            item
            for item in legacy_data["connections"]
            if item["id"] == CUSTOM_PROVIDER_ID
        )
        assert legacy_connection["base_url"] == "https://provider.example/v1"
        legacy_model = next(
            item
            for item in legacy_data["models"]
            if item["model_id"] == "synthetic-model-legacy"
        )
        assert legacy_model["key"] == CUSTOM_MODEL_KEY
        assert legacy_model["supports_tool_calling"] is False
        assert legacy_data["api_key_configured"] is True
        assert TEST_KEY_REPLACEMENT not in legacy_updated.text

        legacy_no_key = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://provider.example/v1",
                "model_id": "synthetic-model-legacy",
            },
        )
        assert legacy_no_key.status_code == 200
        assert any(
            item["key"] == CUSTOM_MODEL_KEY
            and item["model_id"] == "synthetic-model-legacy"
            for item in legacy_no_key.json()["custom_provider"]["models"]
        )

        changed_url = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://other.example/v1",
                "model_id": "synthetic-model-legacy",
            },
        )
        assert changed_url.status_code == 422
        assert changed_url.json()["error"]["code"] == "api_key_required"

        changed_url_with_key = client.put(
            "/intelligence/custom-provider",
            json={
                "base_url": "https://other.example/v1",
                "model_id": "synthetic-model-legacy",
                "api_key": TEST_KEY_TWO,
            },
        )
        assert changed_url_with_key.status_code == 200
        assert TEST_KEY_TWO not in changed_url_with_key.text


def test_custom_provider_removal_cleans_manual_task_routes_and_overrides(tmp_path):
    transport = _mock_transport([], [])
    app, settings = _make_app(tmp_path, transport)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        connection_one = client.post(
            "/intelligence/custom-provider/connections",
            json={
                "name": "One",
                "base_url": "https://one.example/v1",
                "api_key": TEST_KEY,
            },
        ).json()["custom_provider"]["connections"][0]["id"]
        connection_two = client.post(
            "/intelligence/custom-provider/connections",
            json={
                "name": "Two",
                "base_url": "https://two.example/v1",
                "api_key": TEST_KEY_TWO,
            },
        ).json()["custom_provider"]["connections"][1]["id"]
        models_one = client.post(
            f"/intelligence/custom-provider/connections/{connection_one}/models",
            json={"model_ids": ["model-one-a", "model-one-b"]},
        ).json()["custom_provider"]["models"]
        key_one_a = models_one[0]["key"]
        key_one_b = models_one[1]["key"]
        added_two = client.post(
            f"/intelligence/custom-provider/connections/{connection_two}/models",
            json={"model_ids": ["model-two-a"]},
        )
        key_two_a = added_two.json()["custom_provider"]["models"][-1]["key"]

        assert client.put(
            "/intelligence/mode",
            json={"mode": "manual", "manual_model_key": key_one_a},
        ).status_code == 200
        assert client.put(
            "/intelligence/tasks/everyday_conversation",
            json={"model_keys": ["groq-default", key_one_a]},
        ).status_code == 200

        conversation_one = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        conversation_two = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        assert client.put(
            f"/conversations/{conversation_one}/override",
            json={"model_key": key_one_a},
        ).status_code == 200
        assert client.put(
            f"/conversations/{conversation_two}/override",
            json={"model_key": key_two_a},
        ).status_code == 200

        removed_model = client.delete(
            f"/intelligence/custom-provider/models/{key_one_a}"
        )
        assert removed_model.status_code == 200
        intelligence = client.get("/intelligence").json()
        assert intelligence["mode"]["mode"] == "auto"
        assert intelligence["mode"]["manual_model_key"] is None
        assert intelligence["task_routes"]["everyday_conversation"]["model_keys"] == [
            "groq-default"
        ]
        conversation = client.get(
            f"/conversations/{conversation_one}"
        ).json()["conversation"]
        assert conversation["override_model_key"] is None
        conversation_kept = client.get(
            f"/conversations/{conversation_two}"
        ).json()["conversation"]
        assert conversation_kept["override_model_key"] == key_two_a
        assert any(
            model["key"] == key_one_b
            for model in intelligence["registry"]["models"]
        )

        removed_connection = client.delete(
            f"/intelligence/custom-provider/connections/{connection_two}"
        )
        assert removed_connection.status_code == 200
        data = removed_connection.json()["custom_provider"]
        assert [item["id"] for item in data["connections"]] == [connection_one]
        assert all(item["key"] != key_two_a for item in data["models"])
        conversation_cleared = client.get(
            f"/conversations/{conversation_two}"
        ).json()["conversation"]
        assert conversation_cleared["override_model_key"] is None

        removed_all = client.delete("/intelligence/custom-provider")
        assert removed_all.status_code == 200
        assert removed_all.json()["custom_provider"]["configured"] is False
        assert not settings.custom_provider_file.exists()
        after = client.get("/intelligence").json()
        assert all(
            item["billing"] != "custom"
            for item in after["registry"]["models"]
        )


def test_saved_custom_provider_loads_on_startup(tmp_path):
    transport = _mock_transport([], [])
    app, settings = _make_app(tmp_path, transport)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        connection_id = client.post(
            "/intelligence/custom-provider/connections",
            json={
                "name": "Persisted",
                "base_url": "https://provider.example/v1",
                "api_key": TEST_KEY,
            },
        ).json()["custom_provider"]["connections"][0]["id"]
        added = client.post(
            f"/intelligence/custom-provider/connections/{connection_id}/models",
            json={"model_ids": ["synthetic-model-a", "synthetic-model-b"]},
        )
        assert added.status_code == 200
        model_keys = {
            item["key"] for item in added.json()["custom_provider"]["models"]
        }

    restarted_app = create_app(
        settings=settings,
        model_registry=ModelRegistry.load(settings.models_config_file),
        custom_provider_transport=transport,
    )
    with TestClient(restarted_app) as client:
        assert login(client).status_code == 200
        payload = client.get("/intelligence/custom-provider").json()
        data = payload["custom_provider"]
        assert data["configured"] is True
        assert len(data["connections"]) == 1
        assert data["connections"][0]["name"] == "Persisted"
        intelligence = client.get("/intelligence").json()
        registered_keys = {
            model["key"]
            for model in intelligence["registry"]["models"]
            if model["billing"] == "custom"
        }
        assert registered_keys == model_keys
        assert all(
            model["available"]
            for model in intelligence["registry"]["models"]
            if model["key"] in model_keys
        )


def test_custom_model_conversation_override_across_turns(tmp_path):
    requests_seen: list[httpx.Request] = []
    payloads: list[dict[str, Any]] = []
    transport = _mock_transport(requests_seen, payloads)
    app, _settings = _make_app(tmp_path, transport)
    with TestClient(app) as client:
        assert login(client).status_code == 200
        connection_id = client.post(
            "/intelligence/custom-provider/connections",
            json={
                "name": "Provider",
                "base_url": "https://provider.example/v1",
                "api_key": TEST_KEY,
            },
        ).json()["custom_provider"]["connections"][0]["id"]
        added = client.post(
            f"/intelligence/custom-provider/connections/{connection_id}/models",
            json={"model_ids": ["synthetic-model-a", "synthetic-model-b"]},
        ).json()["custom_provider"]["models"]
        key_a = added[0]["key"]
        key_b = added[1]["key"]

        conversation_id = client.post("/conversations", json={}).json()[
            "conversation"
        ]["id"]
        override = client.put(
            f"/conversations/{conversation_id}/override",
            json={"model_key": key_a},
        )
        assert override.status_code == 200
        assert (
            override.json()["conversation"]["override_model_key"] == key_a
        )

        def send(**extra: Any):
            return client.post(
                f"/conversations/{conversation_id}/messages",
                json={"content": "Synthetic question", "stream": False, **extra},
            )

        first = send()
        assert first.status_code == 200
        first_assistant = first.json()["assistant_message"]
        assert first_assistant["model_key"] == key_a
        assert first_assistant["route_mode"] == "conversation_override"
        assert first_assistant["content"] == "OK"
        assert payloads[-1]["model"] == "synthetic-model-a"
        assert (
            requests_seen[-1].headers["authorization"] == f"Bearer {TEST_KEY}"
        )

        second = send()
        assert second.status_code == 200
        second_assistant = second.json()["assistant_message"]
        assert second_assistant["model_key"] == key_a
        assert second_assistant["route_mode"] == "conversation_override"
        assert payloads[-1]["model"] == "synthetic-model-a"

        temporary = send(temporary_model_key=key_b)
        assert temporary.status_code == 200
        temporary_assistant = temporary.json()["assistant_message"]
        assert temporary_assistant["model_key"] == key_b
        assert temporary_assistant["route_mode"] == "temporary_override"
        assert payloads[-1]["model"] == "synthetic-model-b"

        reverted = send()
        assert reverted.status_code == 200
        reverted_assistant = reverted.json()["assistant_message"]
        assert reverted_assistant["model_key"] == key_a
        assert reverted_assistant["route_mode"] == "conversation_override"

        cleared = client.put(
            f"/conversations/{conversation_id}/override",
            json={"model_key": None},
        )
        assert cleared.status_code == 200
        assert (
            cleared.json()["conversation"]["override_model_key"] is None
        )
