"""Groq OpenAI-compatible Chat Completions adapter (streaming)."""

from __future__ import annotations

import httpx

from backend.llm.openai_compatible import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    """Groq adapter using the shared OpenAI-compatible implementation."""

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
        super().__init__(
            name="groq",
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            connect_timeout_seconds=connect_timeout_seconds,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
            http_client=http_client,
        )
