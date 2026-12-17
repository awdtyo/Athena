"""Provider-neutral LLM interfaces and adapters."""

from backend.llm.base import (
    LLMProvider,
    ProviderAuthenticationError,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderRequestError,
    ProviderResponseError,
    ProviderTemporaryError,
    ProviderTimeoutError,
)
from backend.llm.factory import build_provider
from backend.llm.groq import GroqProvider
from backend.llm.openai_compatible import OpenAICompatibleProvider

__all__ = [
    "LLMProvider",
    "GroqProvider",
    "OpenAICompatibleProvider",
    "ProviderAuthenticationError",
    "ProviderError",
    "ProviderNotConfiguredError",
    "ProviderRateLimitError",
    "ProviderRequestError",
    "ProviderResponseError",
    "ProviderTemporaryError",
    "ProviderTimeoutError",
    "build_provider",
]
