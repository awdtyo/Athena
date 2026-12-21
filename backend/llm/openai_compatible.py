"""Shared OpenAI-compatible Chat Completions adapter (streaming)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from backend.llm.base import (
    LLMStreamEvent,
    ProviderAuthenticationError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTemporaryError,
    ProviderTimeoutError,
    TextDelta,
    ToolCall,
    ToolCallEvent,
)


def _extract_text_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return ""


def _extract_text_delta(chunk: Any) -> str:
    if not isinstance(chunk, dict):
        return ""
    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, dict):
        return ""
    delta = first.get("delta")
    if not isinstance(delta, dict):
        return ""
    return _extract_text_content(delta.get("content"))


def _collect_tool_call_deltas(
    chunk: Any, accumulated: dict[int, dict[str, str]]
) -> None:
    if not isinstance(chunk, dict):
        return
    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices:
        return
    first = choices[0]
    if not isinstance(first, dict):
        return
    delta = first.get("delta")
    if not isinstance(delta, dict):
        return
    tool_deltas = delta.get("tool_calls")
    if not isinstance(tool_deltas, list):
        return
    for item in tool_deltas:
        if not isinstance(item, dict):
            continue
        raw_index = item.get("index")
        index = raw_index if isinstance(raw_index, int) and raw_index >= 0 else 0
        entry = accumulated.setdefault(
            index,
            {"id": "", "name": "", "arguments": "", "thought_signature": ""},
        )
        call_id = item.get("id")
        if isinstance(call_id, str) and call_id:
            entry["id"] = call_id
        extra = item.get("extra_content")
        if isinstance(extra, dict):
            google = extra.get("google")
            if isinstance(google, dict):
                signature = google.get("thought_signature")
                if isinstance(signature, str) and signature:
                    entry["thought_signature"] = signature
        function = item.get("function")
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if isinstance(name, str) and name:
            entry["name"] += name
        arguments = function.get("arguments")
        if isinstance(arguments, str):
            entry["arguments"] += arguments


def is_gemini_openai_compat(base_url: str) -> bool:
    normalized_base = base_url.rstrip("/").lower()
    return (
        "generativelanguage.googleapis.com" in normalized_base
        and "/openai" in normalized_base
    )


def _gemini_openai_compat_model(model_id: str, base_url: str) -> str:
    """Google's OpenAI-compatible endpoint rejects model ids with a models/ prefix."""
    if is_gemini_openai_compat(base_url) and model_id.startswith("models/"):
        return model_id[len("models/") :]
    return model_id


class OpenAICompatibleProvider:
    """Adapter for providers exposing the OpenAI-compatible chat endpoint."""

    def __init__(
        self,
        *,
        name: str,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout_seconds: float,
        connect_timeout_seconds: float,
        max_output_tokens: int,
        temperature: float,
        http_client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = name
        self._api_key = api_key.strip() if isinstance(api_key, str) else None
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.connect_timeout_seconds = connect_timeout_seconds
        self.max_output_tokens = max_output_tokens
        self.temperature = temperature
        self._http_client = http_client
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    @property
    def supports_thought_signatures(self) -> bool:
        return is_gemini_openai_compat(self.base_url)

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ) -> AsyncIterator[str]:
        async for event in self.stream_chat_events(
            messages,
            tools=None,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        ):
            if isinstance(event, TextDelta):
                yield event.text

    async def stream_chat_events(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        max_output_tokens: int,
        temperature: float,
    ) -> AsyncIterator[LLMStreamEvent]:
        if not self._api_key:
            raise ProviderNotConfiguredError()

        payload: dict[str, Any] = {
            "model": _gemini_openai_compat_model(self.model, self.base_url),
            "messages": messages,
            "stream": True,
            "max_completion_tokens": max_output_tokens,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        url = f"{self.base_url}/chat/completions"

        client = self._http_client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    self.timeout_seconds,
                    connect=self.connect_timeout_seconds,
                ),
                transport=self._transport,
            )

        try:
            try:
                for attempt in range(2):
                    retry_with_legacy_tokens = False
                    async with client.stream(
                        "POST", url, headers=headers, json=payload
                    ) as response:
                        if (
                            response.status_code == 400
                            and attempt == 0
                            and "max_completion_tokens" in payload
                        ):
                            payload = {
                                (
                                    "max_tokens"
                                    if key == "max_completion_tokens"
                                    else key
                                ): value
                                for key, value in payload.items()
                            }
                            retry_with_legacy_tokens = True
                        else:
                            if response.status_code in {401, 403}:
                                raise ProviderAuthenticationError()
                            if response.status_code == 429:
                                raise ProviderRateLimitError()
                            if response.status_code >= 500:
                                raise ProviderTemporaryError()
                            if response.status_code >= 400:
                                raise ProviderRequestError()
                            tool_calls: dict[int, dict[str, str]] = {}
                            finish_reason: str | None = None
                            async for line in response.aiter_lines():
                                if not line or line.startswith(":"):
                                    continue
                                if not line.startswith("data:"):
                                    continue
                                data = line[5:].strip()
                                if data == "[DONE]":
                                    break
                                try:
                                    event = json.loads(data)
                                except json.JSONDecodeError as exc:
                                    raise ProviderResponseError() from exc
                                if isinstance(event, dict):
                                    choices = event.get("choices")
                                    if isinstance(choices, list) and choices:
                                        first = choices[0]
                                        if isinstance(first, dict):
                                            reason = first.get("finish_reason")
                                            if isinstance(reason, str) and reason:
                                                finish_reason = reason
                                delta = _extract_text_delta(event)
                                if delta:
                                    yield TextDelta(delta)
                                _collect_tool_call_deltas(event, tool_calls)
                            if finish_reason not in {"length", "content_filter"}:
                                for index in sorted(tool_calls):
                                    entry = tool_calls[index]
                                    name = entry["name"].strip()
                                    if not name:
                                        continue
                                    call_id = entry["id"].strip() or f"call_{index}"
                                    yield ToolCallEvent(
                                        ToolCall(
                                            id=call_id,
                                            name=name,
                                            arguments=entry["arguments"] or "{}",
                                            finish_reason=finish_reason,
                                            thought_signature=entry.get(
                                                "thought_signature"
                                            )
                                            or None,
                                        )
                                    )
                    if not retry_with_legacy_tokens:
                        break
            except httpx.TimeoutException as exc:
                raise ProviderTimeoutError() from exc
            except httpx.RequestError as exc:
                raise ProviderTemporaryError() from exc
        finally:
            if owns_client and client is not None:
                await client.aclose()
