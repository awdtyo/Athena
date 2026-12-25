"""Safe LLM completion parsing, fallback, shrinking and budget tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from backend.app.errors import APIError
from backend.app.llm_completion import complete_messages
from backend.app.routing import RoutePlan, RouteTarget
from backend.app.token_budget import (
    estimate_messages_tokens,
    estimate_tokens,
    has_untrusted_blocks,
    shrink_messages_to_budget,
)
from backend.llm.base import (
    ProviderAuthenticationError,
    ProviderEmptyResponseError,
    ProviderModelUnavailableError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderRequestTooLargeError,
    ProviderResponseError,
    ProviderTemporaryError,
)
from backend.llm.openai_compatible import OpenAICompatibleProvider
from backend.llm.registry import (
    ModelDefinition,
    ModelRegistry,
    ModelRegistryError,
    ProviderDefinition,
)
from backend.tests.helpers import make_settings

REPO_ROOT = Path(__file__).resolve().parents[2]


def _sse(content: str = "ok") -> bytes:
    return (
        f'data: {{"choices":[{{"delta":{{"content":"{content}"}}}}]}}\n\n'
        "data: [DONE]\n\n"
    ).encode("utf-8")


def _stream_provider(
    handler,
    *,
    request_params: dict | None = None,
) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        name="test",
        api_key="synthetic-secret-key-marker",
        model="synthetic-model",
        base_url="https://api.example.invalid/v1",
        timeout_seconds=2.0,
        connect_timeout_seconds=1.0,
        max_output_tokens=64,
        temperature=0.0,
        request_params=request_params,
        transport=httpx.MockTransport(handler),
    )


def _consume(provider: OpenAICompatibleProvider, messages=None) -> str:
    async def run() -> str:
        chunks: list[str] = []
        async for chunk in provider.stream_chat(
            messages or [{"role": "user", "content": "synthetic"}],
            max_output_tokens=32,
            temperature=0.0,
        ):
            chunks.append(chunk)
        return "".join(chunks)

    return asyncio.run(run())


def _consume_error(provider: OpenAICompatibleProvider) -> Exception:
    async def run() -> Exception:
        try:
            async for _chunk in provider.stream_chat(
                [{"role": "user", "content": "synthetic"}],
                max_output_tokens=32,
                temperature=0.0,
            ):
                pass
        except Exception as exc:  # noqa: BLE001 - test captures classified error
            return exc
        raise AssertionError("Expected provider error was not raised")

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("status", "body", "headers", "expected", "expected_status"),
    [
        (401, {"error": {"message": "bad key"}}, {}, ProviderAuthenticationError, 502),
        (403, {"error": {"message": "forbidden"}}, {}, ProviderAuthenticationError, 502),
        (
            403,
            {
                "error": {
                    "message": "This model is not available in your subscription tier",
                    "type": "tier_not_allowed",
                }
            },
            {},
            ProviderModelUnavailableError,
            503,
        ),
        (
            429,
            {"error": {"message": "slow down"}},
            {"Retry-After": "7"},
            ProviderRateLimitError,
            503,
        ),
        (413, {"error": {"message": "too big"}}, {}, ProviderRequestTooLargeError, 413),
        (404, {"error": {"message": "no model"}}, {}, ProviderModelUnavailableError, 503),
        (500, {"error": {"message": "upstream down"}}, {}, ProviderTemporaryError, 503),
        (400, {"error": {"message": "bad request"}}, {}, ProviderRequestError, 502),
    ],
)
def test_openai_compatible_classifies_http_errors_without_leaking_bodies(
    status, body, headers, expected, expected_status
):
    body = dict(body)
    body["error"] = {
        **body["error"],
        "message": body["error"]["message"] + " synthetic-body-secret-9911",
    }
    provider = _stream_provider(
        lambda request: httpx.Response(status, json=body, headers=headers)
    )
    error = _consume_error(provider)
    assert isinstance(error, expected)
    assert "synthetic-body-secret-9911" not in str(error)
    assert "synthetic-secret-key-marker" not in str(error)
    from backend.app.routing import provider_error_status

    assert provider_error_status(error.code) == expected_status


def test_retry_after_seconds_and_http_date_are_parsed():
    provider = _stream_provider(
        lambda request: httpx.Response(
            429,
            json={"error": {"message": "limit"}},
            headers={"Retry-After": "12.5"},
        )
    )
    error = _consume_error(provider)
    assert isinstance(error, ProviderRateLimitError)
    assert error.retry_after == 12.5

    provider = _stream_provider(
        lambda request: httpx.Response(
            429,
            json={"error": {"message": "limit"}},
            headers={"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"},
        )
    )
    past_error = _consume_error(provider)
    assert isinstance(past_error, ProviderRateLimitError)
    assert past_error.retry_after == 0.0


def test_context_length_error_body_maps_to_too_large():
    provider = _stream_provider(
        lambda request: httpx.Response(
            400,
            json={
                "error": {
                    "code": "context_length_exceeded",
                    "message": "This model's maximum context length is 8192 tokens.",
                }
            },
        )
    )
    error = _consume_error(provider)
    assert isinstance(error, ProviderRequestTooLargeError)
    assert "8192" not in str(error)


def test_model_not_found_body_maps_to_model_unavailable():
    provider = _stream_provider(
        lambda request: httpx.Response(
            400,
            json={
                "error": {
                    "code": "model_not_found",
                    "message": "The model has been decommissioned.",
                }
            },
        )
    )
    error = _consume_error(provider)
    assert isinstance(error, ProviderModelUnavailableError)


def test_empty_length_response_and_malformed_stream_raise_distinct_errors():
    empty_provider = _stream_provider(
        lambda request: httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=(
                b'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\n'
                b"data: [DONE]\n\n"
            ),
        )
    )
    assert isinstance(_consume_error(empty_provider), ProviderEmptyResponseError)

    malformed_provider = _stream_provider(
        lambda request: httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b"data: {not-json}\n\n",
        )
    )
    assert isinstance(_consume_error(malformed_provider), ProviderResponseError)


def test_reasoning_effort_is_forwarded_only_when_known_and_tokens_fallback_works():
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        if len(captured) == 1:
            return httpx.Response(
                400,
                json={"error": {"message": "Unsupported parameter: max_completion_tokens"}},
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse("legacy"),
        )

    provider = _stream_provider(handler, request_params={"reasoning_effort": "low"})
    assert _consume(provider) == "legacy"
    assert captured[0]["reasoning_effort"] == "low"
    assert "max_completion_tokens" in captured[0]
    assert "max_tokens" in captured[1]
    assert "max_completion_tokens" not in captured[1]
    assert captured[1]["reasoning_effort"] == "low"

    unknown_captured: list[dict] = []

    def unknown_handler(request: httpx.Request) -> httpx.Response:
        unknown_captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse("ok"),
        )

    unknown = _stream_provider(
        unknown_handler, request_params={"reasoning_effort": "extreme"}
    )
    assert _consume(unknown) == "ok"
    assert "reasoning_effort" not in unknown_captured[0]


def test_token_estimator_and_shrinker_only_shorten_untrusted_blocks():
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2

    system = {"role": "system", "content": "System rules stay intact."}
    untrusted_body = "external data " * 400
    question = {"role": "user", "content": "Question stays intact."}
    messages = [
        system,
        {
            "role": "user",
            "content": (
                f"{question['content']}\n"
                "<<<UNTRUSTED SOURCE EXCERPT START>>>\n"
                f"{untrusted_body}\n"
                "<<<UNTRUSTED SOURCE EXCERPT END>>>"
            ),
        },
    ]
    assert has_untrusted_blocks(messages) is True
    assert has_untrusted_blocks([system]) is False
    assert estimate_messages_tokens(messages) > 200

    shrunk = shrink_messages_to_budget(messages, 200)
    assert shrunk[0] == system
    assert shrunk[1]["content"].startswith("Question stays intact.")
    assert "<<<UNTRUSTED SOURCE EXCERPT START>>>" in shrunk[1]["content"]
    assert len(shrunk[1]["content"]) < len(messages[1]["content"])
    assert "trimmed to fit model context" in shrunk[1]["content"]
    assert estimate_messages_tokens(shrunk) <= estimate_messages_tokens(messages)

    plain = [system, {"role": "user", "content": "x" * 4000}]
    assert shrink_messages_to_budget(plain, 10) == plain


def test_registry_validates_request_params_and_research_budgets(tmp_path):
    registry = ModelRegistry.load(REPO_ROOT / "config" / "models.yaml")
    planner = registry.get_model("groq-gpt-oss-20b")
    assert planner is not None
    assert "research_planning" in planner.tasks
    assert planner.request_params == {"reasoning_effort": "low"}

    raw = (REPO_ROOT / "config" / "models.yaml").read_text(encoding="utf-8")
    bad = tmp_path / "bad-models.yaml"
    bad.write_text(
        raw.replace("reasoning_effort: low", "reasoning_effort: turbo"),
        encoding="utf-8",
    )
    with pytest.raises(ModelRegistryError):
        ModelRegistry.load(bad)

    bad_budget = tmp_path / "bad-budget.yaml"
    bad_budget.write_text(
        raw.replace(
            "    request_params:\n      reasoning_effort: low",
            "    max_input_tokens: 10\n    request_params:\n      reasoning_effort: low",
        ),
        encoding="utf-8",
    )
    with pytest.raises(ModelRegistryError):
        ModelRegistry.load(bad_budget)


class ScriptedProvider:
    """Provider that returns scripted chunks or raises scripted errors."""

    def __init__(self, script: list) -> None:
        self.script = list(script)
        self.calls: list[dict] = []
        self.name = "scripted"
        self.model = "scripted-model"

    @property
    def is_configured(self) -> bool:
        return True

    async def stream_chat(
        self,
        messages,
        *,
        max_output_tokens: int,
        temperature: float,
    ):
        self.calls.append(
            {
                "messages": [dict(message) for message in messages],
                "max_output_tokens": max_output_tokens,
            }
        )
        action = self.script.pop(0) if self.script else "ok"
        if isinstance(action, Exception):
            raise action
        yield action

    async def stream_chat_events(
        self,
        messages,
        *,
        tools=None,
        tool_choice=None,
        max_output_tokens: int,
        temperature: float,
    ):
        async for chunk in self.stream_chat(
            messages,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        ):
            from backend.llm.base import TextDelta

            yield TextDelta(chunk)


class FakeRouter:
    def __init__(self, targets: list[RouteTarget], task_category: str) -> None:
        self.plan = RoutePlan(
            mode="auto",
            task_category=task_category,
            targets=tuple(targets),
        )
        self.successes: list[str] = []
        self.failures: list[tuple[str, str]] = []

    def plan_request(self, **kwargs):
        return self.plan

    def record_target_success(self, target, latency_ms):
        self.successes.append(target.model_key)

    def record_target_failure(self, target, info, *, stream):
        self.failures.append((target.model_key, info.code))


def _target(
    key: str,
    provider: ScriptedProvider,
    *,
    provider_id: str = "provider-a",
    max_input_tokens: int | None = None,
    max_output_tokens_research: int | None = None,
) -> RouteTarget:
    provider_def = ProviderDefinition(
        id=provider_id,
        label=provider_id,
        adapter="openai_compatible",
        base_url="https://api.example.invalid/v1",
        credential="groq_api_key",
        enabled=True,
        data_policy="Synthetic.",
        warnings=(),
    )
    model = ModelDefinition(
        key=key,
        provider=provider_id,
        model_id=f"synthetic/{key}",
        label=key,
        description="Synthetic model.",
        enabled=True,
        billing="free",
        priority=10,
        timeout_seconds=5.0,
        capabilities=("text", "streaming"),
        tasks=("research_analysis", "research_planning", "everyday_conversation"),
        warnings=(),
        max_input_tokens=max_input_tokens,
        max_output_tokens_research=max_output_tokens_research,
    )
    return RouteTarget(
        model_key=key,
        model=model,
        provider_def=provider_def,
        provider=provider,
    )


def _run_completion(settings, router, task_category, messages, **kwargs):
    return asyncio.run(
        complete_messages(
            settings=settings,
            model_router=router,
            task_category=task_category,
            messages=messages,
            **kwargs,
        )
    )


def _source_messages(body_len: int = 8000) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "System rules must never change."},
        {
            "role": "user",
            "content": (
                "Research question: what changed?\n"
                "<<<UNTRUSTED SOURCE EXCERPT START>>>\n"
                + ("source sentence " * (body_len // 16))
                + "\n<<<UNTRUSTED SOURCE EXCERPT END>>>"
            ),
        },
    ]


def test_completion_shrinks_untrusted_context_and_retries_too_large_once(tmp_path):
    provider = ScriptedProvider([ProviderRequestTooLargeError(), "grounded answer"])
    target = _target(
        "model-1",
        provider,
        max_input_tokens=400,
        max_output_tokens_research=1500,
    )
    router = FakeRouter([target], "research_analysis")
    settings = make_settings(tmp_path, llm_max_output_tokens_research=2048)

    answer, attribution = _run_completion(
        settings, router, "research_analysis", _source_messages()
    )

    assert answer == "grounded answer"
    assert attribution["fallback_used"] is False
    assert attribution["model_key"] == "model-1"
    assert len(provider.calls) == 2
    assert provider.calls[0]["max_output_tokens"] == 1500
    first_body = provider.calls[0]["messages"][1]["content"]
    second_body = provider.calls[1]["messages"][1]["content"]
    assert len(second_body) < len(first_body)
    assert provider.calls[0]["messages"][0]["content"] == (
        "System rules must never change."
    )
    assert provider.calls[1]["messages"][0]["content"] == (
        "System rules must never change."
    )
    assert provider.calls[1]["messages"][1]["content"].startswith(
        "Research question: what changed?"
    )
    assert router.failures == []
    assert router.successes == ["model-1"]


def test_completion_falls_back_after_shrink_retry_still_too_large(tmp_path):
    first = ScriptedProvider(
        [ProviderRequestTooLargeError(), ProviderRequestTooLargeError()]
    )
    second = ScriptedProvider(["fallback answer"])
    router = FakeRouter(
        [
            _target("model-1", first, provider_id="provider-a", max_input_tokens=400),
            _target("model-2", second, provider_id="provider-b", max_input_tokens=400),
        ],
        "research_analysis",
    )
    answer, attribution = _run_completion(
        make_settings(tmp_path), router, "research_analysis", _source_messages()
    )
    assert answer == "fallback answer"
    assert attribution["fallback_used"] is True
    assert attribution["model_key"] == "model-2"
    assert len(first.calls) == 2
    assert len(second.calls) == 1
    assert router.failures == [("model-1", "provider_request_too_large")]
    assert router.successes == ["model-2"]


@pytest.mark.parametrize(
    ("error", "expected_code"),
    [
        (ProviderRateLimitError(retry_after=5), "provider_rate_limited"),
        (ProviderModelUnavailableError(), "provider_model_unavailable"),
        (ProviderTemporaryError(), "provider_unavailable"),
        (ProviderEmptyResponseError(), "provider_empty_response"),
    ],
)
def test_completion_falls_back_on_retryable_provider_errors(
    tmp_path, error, expected_code
):
    first = ScriptedProvider([error])
    second = ScriptedProvider(["recovered"])
    router = FakeRouter(
        [
            _target("model-1", first, provider_id="provider-a"),
            _target("model-2", second, provider_id="provider-b"),
        ],
        "research_analysis",
    )
    answer, attribution = _run_completion(
        make_settings(tmp_path), router, "research_analysis", _source_messages(100)
    )
    assert answer == "recovered"
    assert attribution["fallback_used"] is True
    assert router.failures == [("model-1", expected_code)]


def test_completion_auth_skips_same_provider_but_tries_other_provider(tmp_path):
    first = ScriptedProvider([ProviderAuthenticationError()])
    same_provider = ScriptedProvider(["should not be used"])
    other_provider = ScriptedProvider(["other provider"])
    router = FakeRouter(
        [
            _target("model-1", first, provider_id="provider-a"),
            _target("model-2", same_provider, provider_id="provider-a"),
            _target("model-3", other_provider, provider_id="provider-b"),
        ],
        "research_analysis",
    )
    answer, attribution = _run_completion(
        make_settings(tmp_path), router, "research_analysis", _source_messages(100)
    )
    assert answer == "other provider"
    assert attribution["model_key"] == "model-3"
    assert same_provider.calls == []
    assert router.failures == [("model-1", "provider_auth_failed")]


def test_completion_uses_task_specific_output_budgets_and_respects_max_attempts(
    tmp_path,
):
    planning = ScriptedProvider(["plan json"])
    router = FakeRouter(
        [
            _target(
                "planner",
                planning,
                max_output_tokens_research=1500,
            )
        ],
        "research_planning",
    )
    settings = make_settings(
        tmp_path,
        llm_max_output_tokens=1024,
        llm_max_output_tokens_research=2048,
        research_planner_output_tokens=384,
        routing_max_attempts=1,
    )
    _run_completion(settings, router, "research_planning", _source_messages(100))
    assert planning.calls[0]["max_output_tokens"] == 384

    everyday = ScriptedProvider(["hi"])
    everyday_router = FakeRouter(
        [_target("everyday", everyday)], "everyday_conversation"
    )
    _run_completion(settings, everyday_router, "everyday_conversation", _source_messages(100))
    assert everyday.calls[0]["max_output_tokens"] == 1024

    # max_attempts=1 stops after the first failure even with more targets.
    failing = ScriptedProvider([ProviderRateLimitError()])
    untried = ScriptedProvider(["never"])
    limited_router = FakeRouter(
        [
            _target("model-1", failing, provider_id="provider-a"),
            _target("model-2", untried, provider_id="provider-b"),
        ],
        "research_analysis",
    )
    with pytest.raises(APIError) as caught:
        _run_completion(
            settings, limited_router, "research_analysis", _source_messages(100)
        )
    assert caught.value.status_code == 503
    assert caught.value.code == "provider_rate_limited"
    assert untried.calls == []
