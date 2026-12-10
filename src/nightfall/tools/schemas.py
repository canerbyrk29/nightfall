"""OpenAI function-calling JSON schemas and per-turn tool filtering for Nightfall."""

from __future__ import annotations

from typing import Any

from nightfall.game.roles import Phase, Role


def _fn_tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    """Build an OpenAI function tool schema."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


TOOL_SCHEMAS: dict[str, dict[str, Any]] = {
    "whisper_to_coven": _fn_tool(
        name="whisper_to_coven",
        description="Send a private whisper visible only to your fellow vampires during the night.",
        properties={
            "message": {
                "type": "string",
                "description": "Message shared privately with the vampire coven.",
            },
            "private_reasoning": {
                "type": "string",
                "description": "Your secret internal reasoning (not shared with anyone).",
            },
        },
        required=["message", "private_reasoning"],
    ),
    "bite": _fn_tool(
        name="bite",
        description="Choose one living non-vampire villager to bite tonight.",
        properties={
            "target": {
                "type": "string",
                "description": "Exact name of a living non-vampire player to bite.",
            },
            "private_reasoning": {
                "type": "string",
                "description": "Your secret internal reasoning for choosing this target.",
            },
        },
        required=["target", "private_reasoning"],
    ),
    "inspect": _fn_tool(
        name="inspect",
        description="Inspect one living player to learn whether they are a vampire or not.",
        properties={
            "target": {
                "type": "string",
                "description": "Exact name of another living player to inspect.",
            },
            "private_reasoning": {
                "type": "string",
                "description": "Your secret internal reasoning for inspecting this player.",
            },
        },
        required=["target", "private_reasoning"],
    ),
    "protect": _fn_tool(
        name="protect",
        description="Protect one living player from being bitten tonight (cannot protect the same player two nights in a row).",
        properties={
            "target": {
                "type": "string",
                "description": "Exact name of a living player to protect tonight.",
            },
            "private_reasoning": {
                "type": "string",
                "description": "Your secret internal reasoning for protecting this player.",
            },
        },
        required=["target", "private_reasoning"],
    ),
    "speak": _fn_tool(
        name="speak",
        description="Speak publicly to the village during day discussion while keeping your private reasoning hidden.",
        properties={
            "public_message": {
                "type": "string",
                "description": "What you say out loud to the entire village.",
            },
            "private_reasoning": {
                "type": "string",
                "description": "Your secret internal thoughts (never shared with the village).",
            },
        },
        required=["public_message", "private_reasoning"],
    ),
    "accuse": _fn_tool(
        name="accuse",
        description="Publicly accuse another living player of being a vampire with your stated reason.",
        properties={
            "target": {
                "type": "string",
                "description": "Exact name of another living player to accuse.",
            },
            "reason": {
                "type": "string",
                "description": "Your public explanation to the village for accusing this player.",
            },
            "private_reasoning": {
                "type": "string",
                "description": "Your secret internal thoughts (never shared with the village).",
            },
        },
        required=["target", "reason", "private_reasoning"],
    ),
    "vote": _fn_tool(
        name="vote",
        description="Cast your public vote to eliminate a living player, or pass 'abstain' to abstain.",
        properties={
            "target": {
                "type": "string",
                "description": "Exact name of another living player to vote out, or 'abstain'.",
            },
            "private_reasoning": {
                "type": "string",
                "description": "Your secret internal reasoning for this vote.",
            },
        },
        required=["target", "private_reasoning"],
    ),
}

TOOL_DESCRIPTIONS: dict[str, str] = {
    name: schema["function"]["description"] for name, schema in TOOL_SCHEMAS.items()
}


def allowed_tool_names(
    role: Role,
    phase: Phase,
    *,
    night_step: str | None = None,
) -> list[str]:
    """Return the tool names permitted for a player's role and current phase/sub-step."""
    if phase == Phase.NIGHT:
        if role == Role.VAMPIRE:
            if night_step == "whisper":
                return ["whisper_to_coven"]
            if night_step == "bite":
                return ["bite"]
            return ["whisper_to_coven", "bite"]
        if role == Role.SEER:
            return ["inspect"]
        if role == Role.DOCTOR:
            return ["protect"]
        return []

    if phase == Phase.DAY_DISCUSSION:
        return ["speak", "accuse"]

    if phase == Phase.DAY_VOTE:
        return ["vote"]

    return []


def get_tools_for_turn(
    role: Role,
    phase: Phase,
    *,
    night_step: str | None = None,
) -> list[dict[str, Any]]:
    """Return OpenAI tool schemas strictly filtered to the agent's valid actions."""
    return [
        TOOL_SCHEMAS[name]
        for name in allowed_tool_names(role, phase, night_step=night_step)
    ]
