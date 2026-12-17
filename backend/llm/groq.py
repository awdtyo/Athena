"""Groq OpenAI-compatible Chat Completions adapter (streaming)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from backend.llm.base import (
    ProviderAuthenticationError,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)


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
    content = delta.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return ""


class GroqProvider:
    """Groq adapter using the OpenAI-compatible chat completions endpoint."""

    name = "groq"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        base_url: str,
        timeout_seconds: float,
        connect_timeout_seconds: float,
        max_output_tokens: int,
        temperature: float,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) else None
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.connect_timeout_seconds = connect_timeout_seconds
        self.max_output_tokens = max_output_tokens
        self.temperature = temperature
        self._http_client = http_client

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ) -> AsyncIterator[str]:
        if not self._api_key:
            raise ProviderNotConfiguredError()

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "max_completion_tokens": max_output_tokens,
            "temperature": temperature,
        }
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
                )
            )

        try:
            try:
                async with client.stream(
                    "POST", url, headers=headers, json=payload
                ) as response:
                    if response.status_code in {401, 403}:
                        raise ProviderAuthenticationError()
                    if response.status_code == 429:
                        raise ProviderRateLimitError()
                    if response.status_code >= 500:
                        raise ProviderError("Provider is temporarily unavailable.")
                    if response.status_code >= 400:
                        raise ProviderError("Provider rejected the request.")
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
                            raise ProviderError(
                                "Malformed provider stream."
                            ) from exc
                        delta = _extract_text_delta(event)
                        if delta:
                            yield delta
            except httpx.TimeoutException as exc:
                raise ProviderTimeoutError() from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach the provider.") from exc
        finally:
            if owns_client and client is not None:
                await client.aclose()
