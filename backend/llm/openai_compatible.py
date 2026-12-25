"""Shared OpenAI-compatible Chat Completions adapter (streaming)."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from backend.llm.base import (
    LLMStreamEvent,
    ProviderAuthenticationError,
    ProviderEmptyResponseError,
    ProviderModelUnavailableError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderRequestTooLargeError,
    ProviderResponseError,
    ProviderTemporaryError,
    ProviderTimeoutError,
    TextDelta,
    ToolCall,
    ToolCallEvent,
)

_MAX_ERROR_BODY_BYTES = 4096
_TOO_LARGE_RE = re.compile(
    r"context[_ ]length|context window|request[_ ]too[_ ]large|"
    r"tokens? (?:exceed|limit)|maximum context|too many tokens|"
    r"payload too large|reduce the length",
    re.IGNORECASE,
)
_MODEL_UNAVAILABLE_RE = re.compile(
    r"model[_ ]not[_ ]found|decommission|model[_ ]not[_ ]available|"
    r"unknown model|unsupported model|model has been (?:retired|removed)",
    re.IGNORECASE,
)
_MODEL_TIER_RE = re.compile(
    r"tier[_ ]not[_ ]allowed|not available in your (?:subscription|plan|tier)|"
    r"model[_ ]not[_ ]allowed|upgrade your (?:plan|subscription)",
    re.IGNORECASE,
)


async def _read_error_body(response: httpx.Response) -> bytes:
    """Read a bounded error response body for safe classification only."""
    chunks: list[bytes] = []
    total = 0
    try:
        async for chunk in response.aiter_bytes():
            if not isinstance(chunk, bytes):
                continue
            remaining = _MAX_ERROR_BODY_BYTES - total
            if remaining <= 0:
                break
            chunks.append(chunk[:remaining])
            total += len(chunk[:remaining])
    except Exception:
        return b""
    return b"".join(chunks)


def _safe_error_terms(body: bytes) -> str:
    if not body:
        return ""
    try:
        payload = json.loads(body.decode("utf-8", errors="ignore"))
    except (ValueError, UnicodeDecodeError):
        return ""
    terms: list[str] = []

    def collect(value: Any, depth: int = 0) -> None:
        if depth > 3:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"error", "type", "code", "message", "param", "detail"}:
                    if isinstance(item, (str, int, float)):
                        terms.append(str(item))
                    elif isinstance(item, dict):
                        collect(item, depth + 1)
        elif isinstance(value, str):
            terms.append(value)

    if isinstance(payload, dict):
        collect(payload.get("error"))
        for key in ("message", "detail", "type", "code"):
            item = payload.get(key)
            if isinstance(item, str):
                terms.append(item)
    return " ".join(terms)[:1024]


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        seconds = float(cleaned)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(cleaned)
        except (TypeError, ValueError):
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        seconds = (parsed - datetime.now(timezone.utc)).total_seconds()
    if seconds < 0:
        return 0.0
    return min(seconds, 3600.0)


def _classify_http_error(
    status_code: int,
    body: bytes,
    retry_after_header: str | None,
) -> Exception:
    terms = _safe_error_terms(body)
    if status_code == 403 and (
        _MODEL_TIER_RE.search(terms) or _MODEL_UNAVAILABLE_RE.search(terms)
    ):
        # Some providers (for example Mistral) return 403 when the key is
        # valid but the chosen model is not included in the account's plan.
        return ProviderModelUnavailableError()
    if status_code in {401, 403}:
        return ProviderAuthenticationError()
    if status_code == 429:
        return ProviderRateLimitError(
            retry_after=_parse_retry_after(retry_after_header)
        )
    if status_code == 413 or _TOO_LARGE_RE.search(terms):
        return ProviderRequestTooLargeError()
    if status_code == 404 or _MODEL_UNAVAILABLE_RE.search(terms):
        return ProviderModelUnavailableError()
    if status_code >= 500:
        return ProviderTemporaryError()
    if status_code >= 400:
        return ProviderRequestError()
    return ProviderResponseError()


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
        request_params: dict[str, Any] | None = None,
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
        self.request_params = dict(request_params or {})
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
        tool_choice: str | dict[str, Any] | None = None,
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
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice
        reasoning_effort = self.request_params.get("reasoning_effort")
        if reasoning_effort in {"low", "medium", "high"}:
            payload["reasoning_effort"] = reasoning_effort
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
                            raw_error = await _read_error_body(response)
                            if _TOO_LARGE_RE.search(_safe_error_terms(raw_error)):
                                raise ProviderRequestTooLargeError()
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
                            if response.status_code >= 400:
                                raw_error = await _read_error_body(response)
                                raise _classify_http_error(
                                    response.status_code,
                                    raw_error,
                                    response.headers.get("retry-after"),
                                )
                            tool_calls: dict[int, dict[str, str]] = {}
                            finish_reason: str | None = None
                            emitted_text = False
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
                                    emitted_text = True
                                    yield TextDelta(delta)
                                _collect_tool_call_deltas(event, tool_calls)
                            if (
                                not emitted_text
                                and not tool_calls
                                and finish_reason == "length"
                            ):
                                raise ProviderEmptyResponseError()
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
