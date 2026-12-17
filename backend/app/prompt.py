"""Provider-independent prompt construction with identity and memory context."""

from __future__ import annotations

from typing import Any


def build_llm_messages(
    *,
    identity_prompt: str,
    behavior_prompt: str | None,
    history: list[dict[str, Any]],
    current_user_content: str,
    conversation_summary: str | None = None,
    memory_context: str | None = None,
) -> list[dict[str, str]]:
    """Build chat messages with identity injected for every provider/model."""
    messages: list[dict[str, str]] = []
    if behavior_prompt:
        messages.append({"role": "system", "content": behavior_prompt})
    if identity_prompt.strip():
        messages.append({"role": "system", "content": identity_prompt.strip()})
    if conversation_summary:
        messages.append(
            {
                "role": "system",
                "content": (
                    "Compact summary of earlier messages in this conversation "
                    "(context only; may omit details):\n"
                    f"{conversation_summary}"
                ),
            }
        )
    if memory_context:
        messages.append({"role": "system", "content": memory_context})
    for message in history:
        role = message.get("role")
        content = message.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": current_user_content})
    return messages
