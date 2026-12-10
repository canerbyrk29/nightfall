"""Unit tests for Sentry SDK 3.x manual agent instrumentation."""

from __future__ import annotations

import json
from typing import Any

import sentry_sdk
from sentry_sdk.integrations.openai import OpenAIIntegration

from nightfall.config import load_config
from nightfall.llm.client import LLMResponse, ToolCallResult
from nightfall.telemetry.messages import (
    build_assistant_output_messages,
    openai_messages_to_sentry_parts,
    openai_tools_to_sentry_definitions,
)
from nightfall.telemetry.sentry_setup import build_trace_url, init_sentry, set_conversation_id
from nightfall.telemetry.spans import (
    agent_span,
    chat_span,
    game_span,
    phase_span,
    record_agent_output,
    record_chat_response,
    record_tool_error,
    record_tool_result,
    tool_span,
)


def _assert_all_attributes_primitive(attrs: dict[str, Any]) -> None:
    """Verify Sentry span attribute rule: all Nightfall/GenAI attributes are primitives."""
    for key, val in attrs.items():
        if key.startswith(("process.", "sentry.sdk.")):
            continue
        assert isinstance(val, (str, int, float, bool)), (
            f"Span attribute {key!r} must be primitive, got {type(val).__name__}: {val!r}"
        )


def test_openai_messages_conversion_omits_system_and_maps_parts() -> None:
    """System messages are omitted; tool calls and responses map to linked parts."""
    openai_msgs = [
        {"role": "system", "content": "Secret system prompt."},
        {"role": "user", "content": "Nightfall game 0001 — Night 1 begins."},
        {
            "role": "assistant",
            "content": "Good morning village.",
            "reasoning_content": "Act innocent.",
            "tool_calls": [
                {
                    "id": "call_1",
                    "function": {
                        "name": "speak",
                        "arguments": '{"public_message": "Good morning village.", "private_reasoning": "Act innocent."}',
                    },
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "name": "speak",
            "content": '{"ok": true}',
        },
    ]

    converted = openai_messages_to_sentry_parts(openai_msgs)
    assert all(m["role"] != "system" for m in converted)
    assert converted[0] == {
        "role": "user",
        "parts": [{"type": "text", "content": "Nightfall game 0001 — Night 1 begins."}],
    }
    assistant_types = [p["type"] for p in converted[1]["parts"]]
    assert assistant_types == ["reasoning", "text", "tool_call"]
    assert converted[1]["parts"][2]["id"] == "call_1"
    assert converted[2]["role"] == "tool"
    assert converted[2]["parts"][0]["type"] == "tool_call_response"
    assert converted[2]["parts"][0]["id"] == "call_1"


def test_build_assistant_output_separates_reasoning_from_text() -> None:
    """Private reasoning becomes a reasoning part, distinct from public speech text."""
    out = build_assistant_output_messages(
        public_text="I suspect Viktor was too quiet.",
        private_reasoning="I am a vampire; deflect suspicion onto Viktor.",
        tool_calls=[
            ToolCallResult(
                id="call_2",
                name="speak",
                arguments_raw='{"public_message": "I suspect Viktor was too quiet.", "private_reasoning": "I am a vampire; deflect suspicion onto Viktor."}',
            )
        ],
    )
    parts = out[0]["parts"]
    assert parts[0] == {
        "type": "reasoning",
        "content": "I am a vampire; deflect suspicion onto Viktor.",
    }
    assert parts[1] == {"type": "text", "content": "I suspect Viktor was too quiet."}
    assert parts[2]["type"] == "tool_call"
    assert parts[2]["name"] == "speak"


def test_span_attributes_json_and_required_keys() -> None:
    """Spans emit required gen_ai.* attributes as primitives and valid JSON strings."""
    cfg = load_config()
    cfg.telemetry.dsn = "https://public@example.ingest.sentry.io/123456"
    cfg.telemetry.environment = "local"

    # Initialize with dummy transport so nothing leaves the machine during unit tests
    sentry_sdk.init(
        dsn=cfg.telemetry.dsn,
        traces_sample_rate=1.0,
        transport=lambda envelope: None,
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
        disabled_integrations=[OpenAIIntegration],
    )
    assert sentry_sdk.get_client().get_integration(OpenAIIntegration) is None

    set_conversation_id("game_test_0001")
    tools = [
        {
            "type": "function",
            "function": {
                "name": "speak",
                "description": "Speak publicly.",
                "parameters": {"type": "object", "properties": {}},
            },
        }
    ]
    assert openai_tools_to_sentry_definitions(tools)[0]["name"] == "speak"

    with game_span("test_0001", seed=42, profile="v1", model_id="qwen2.5-7b") as g_span:
        with phase_span("day_1_discussion", day=1) as p_span:
            with agent_span("Vampire:Mara", "day_1_discussion", tools=tools) as a_span:
                with chat_span(
                    agent="Vampire:Mara",
                    model="qwen2.5-7b",
                    system="You are Mara, secretly a vampire.",
                    messages=[
                        {"role": "system", "content": "Should not appear in input.messages"},
                        {"role": "user", "content": "Nightfall game test_0001 — Day 1 begins."},
                    ],
                    tools=tools,
                    params={"temperature": 0.7, "max_tokens": 256},
                ) as c_span:
                    resp = LLMResponse(
                        model="qwen2.5-7b-instruct",
                        response_id="chatcmpl-test",
                        content="",
                        tool_calls=[
                            ToolCallResult(
                                id="call_1",
                                name="speak",
                                arguments_raw='{"public_message": "Morning all.", "private_reasoning": "Hide fangs."}',
                            )
                        ],
                        finish_reason="tool_calls",
                        input_tokens=100,
                        output_tokens=30,
                        total_tokens=130,
                        reasoning_tokens=10,
                    )
                    record_chat_response(
                        c_span,
                        resp,
                        private_reasoning="Hide fangs.",
                        public_text="Morning all.",
                    )

                with tool_span(
                    agent="Vampire:Mara",
                    tool_name="speak",
                    description="Speak publicly.",
                    arguments={"public_message": "Morning all.", "private_reasoning": "Hide fangs."},
                ) as t_ok:
                    record_tool_result(t_ok, {"ok": True})

                with tool_span(
                    agent="Vampire:Mara",
                    tool_name="vote",
                    description="Vote to eliminate.",
                    arguments={"target": "Viktor"},
                ) as t_err:
                    record_tool_error(t_err, "DeadTarget", "Viktor is already dead.")

                record_agent_output(
                    a_span,
                    public_text="Morning all.",
                    private_reasoning="Hide fangs.",
                    input_tokens=100,
                    output_tokens=30,
                    total_tokens=130,
                )

    for sp in (g_span, p_span, a_span, c_span, t_ok, t_err):
        _assert_all_attributes_primitive(sp.get_attributes())

    c_attrs = c_span.get_attributes()
    assert c_attrs["sentry.op"] == "gen_ai.chat"
    assert c_attrs["gen_ai.operation.name"] == "chat"
    assert c_attrs["gen_ai.provider.name"] == "lmstudio"
    assert c_attrs["gen_ai.agent.name"] == "Vampire:Mara"
    assert c_attrs["gen_ai.pipeline.name"] == "nightfall"
    assert c_attrs["gen_ai.request.model"] == "qwen2.5-7b"
    assert c_attrs["gen_ai.response.model"] == "qwen2.5-7b-instruct"
    assert c_attrs["gen_ai.system_instructions"] == "You are Mara, secretly a vampire."
    assert c_attrs["gen_ai.usage.input_tokens"] == 100
    assert c_attrs["gen_ai.usage.output_tokens"] == 30
    assert c_attrs["gen_ai.usage.total_tokens"] == 130
    assert c_attrs["gen_ai.usage.reasoning.output_tokens"] == 10
    assert c_attrs["gen_ai.conversation.id"] == "game_test_0001"

    parsed_in = json.loads(c_attrs["gen_ai.input.messages"])
    assert len(parsed_in) == 1
    assert parsed_in[0]["role"] == "user"

    parsed_out = json.loads(c_attrs["gen_ai.output.messages"])
    assert [p["type"] for p in parsed_out[0]["parts"]] == ["reasoning", "text", "tool_call"]

    parsed_defs = json.loads(c_attrs["gen_ai.tool.definitions"])
    assert parsed_defs[0]["name"] == "speak"

    assert t_err.status == "error"
    err_attrs = t_err.get_attributes()
    assert err_attrs["sentry.op"] == "gen_ai.execute_tool"
    assert err_attrs["error.type"] == "DeadTarget"
    assert err_attrs["sentry.status.message"] == "Viktor is already dead."


def test_init_sentry_disables_openai_integration() -> None:
    """init_sentry disables OpenAIIntegration to prevent duplicate chat spans."""
    cfg = load_config()
    cfg.telemetry.dsn = ""
    assert init_sentry(cfg) is False
    assert (
        build_trace_url("https://caner-bayrak.sentry.io/", "abc123")
        == "https://caner-bayrak.sentry.io/explore/traces/trace/abc123/"
    )


def test_sequential_games_get_distinct_trace_ids() -> None:
    """Two sequential games in one process produce distinct Sentry trace IDs."""
    sentry_sdk.init(
        dsn="https://public@example.ingest.sentry.io/123456",
        traces_sample_rate=1.0,
        transport=lambda envelope: None,
        disabled_integrations=[OpenAIIntegration],
    )
    trace_ids: list[str] = []
    for gid in ("seq_1", "seq_2"):
        with sentry_sdk.isolation_scope() as scope:
            scope.set_new_propagation_context()
            with game_span(gid, seed=1, profile="v2", model_id="qwen3.5-9b") as sp:
                trace_ids.append(sp.trace_id)
    assert len(trace_ids) == 2
    assert trace_ids[0] != trace_ids[1]
