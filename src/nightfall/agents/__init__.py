"""Agent runners, prompts, and memory builders for Nightfall."""

from nightfall.agents.memory_v1 import build_messages_v1
from nightfall.agents.memory_v2 import build_messages_v2
from nightfall.agents.player import AgentPlayer, ChatLLMProtocol, TurnOutcome, parse_thoughts_and_say
from nightfall.agents.prompts import (
    build_system_prompt_v1,
    build_system_prompt_v2,
    build_turn_instruction,
    build_turn_instruction_v2,
)

__all__ = [
    "AgentPlayer",
    "ChatLLMProtocol",
    "TurnOutcome",
    "build_messages_v1",
    "build_messages_v2",
    "build_system_prompt_v1",
    "build_system_prompt_v2",
    "build_turn_instruction",
    "build_turn_instruction_v2",
    "parse_thoughts_and_say",
]
