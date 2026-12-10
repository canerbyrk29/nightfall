"""Sentry Agent Tracing instrumentation for Nightfall."""

from nightfall.telemetry.messages import (
    build_assistant_output_messages,
    openai_messages_to_sentry_parts,
    openai_tools_to_sentry_definitions,
)
from nightfall.telemetry.sentry_setup import (
    build_trace_url,
    flush_sentry,
    init_sentry,
    set_conversation_id,
    set_game_tags,
)
from nightfall.telemetry.spans import (
    PIPELINE_NAME,
    PROVIDER_NAME,
    agent_span,
    chat_span,
    game_span,
    phase_span,
    record_agent_output,
    record_chat_error,
    record_chat_response,
    record_tool_error,
    record_tool_result,
    tool_span,
)

__all__ = [
    "PIPELINE_NAME",
    "PROVIDER_NAME",
    "agent_span",
    "build_assistant_output_messages",
    "build_trace_url",
    "chat_span",
    "flush_sentry",
    "game_span",
    "init_sentry",
    "openai_messages_to_sentry_parts",
    "openai_tools_to_sentry_definitions",
    "phase_span",
    "record_agent_output",
    "record_chat_error",
    "record_chat_response",
    "record_tool_error",
    "record_tool_result",
    "set_conversation_id",
    "set_game_tags",
    "tool_span",
]
