"""Mocked Groq adapter tests (no live API calls; synthetic SSE data)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from backend.app.config import Settings
from backend.llm.base import (
    ProviderAuthenticationError,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTemporaryError,
    ProviderTimeoutError,
)
from backend.llm.base import TextDelta, ToolCallEvent
from backend.llm.factory import build_provider
from backend.llm.groq import GroqProvider
from backend.llm.openai_compatible import OpenAICompatibleProvider

SSE_BODY = (
    b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
    b'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
    b"data: [DONE]\n\n"
)

TOOL_SSE_BODY = b"".join(
    f"data: {json.dumps(chunk)}\n\n".encode("utf-8")
    for chunk in [
        {"choices": [{"delta": {"content": "Checking. "}}]},
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "search_memories",
                                    "arguments": '{"query":',
                                },
                            }
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "function": {"arguments": '"biodata"}'},
                            }
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {},
                    "finish_reason": "tool_calls",
                }
            ]
        },
    ]
) + b"data: [DONE]\n\n"


def _provider(http_client: httpx.AsyncClient, api_key: str | None = "gsk_mock_key_123456"):
    return GroqProvider(
        api_key=api_key,
        model="openai/gpt-oss-120b",
        base_url="https://api.groq.com/openai/v1",
        timeout_seconds=5.0,
        connect_timeout_seconds=2.0,
        max_output_tokens=256,
        temperature=0.3,
        http_client=http_client,
    )


def _collect(transport: httpx.BaseTransport | httpx.AsyncBaseTransport, **kwargs):
    async def run():
        async with httpx.AsyncClient(transport=transport) as http_client:
            provider = _provider(http_client, **kwargs)
            return [
                chunk
                async for chunk in provider.stream_chat(
                    [{"role": "user", "content": "synthetic hello"}],
                    max_output_tokens=128,
                    temperature=0.2,
                )
            ]

    return asyncio.run(run())


def test_streaming_request_format_and_delta_parsing():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["json"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"}, content=SSE_BODY
        )

    chunks = _collect(httpx.MockTransport(handler))
    assert chunks == ["Hel", "lo"]
    assert captured["method"] == "POST"
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["headers"]["authorization"] == "Bearer gsk_mock_key_123456"
    assert captured["headers"]["accept"] == "text/event-stream"
    assert captured["json"] == {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": "synthetic hello"}],
        "stream": True,
        "max_completion_tokens": 128,
        "temperature": 0.2,
    }


def test_streaming_tool_call_events_and_request_schema():
    captured: dict = {}
    tools = [
        {
            "type": "function",
            "function": {
                "name": "search_memories",
                "description": "Synthetic memory search tool.",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        captured["json"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=TOOL_SSE_BODY,
        )

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as http_client:
            provider = _provider(http_client)
            return [
                event
                async for event in provider.stream_chat_events(
                    [{"role": "user", "content": "synthetic hello"}],
                    tools=tools,
                    max_output_tokens=128,
                    temperature=0.2,
                )
            ]

    events = asyncio.run(run())
    assert captured["json"]["tools"] == tools
    assert captured["json"]["messages"] == [
        {"role": "user", "content": "synthetic hello"}
    ]
    assert "".join(
        event.text for event in events if isinstance(event, TextDelta)
    ) == "Checking. "
    calls = [
        event.call for event in events if isinstance(event, ToolCallEvent)
    ]
    assert len(calls) == 1
    assert calls[0].id == "call_1"
    assert calls[0].name == "search_memories"
    assert json.loads(calls[0].arguments) == {"query": "biodata"}


def test_unconfigured_provider_does_not_call_network():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, content=SSE_BODY)

    with pytest.raises(ProviderNotConfiguredError):
        _collect(httpx.MockTransport(handler), api_key=None)
    assert called is False


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (401, ProviderAuthenticationError),
        (403, ProviderAuthenticationError),
        (429, ProviderRateLimitError),
        (500, ProviderTemporaryError),
        (503, ProviderTemporaryError),
        (400, ProviderRequestError),
    ],
)
def test_http_error_mapping_does_not_leak_upstream_body(status, error_type):
    secret_body = "upstream-secret-gsk_mock_key_123456"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=secret_body)

    with pytest.raises(error_type) as exc_info:
        _collect(httpx.MockTransport(handler))
    assert "gsk_mock_key_123456" not in str(exc_info.value)
    assert secret_body not in str(exc_info.value)


def test_timeout_maps_to_provider_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("synthetic timeout", request=request)

    with pytest.raises(ProviderTimeoutError):
        _collect(httpx.MockTransport(handler))


def test_malformed_sse_raises_provider_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"data: {not-json}\n\n")

    with pytest.raises(ProviderResponseError):
        _collect(httpx.MockTransport(handler))


def test_factory_builds_configured_groq_provider():
    settings = Settings(
        _env_file=None, llm_provider="groq", llm_api_key="gsk_factory_secret_123456"
    )
    provider = build_provider(settings)
    assert provider.name == "groq"
    assert provider.is_configured is True
    unconfigured = build_provider(Settings(_env_file=None, llm_api_key=""))
    assert unconfigured.is_configured is False


def test_factory_uses_new_groq_key_setting():
    settings = Settings(
        _env_file=None,
        llm_api_key="",
        groq_api_key="gsk_factory_new_123456",
    )
    provider = build_provider(settings)
    assert provider.is_configured is True


def test_openai_compatible_adapter_supports_second_provider():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["authorization"]
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=SSE_BODY,
        )

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as http_client:
            provider = OpenAICompatibleProvider(
                name="gemini",
                api_key="AIza_mock_key_1234567890",
                model="gemini-test",
                base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                timeout_seconds=5.0,
                connect_timeout_seconds=2.0,
                max_output_tokens=256,
                temperature=0.3,
                http_client=http_client,
            )
            return [
                chunk
                async for chunk in provider.stream_chat(
                    [{"role": "user", "content": "synthetic hello"}],
                    max_output_tokens=64,
                    temperature=0.2,
                )
            ]

    assert asyncio.run(run()) == ["Hel", "lo"]
    assert captured["url"] == (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert captured["authorization"] == "Bearer AIza_mock_key_1234567890"
