"""Shared test helpers. All provider output here is synthetic test data."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend.app.config import Settings
from backend.app.passwords import hash_password
from backend.llm.base import TextDelta, ToolCallEvent

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_PASSWORD = "test-password-123"
DEFAULT_API_KEY = "gsk_testkey_1234567890"


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "environment": "test",
        "data_dir": tmp_path / "data",
        "log_dir": tmp_path / "logs",
        "auth_password_hash": hash_password(DEFAULT_PASSWORD),
        "models_config_file": REPO_ROOT / "config" / "models.yaml",
        "custom_provider_file": tmp_path / "credentials" / "custom_provider.json",
        "identity_config_file": REPO_ROOT / "config" / "identity.yaml",
        "tool_policy_file": REPO_ROOT / "config" / "tool_policy.yaml",
        "llm_provider": "groq",
        "llm_api_key": SecretStr(DEFAULT_API_KEY),
        "llm_model": "openai/gpt-oss-120b",
        "llm_base_url": "https://api.groq.com/openai/v1",
        "allowed_hosts": "testserver,127.0.0.1,localhost",
        "allowed_origins": "http://testserver,http://127.0.0.1:8000",
        "llm_timeout_seconds": 2.0,
        "llm_connect_timeout_seconds": 1.0,
        "log_to_file": True,
        "system_prompt_file": tmp_path / "missing_system_prompt.md",
    }
    defaults.update(overrides)
    return Settings(**defaults)


class MockProvider:
    """Deterministic fake provider implementing the LLMProvider protocol."""

    name = "mock"
    model = "mock-model"

    def __init__(
        self,
        chunks: list[str] | None = None,
        *,
        delay: float = 0.0,
        error: Exception | None = None,
        configured: bool = True,
        name: str = "mock",
        model: str = "mock-model",
        responses: list[list[Any]] | None = None,
    ) -> None:
        self.chunks = list(chunks) if chunks is not None else ["Hello", " world"]
        self.delay = delay
        self.error = error
        self.configured = configured
        self.name = name
        self.model = model
        self.calls: list[dict[str, Any]] = []
        self.responses = (
            [list(response) for response in responses]
            if responses is not None
            else None
        )
        self.response_index = 0

    @property
    def is_configured(self) -> bool:
        return self.configured

    def _record_call(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None,
        tool_choice: str | dict[str, Any] | None = None,
        max_output_tokens: int,
        temperature: float,
    ) -> None:
        self.calls.append(
            {
                "messages": [dict(message) for message in messages],
                "tools": tools,
                "tool_choice": tool_choice,
                "max_output_tokens": max_output_tokens,
                "temperature": temperature,
            }
        )

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ):
        self._record_call(
            messages,
            tools=None,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        if self.error is not None:
            raise self.error
        for chunk in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield chunk

    async def stream_chat_events(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_output_tokens: int,
        temperature: float,
    ):
        self._record_call(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        if self.error is not None:
            raise self.error
        if self.responses is not None:
            if self.response_index >= len(self.responses):
                raise AssertionError("Unexpected extra provider call.")
            events = self.responses[self.response_index]
            self.response_index += 1
            for event in events:
                if isinstance(event, str):
                    yield TextDelta(event)
                elif isinstance(event, Exception):
                    raise event
                elif isinstance(event, (TextDelta, ToolCallEvent)):
                    yield event
                else:
                    raise AssertionError("Unsupported scripted event.")
            return
        for chunk in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield TextDelta(chunk)


class PartialThenHangProvider(MockProvider):
    """Yields one chunk then hangs, to exercise timeout/cancellation paths."""

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ):
        self._record_call(
            messages,
            tools=None,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        yield "partial"
        await asyncio.sleep(5)

    async def stream_chat_events(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_output_tokens: int,
        temperature: float,
    ):
        self._record_call(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        yield TextDelta("partial")
        await asyncio.sleep(5)


class PartialThenFailProvider(MockProvider):
    """Yield configured chunks, then raise a provider error."""

    def __init__(
        self,
        error: Exception,
        *,
        chunks: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            chunks=chunks if chunks is not None else ["partial"],
            error=None,
            **kwargs,
        )
        self.fail_error = error

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ):
        self._record_call(
            messages,
            tools=None,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        for chunk in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield chunk
        raise self.fail_error

    async def stream_chat_events(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_output_tokens: int,
        temperature: float,
    ):
        self._record_call(
            messages,
            tools=tools,
            tool_choice=tool_choice,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        for chunk in self.chunks:
            if self.delay:
                await asyncio.sleep(self.delay)
            yield TextDelta(chunk)
        raise self.fail_error


def login(
    client: TestClient,
    password: str = DEFAULT_PASSWORD,
    *,
    headers: dict[str, str] | None = None,
):
    return client.post(
        "/auth/login", json={"password": password}, headers=headers or {}
    )
