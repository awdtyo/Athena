"""Mocked OpenAI-compatible adapter tests (no live API calls)."""

from __future__ import annotations

import asyncio
import json

import httpx

from backend.llm.openai_compatible import OpenAICompatibleProvider

SSE_BODY = (
    b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n'
    b"data: [DONE]\n\n"
)


def _wire_model(base_url: str, model_id: str) -> str:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=SSE_BODY,
        )

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as http_client:
            provider = OpenAICompatibleProvider(
                name="test",
                api_key="test-key",
                model=model_id,
                base_url=base_url,
                timeout_seconds=5.0,
                connect_timeout_seconds=2.0,
                max_output_tokens=64,
                temperature=0.0,
                http_client=http_client,
            )
            async for _chunk in provider.stream_chat(
                [{"role": "user", "content": "synthetic hello"}],
                max_output_tokens=32,
                temperature=0.0,
            ):
                pass

    asyncio.run(run())
    return str(captured["body"]["model"])


def test_gemini_openai_compat_strips_models_prefix_on_wire():
    assert (
        _wire_model(
            "https://generativelanguage.googleapis.com/v1beta/openai",
            "models/gemini-2.5-flash-lite",
        )
        == "gemini-2.5-flash-lite"
    )


def test_other_openai_compatible_providers_preserve_model_id():
    assert (
        _wire_model(
            "https://api.example.com/v1",
            "models/gemini-2.5-flash-lite",
        )
        == "models/gemini-2.5-flash-lite"
    )

def _wire_stream_payload(
    *,
    tools: list[dict[str, object]] | None = None,
    tool_choice: str | dict[str, object] | None = None,
) -> dict[str, object]:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=SSE_BODY,
        )

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as http_client:
            provider = OpenAICompatibleProvider(
                name="test",
                api_key="test-key",
                model="test-model",
                base_url="https://api.example.com/v1",
                timeout_seconds=5.0,
                connect_timeout_seconds=2.0,
                max_output_tokens=64,
                temperature=0.0,
                http_client=http_client,
            )
            async for _event in provider.stream_chat_events(
                [{"role": "user", "content": "synthetic hello"}],
                tools=tools,
                tool_choice=tool_choice,
                max_output_tokens=32,
                temperature=0.0,
            ):
                pass

    asyncio.run(run())
    return captured["body"]  # type: ignore[return-value]


def test_tool_choice_sent_only_with_tools():
    tools = [
        {
            "type": "function",
            "function": {
                "name": "web_search",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]
    with_choice = _wire_stream_payload(tools=tools, tool_choice="required")
    assert with_choice["tools"] == tools
    assert with_choice["tool_choice"] == "required"

    without_choice = _wire_stream_payload(tools=tools, tool_choice=None)
    assert without_choice["tools"] == tools
    assert "tool_choice" not in without_choice

    without_tools = _wire_stream_payload(tools=None, tool_choice="required")
    assert "tools" not in without_tools
    assert "tool_choice" not in without_tools

    empty_tools = _wire_stream_payload(tools=[], tool_choice="required")
    assert "tools" not in empty_tools
    assert "tool_choice" not in empty_tools
