"""Provider-neutral LLM protocol and safe error types."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable


class ProviderError(Exception):
    """Base error for provider failures with safe public information."""

    code = "provider_error"
    public_message = "The provider request failed."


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


class ProviderTimeoutError(ProviderError):
    """Raised when the provider does not respond within the timeout."""

    code = "provider_timeout"
    public_message = "The provider timed out."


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
