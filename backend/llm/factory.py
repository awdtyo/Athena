"""Construct the single configured LLM provider adapter."""

from __future__ import annotations

from backend.app.config import Settings
from backend.llm.base import LLMProvider
from backend.llm.groq import GroqProvider


def build_provider(settings: Settings) -> LLMProvider:
    """Return the configured provider adapter (currently Groq only)."""
    if settings.llm_provider == "groq":
        return GroqProvider(
            api_key=settings.provider_api_key,
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            timeout_seconds=settings.llm_timeout_seconds,
            connect_timeout_seconds=settings.llm_connect_timeout_seconds,
            max_output_tokens=settings.llm_max_output_tokens,
            temperature=settings.llm_temperature,
        )
    raise ValueError("Unsupported LLM provider.")
