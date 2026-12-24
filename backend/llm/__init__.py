"""Provider-neutral LLM interfaces and adapters."""

from backend.llm.base import (
    LLMProvider,
    LLMStreamEvent,
    ProviderAuthenticationError,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderEmptyResponseError,
    ProviderModelUnavailableError,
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
from backend.llm.factory import build_provider
from backend.llm.groq import GroqProvider
from backend.llm.openai_compatible import OpenAICompatibleProvider

__all__ = [
    "LLMProvider",
    "LLMStreamEvent",
    "GroqProvider",
    "OpenAICompatibleProvider",
    "ProviderAuthenticationError",
    "ProviderError",
    "ProviderNotConfiguredError",
    "ProviderRateLimitError",
    "ProviderRequestError",
    "ProviderRequestTooLargeError",
    "ProviderModelUnavailableError",
    "ProviderEmptyResponseError",
    "ProviderResponseError",
    "ProviderTemporaryError",
    "ProviderTimeoutError",
    "TextDelta",
    "ToolCall",
    "ToolCallEvent",
    "build_provider",
]
