"""Milestone 1 smoke tests for configuration loading and LLM helpers."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from nightfall.config import GameConfig, RolesConfig, load_config
from nightfall.llm.client import LMStudioClient, extract_inline_think
from nightfall.llm.tokens import estimate_messages_tokens, estimate_tokens


def test_load_default_config() -> None:
    """Default YAML and personas load cleanly with 6 players."""
    cfg = load_config()
    assert cfg.game.players == 6
    assert cfg.game.roles.total == 6
    assert len(cfg.personas) >= 6
    assert cfg.agent.profile == "v1"


def test_role_sum_validation() -> None:
    """Mismatched role counts and player count raise a validation error."""
    with pytest.raises(ValueError, match="Role counts sum"):
        GameConfig(players=7, roles=RolesConfig(vampire=2, seer=1, doctor=1, villager=2))


def test_extract_inline_think() -> None:
    """<think> blocks are separated from visible assistant text."""
    reasoning, visible = extract_inline_think("<think>Secret vampire plan</think>\nHello village!")
    assert reasoning == "Secret vampire plan"
    assert visible == "Hello village!"


def test_parse_response_with_tool_call() -> None:
    """LMStudioClient._parse_response extracts tool calls, tokens, and reasoning."""
    fake_raw = SimpleNamespace(
        id="chatcmpl-123",
        model="qwen2.5-7b-instruct",
        choices=[
            SimpleNamespace(
                finish_reason="tool_calls",
                message=SimpleNamespace(
                    content="",
                    reasoning_content="Stay calm and blend in.",
                    tool_calls=[
                        SimpleNamespace(
                            id="call_1",
                            function=SimpleNamespace(
                                name="speak",
                                arguments='{"public_message": "Good morning.", "private_reasoning": "Hide my fangs."}',
                            ),
                        )
                    ],
                ),
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=120,
            completion_tokens=45,
            total_tokens=165,
            completion_tokens_details=SimpleNamespace(reasoning_tokens=12),
        ),
    )
    parsed = LMStudioClient._parse_response(fake_raw, requested_model="qwen2.5-7b-instruct", latency_ms=250.0)
    assert parsed.model == "qwen2.5-7b-instruct"
    assert parsed.response_id == "chatcmpl-123"
    assert parsed.reasoning_content == "Stay calm and blend in."
    assert len(parsed.tool_calls) == 1
    assert parsed.tool_calls[0].name == "speak"
    assert parsed.input_tokens == 120
    assert parsed.output_tokens == 45
    assert parsed.total_tokens == 165
    assert parsed.reasoning_tokens == 12


def test_token_estimation() -> None:
    """Rough token estimation returns positive counts for non-empty inputs."""
    assert estimate_tokens("") == 0
    assert estimate_tokens("hello world!") > 0
    count = estimate_messages_tokens(
        [{"role": "user", "content": "Who is the vampire?"}],
        system_prompt="You are a villager.",
    )
    assert count > 10
