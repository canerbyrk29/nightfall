"""Converters from OpenAI chat payloads to Sentry GenAI {role, parts} JSON."""

from __future__ import annotations

import json
from typing import Any

from nightfall.llm.client import ToolCallResult


def _parse_arguments(raw: str | dict[str, Any]) -> Any:
    """Parse JSON tool arguments into a dict when valid, else return the raw string."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return str(raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def openai_tools_to_sentry_definitions(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Convert OpenAI function-calling tool schemas into Sentry tool definitions.

    Args:
        tools: OpenAI-formatted tools list (e.g. [{"type": "function", "function": {...}}]).

    Returns:
        List of flat dicts with name, description, and optional parameters.
    """
    if not tools:
        return []
    definitions: list[dict[str, Any]] = []
    for tool in tools:
        if tool.get("type") == "function" and isinstance(tool.get("function"), dict):
            fn = tool["function"]
            entry: dict[str, Any] = {
                "name": fn.get("name", ""),
                "description": fn.get("description", ""),
            }
            if "parameters" in fn:
                entry["parameters"] = fn["parameters"]
            definitions.append(entry)
        else:
            definitions.append(dict(tool))
    return definitions


def openai_messages_to_sentry_parts(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert OpenAI-style chat messages to Sentry {role, parts} format.

    System messages are omitted here because Sentry expects system prompts in
    `gen_ai.system_instructions` rather than `gen_ai.input.messages`.

    Args:
        messages: List of OpenAI-style message dictionaries.

    Returns:
        List of Sentry `{role, parts}` message objects.
    """
    converted: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role", "user")
        if role == "system":
            continue

        # Already in {role, parts} format
        if isinstance(msg.get("parts"), list):
            converted.append({"role": role, "parts": msg["parts"]})
            continue

        parts: list[dict[str, Any]] = []

        if role == "tool":
            content = msg.get("content", "")
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False)
            tool_part: dict[str, Any] = {
                "type": "tool_call_response",
                "id": str(msg.get("tool_call_id") or msg.get("id") or ""),
                "content": content,
            }
            if msg.get("name"):
                tool_part["name"] = str(msg["name"])
            parts.append(tool_part)
            converted.append({"role": "tool", "parts": parts})
            continue

        # Preserve reasoning if present on assistant messages
        reasoning = msg.get("reasoning") or msg.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning.strip():
            parts.append({"type": "reasoning", "content": reasoning.strip()})

        content = msg.get("content")
        if isinstance(content, str) and content:
            parts.append({"type": "text", "content": content})
        elif isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append({"type": "text", "content": str(item.get("text") or item.get("content") or "")})

        for idx, tc in enumerate(msg.get("tool_calls") or []):
            if isinstance(tc, ToolCallResult):
                parts.append(
                    {
                        "type": "tool_call",
                        "id": tc.id,
                        "name": tc.name,
                        "arguments": _parse_arguments(tc.arguments_raw),
                    }
                )
            elif isinstance(tc, dict):
                fn = tc.get("function") if isinstance(tc.get("function"), dict) else tc
                parts.append(
                    {
                        "type": "tool_call",
                        "id": str(tc.get("id") or f"call_{idx}"),
                        "name": str(fn.get("name") or ""),
                        "arguments": _parse_arguments(fn.get("arguments", "{}")),
                    }
                )

        if parts:
            converted.append({"role": role, "parts": parts})

    return converted


def build_assistant_output_messages(
    *,
    public_text: str | None = None,
    private_reasoning: str | None = None,
    model_reasoning: str | None = None,
    tool_calls: list[ToolCallResult] | None = None,
) -> list[dict[str, Any]]:
    """Build Sentry `gen_ai.output.messages` separating reasoning from visible text.

    Args:
        public_text: User/village-visible speech or text output.
        private_reasoning: Agent's private reasoning (e.g. from tool argument or THOUGHTS).
        model_reasoning: Model-emitted reasoning (`reasoning_content` or `<think>` block).
        tool_calls: Tool calls requested by the model.

    Returns:
        Single-element list containing the assistant `{role, parts}` message.
    """
    parts: list[dict[str, Any]] = []

    reasoning_chunks: list[str] = []
    if model_reasoning and model_reasoning.strip():
        reasoning_chunks.append(model_reasoning.strip())
    if private_reasoning and private_reasoning.strip():
        if not reasoning_chunks or private_reasoning.strip() not in reasoning_chunks[0]:
            reasoning_chunks.append(private_reasoning.strip())
    if reasoning_chunks:
        parts.append({"type": "reasoning", "content": "\n\n".join(reasoning_chunks)})

    if public_text and public_text.strip():
        parts.append({"type": "text", "content": public_text.strip()})

    for tc in tool_calls or []:
        parts.append(
            {
                "type": "tool_call",
                "id": tc.id,
                "name": tc.name,
                "arguments": _parse_arguments(tc.arguments_raw),
            }
        )

    if not parts:
        parts.append({"type": "text", "content": ""})

    return [{"role": "assistant", "parts": parts}]


def dumps_json(value: Any) -> str:
    """Serialize any Python value to a compact JSON string for Sentry span attributes."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)
