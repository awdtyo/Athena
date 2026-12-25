"""Provider-neutral LLM protocol and safe error types."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class ToolCall:
    """One complete (or model-proposed) tool call requested by a model."""

    id: str
    name: str
    arguments: str
    finish_reason: str | None = None
    thought_signature: str | None = None


@dataclass(frozen=True)
class TextDelta:
    """One streamed text fragment."""

    text: str


@dataclass(frozen=True)
class ToolCallEvent:
    """One complete tool call emitted after streaming fragments settle."""

    call: ToolCall


LLMStreamEvent = TextDelta | ToolCallEvent


class ProviderError(Exception):
    """Base error for provider failures with safe public information."""

    code = "provider_error"
    public_message = "The provider request failed."
    retryable = False


class ProviderNotConfiguredError(ProviderError):
    """Raised when no provider credential is configured."""

    code = "provider_not_configured"
    public_message = "No LLM provider is configured."


class ProviderAuthenticationError(ProviderError):
    """Raised when the provider rejects the configured credential."""

    code = "provider_auth_failed"
    public_message = "The provider authentication failed."


class ProviderRateLimitError(ProviderError):
    """Raised when the provider rate limit is reached."""

    code = "provider_rate_limited"
    public_message = "The provider rate limit was reached. Try again later."
    retryable = True

    def __init__(
        self,
        message: str | None = None,
        *,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message or self.public_message)
        self.public_message = message or self.public_message
        self.retry_after = retry_after


class ProviderTimeoutError(ProviderError):
    """Raised when the provider does not respond within the timeout."""

    code = "provider_timeout"
    public_message = "The provider timed out."
    retryable = True


class ProviderTemporaryError(ProviderError):
    """Raised for retryable temporary upstream or network failures."""

    code = "provider_unavailable"
    public_message = "The provider is temporarily unavailable. Try again later."
    retryable = True


class ProviderRequestError(ProviderError):
    """Raised when the provider rejects a request as invalid."""

    code = "provider_request_error"
    public_message = "The provider rejected the request."


class ProviderRequestTooLargeError(ProviderError):
    """Raised when the request exceeds the model's context window."""

    code = "provider_request_too_large"
    public_message = "The request was too large for the model's context window."
    retryable = True


class ProviderModelUnavailableError(ProviderError):
    """Raised when the selected model is unavailable or decommissioned."""

    code = "provider_model_unavailable"
    public_message = "The selected model is unavailable."
    retryable = True


class ProviderEmptyResponseError(ProviderError):
    """Raised when the provider returns no content for an answer."""

    code = "provider_empty_response"
    public_message = "The model returned an empty response."
    retryable = True


class ProviderResponseError(ProviderError):
    """Raised when the provider returns a malformed response."""

    code = "provider_response_error"
    public_message = "The provider returned an invalid response."


@runtime_checkable
class LLMProvider(Protocol):
    """Minimal streaming chat interface implemented by provider adapters."""

    name: str
    model: str

    @property
    def is_configured(self) -> bool:
        """Whether the provider has enough configuration to make calls."""
        ...

    def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
    ) -> AsyncIterator[str]:
        """Yield text deltas from a streaming chat completion."""
        ...

    def stream_chat_events(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        max_output_tokens: int,
        temperature: float,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Yield text deltas and complete tool calls from one model round."""
        ...
