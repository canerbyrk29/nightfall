"""Rough token estimation utilities for context budgeting and guards."""

from __future__ import annotations

import json
from typing import Any


def estimate_tokens(text: str) -> int:
    """Estimate token count for a string using a ~4 chars/token heuristic.

    Args:
        text: Input string to estimate.

    Returns:
        Estimated integer token count (0 for empty strings).
    """
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def estimate_messages_tokens(
    messages: list[dict[str, Any]],
    system_prompt: str = "",
    tools: list[dict[str, Any]] | None = None,
) -> int:
    """Estimate total input tokens for a chat completion request.

    Args:
        messages: OpenAI-style chat messages list.
        system_prompt: Optional system prompt sent separately or prepended.
        tools: Optional list of OpenAI tool definitions.

    Returns:
        Rough estimated prompt token count.
    """
    total = 0
    if system_prompt:
        total += estimate_tokens(system_prompt) + 4

    for msg in messages:
        total += 4  # per-message framing overhead
        content = msg.get("content")
        if isinstance(content, str):
            total += estimate_tokens(content)
        elif content is not None:
            total += estimate_tokens(json.dumps(content, ensure_ascii=False))
        if tool_calls := msg.get("tool_calls"):
            total += estimate_tokens(json.dumps(tool_calls, ensure_ascii=False))

    if tools:
        total += estimate_tokens(json.dumps(tools, ensure_ascii=False))

    return total
