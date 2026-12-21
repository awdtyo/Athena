"""Tests for Gemini thought signatures on tool calls (mocked SSE, no live API)."""

from __future__ import annotations

import asyncio
import json

import httpx

from backend.app.conversation_turns import ConversationTurnService
from backend.llm.base import ToolCall
from backend.llm.openai_compatible import OpenAICompatibleProvider

TOOL_SSE = (
    b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1",'
    b'"type":"function","extra_content":{"google":{"thought_signature":"sig-1"}},'
    b'"function":{"name":"web_search","arguments":"{\\"query\\":\\"doomsday\\"}"}}]}'
    b',"finish_reason":"tool_calls"}]}\n\n'
    b"data: [DONE]\n\n"
)


def _collect_events(body: bytes, *, model: str = "gemini-3.5-flash-lite") -> list:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=body,
        )

    async def run() -> list:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as http_client:
            provider = OpenAICompatibleProvider(
                name="gemini",
                api_key="test-key",
                model=model,
                base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                timeout_seconds=5.0,
                connect_timeout_seconds=2.0,
                max_output_tokens=64,
                temperature=0.0,
                http_client=http_client,
            )
            return [
                event
                async for event in provider.stream_chat_events(
                    [{"role": "user", "content": "search"}],
                    tools=None,
                    max_output_tokens=32,
                    temperature=0.0,
                )
            ]

    events = asyncio.run(run())
    return events


def test_adapter_preserves_gemini_thought_signature():
    events = _collect_events(TOOL_SSE)
    tool_events = [event for event in events if hasattr(event, "call")]
    assert len(tool_events) == 1
    call = tool_events[0].call
    assert call.name == "web_search"
    assert json.loads(call.arguments) == {"query": "doomsday"}
    assert call.thought_signature == "sig-1"


def test_assistant_tool_call_payload_includes_signature_for_gemini():
    calls = [
        ToolCall(
            id="call_1",
            name="web_search",
            arguments='{"query":"doomsday"}',
            thought_signature="sig-1",
        )
    ]
    payload = ConversationTurnService._assistant_tool_call_payload(
        calls, include_thought_signatures=True
    )
    assert payload == [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "web_search", "arguments": '{"query":"doomsday"}'},
            "extra_content": {"google": {"thought_signature": "sig-1"}},
        }
    ]


def test_assistant_tool_call_payload_omits_signature_for_other_providers():
    calls = [
        ToolCall(
            id="call_1",
            name="web_search",
            arguments='{"query":"doomsday"}',
            thought_signature="sig-1",
        )
    ]
    payload = ConversationTurnService._assistant_tool_call_payload(
        calls, include_thought_signatures=False
    )
    assert payload == [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "web_search", "arguments": '{"query":"doomsday"}'},
        }
    ]