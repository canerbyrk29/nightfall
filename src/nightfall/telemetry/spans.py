"""Reusable Sentry Python SDK 3.x span helpers for Nightfall."""

from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterator

import sentry_sdk

from nightfall.llm.client import LLMResponse
from nightfall.telemetry.messages import (
    build_assistant_output_messages,
    dumps_json,
    openai_messages_to_sentry_parts,
    openai_tools_to_sentry_definitions,
)

PIPELINE_NAME = "nightfall"
PROVIDER_NAME = "lmstudio"


@contextmanager
def game_span(
    game_id: str,
    *,
    seed: int,
    profile: str,
    model_id: str,
) -> Iterator[Any]:
    """Root span wrapping an entire Nightfall game run."""
    with sentry_sdk.start_span(
        name=f"game Nightfall #{game_id}",
        attributes={
            "sentry.op": "game.run",
            "game.id": str(game_id),
            "game.seed": int(seed),
            "agent.profile": str(profile),
            "model.id": str(model_id),
            "gen_ai.pipeline.name": PIPELINE_NAME,
        },
    ) as span:
        yield span


@contextmanager
def phase_span(phase: str, *, day: int | None = None) -> Iterator[Any]:
    """Span wrapping one game phase (e.g. night_1, day_1_discussion, day_1_vote)."""
    attrs: dict[str, Any] = {
        "sentry.op": "game.phase",
        "game.phase": phase,
    }
    if day is not None:
        attrs["game.day"] = int(day)
    with sentry_sdk.start_span(name=f"phase {phase}", attributes=attrs) as span:
        yield span


@contextmanager
def agent_span(
    agent: str,
    phase: str,
    *,
    system_instructions: str | None = None,
    input_messages: list[dict[str, Any]] | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> Iterator[Any]:
    """Container span (`gen_ai.invoke_agent`) for a single agent turn.

    Args:
        agent: Low-cardinality agent name in `"{Role}:{Name}"` format (e.g. `"Vampire:Mara"`).
        phase: Current game phase name (e.g. `"night_1"`).
        system_instructions: Optional system prompt for the agent.
        input_messages: Optional OpenAI or Sentry-formatted input messages.
        tools: Optional OpenAI tool schemas available to the agent this turn.
    """
    attrs: dict[str, Any] = {
        "sentry.op": "gen_ai.invoke_agent",
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.agent.name": agent,
        "gen_ai.pipeline.name": PIPELINE_NAME,
        "game.phase": phase,
    }
    if system_instructions:
        attrs["gen_ai.system_instructions"] = system_instructions
    if input_messages is not None:
        sentry_msgs = openai_messages_to_sentry_parts(input_messages)
        attrs["gen_ai.input.messages"] = json.dumps(sentry_msgs, ensure_ascii=False)
    if tools:
        defs = openai_tools_to_sentry_definitions(tools)
        attrs["gen_ai.tool.definitions"] = json.dumps(defs, ensure_ascii=False)

    with sentry_sdk.start_span(name=f"invoke_agent {agent}", attributes=attrs) as span:
        yield span


def record_agent_output(
    span: Any,
    *,
    public_text: str | None = None,
    private_reasoning: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    total_tokens: int | None = None,
) -> None:
    """Record summarized output messages and optional token totals on an agent span."""
    output_msgs = build_assistant_output_messages(
        public_text=public_text,
        private_reasoning=private_reasoning,
    )
    span.set_attribute("gen_ai.output.messages", json.dumps(output_msgs, ensure_ascii=False))
    if input_tokens is not None:
        span.set_attribute("gen_ai.usage.input_tokens", int(input_tokens))
    if output_tokens is not None:
        span.set_attribute("gen_ai.usage.output_tokens", int(output_tokens))
    if total_tokens is not None:
        span.set_attribute("gen_ai.usage.total_tokens", int(total_tokens))


@contextmanager
def chat_span(
    agent: str,
    model: str,
    system: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    params: dict[str, Any] | None = None,
) -> Iterator[Any]:
    """Model request span (`gen_ai.chat`), sibling to any subsequent `execute_tool` spans.

    Args:
        agent: Agent name (`"{Role}:{Name}"`).
        model: Raw requested model ID string.
        system: System prompt string (stored in `gen_ai.system_instructions`).
        messages: OpenAI-style chat messages (system messages are excluded from input messages).
        tools: Optional OpenAI tool schemas offered to the model.
        params: Optional generation params (`temperature`, `max_tokens`, `seed`, etc.).
    """
    sentry_input = openai_messages_to_sentry_parts(messages)
    attrs: dict[str, Any] = {
        "sentry.op": "gen_ai.chat",
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": PROVIDER_NAME,
        "gen_ai.request.model": model,
        "gen_ai.agent.name": agent,
        "gen_ai.pipeline.name": PIPELINE_NAME,
        "gen_ai.system_instructions": system,
        "gen_ai.input.messages": json.dumps(sentry_input, ensure_ascii=False),
    }
    if tools:
        defs = openai_tools_to_sentry_definitions(tools)
        attrs["gen_ai.tool.definitions"] = json.dumps(defs, ensure_ascii=False)

    if params:
        if params.get("temperature") is not None:
            attrs["gen_ai.request.temperature"] = float(params["temperature"])
        if params.get("max_tokens") is not None:
            attrs["gen_ai.request.max_tokens"] = int(params["max_tokens"])
        if params.get("seed") is not None:
            attrs["gen_ai.request.seed"] = str(params["seed"])
        if params.get("reasoning_effort") is not None:
            attrs["nightfall.reasoning_effort"] = str(params["reasoning_effort"])

    with sentry_sdk.start_span(name=f"chat {model}", attributes=attrs) as span:
        yield span


def record_chat_response(
    span: Any,
    response: LLMResponse,
    private_reasoning: str | None = None,
    public_text: str | None = None,
) -> None:
    """Populate response, output messages, and token usage attributes on a `gen_ai.chat` span.

    Separates `private_reasoning` / model `reasoning_content` into `{"type": "reasoning"}`
    parts and `public_text` into `{"type": "text"}` parts.
    """
    span.set_attribute("gen_ai.response.model", response.model)
    if response.response_id:
        span.set_attribute("gen_ai.response.id", str(response.response_id))
    if response.finish_reason:
        span.set_attribute(
            "gen_ai.response.finish_reasons",
            json.dumps([response.finish_reason]),
        )

    visible = public_text if public_text is not None else response.content
    output_messages = build_assistant_output_messages(
        public_text=visible,
        private_reasoning=private_reasoning,
        model_reasoning=response.reasoning_content,
        tool_calls=response.tool_calls,
    )
    span.set_attribute("gen_ai.output.messages", json.dumps(output_messages, ensure_ascii=False))

    span.set_attribute("gen_ai.usage.input_tokens", int(response.input_tokens))
    span.set_attribute("gen_ai.usage.output_tokens", int(response.output_tokens))
    span.set_attribute("gen_ai.usage.total_tokens", int(response.total_tokens))
    if response.reasoning_tokens is not None:
        # Subset of output_tokens; never added to total_tokens.
        span.set_attribute("gen_ai.usage.reasoning.output_tokens", int(response.reasoning_tokens))


def record_chat_error(
    span: Any,
    error_type: str,
    message: str,
    *,
    exc: Exception | None = None,
    capture: bool = True,
) -> None:
    """Mark a `gen_ai.chat` span as failed with a low-cardinality `error.type`."""
    span.status = "error"
    span.set_attribute("error.type", error_type)
    span.set_attribute("sentry.status.message", message)
    if capture and exc is not None:
        sentry_sdk.capture_exception(exc)


@contextmanager
def tool_span(
    agent: str,
    tool_name: str,
    description: str,
    arguments: Any,
) -> Iterator[Any]:
    """Tool execution span (`gen_ai.execute_tool`), sibling to `gen_ai.chat`."""
    attrs: dict[str, Any] = {
        "sentry.op": "gen_ai.execute_tool",
        "gen_ai.operation.name": "execute_tool",
        "gen_ai.agent.name": agent,
        "gen_ai.pipeline.name": PIPELINE_NAME,
        "gen_ai.tool.name": tool_name,
        "gen_ai.tool.description": description,
        "gen_ai.tool.call.arguments": dumps_json(arguments),
    }
    with sentry_sdk.start_span(name=f"execute_tool {tool_name}", attributes=attrs) as span:
        yield span


def record_tool_result(span: Any, result: Any) -> None:
    """Record a serialized tool result on a `gen_ai.execute_tool` span."""
    span.set_attribute("gen_ai.tool.call.result", dumps_json(result))


def record_tool_error(span: Any, code: str, message: str) -> None:
    """Mark a `gen_ai.execute_tool` span as errored to populate Sentry's Tool Errors widget."""
    span.status = "error"
    span.set_attribute("error.type", code)
    span.set_attribute("sentry.status.message", message)
    span.set_attribute(
        "gen_ai.tool.call.result",
        json.dumps({"ok": False, "error_type": code, "message": message}, ensure_ascii=False),
    )
