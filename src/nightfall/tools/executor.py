"""Validated tool execution and low-cardinality Sentry error classification."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from nightfall.game.roles import Phase, Role
from nightfall.game.state import GameState
from nightfall.tools.models import TOOL_ARG_MODELS
from nightfall.tools.schemas import allowed_tool_names


@dataclass(slots=True)
class ToolExecutionResult:
    """Outcome of validating and executing a single agent tool call."""

    ok: bool
    tool_name: str
    data: dict[str, Any] = field(default_factory=dict)
    error_type: str | None = None
    error_message: str | None = None
    parsed_args: dict[str, Any] | None = None


class ToolExecutor:
    """Validates tool calls against Pydantic schemas and authoritative GameState."""

    def execute(
        self,
        *,
        state: GameState,
        actor_name: str,
        phase: Phase,
        tool_name: str,
        raw_arguments: str | dict[str, Any],
        night_step: str | None = None,
    ) -> ToolExecutionResult:
        """Validate and execute one tool call without leaking hidden information.

        Low-cardinality `error_type` codes emitted on failure:
        - `UnknownTool`
        - `WrongPhase`
        - `MalformedArguments`
        - `InvalidTarget`
        - `DeadTarget`
        - `SelfVote`

        Args:
            state: Authoritative GameState.
            actor_name: Acting player's name.
            phase: Current game phase.
            tool_name: Tool name requested by the model.
            raw_arguments: JSON string or dict of tool arguments.
            night_step: Optional night sub-step ("whisper" or "bite").

        Returns:
            ToolExecutionResult indicating success or structured validation error.
        """
        if tool_name not in TOOL_ARG_MODELS:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error_type="UnknownTool",
                error_message=f"Unknown tool '{tool_name}'.",
            )

        actor = state.get_player(actor_name)
        if not actor.alive:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error_type="WrongPhase",
                error_message=f"Dead player {actor.name} cannot act.",
            )

        permitted = allowed_tool_names(actor.role, phase, night_step=night_step)
        if tool_name not in permitted:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error_type="WrongPhase",
                error_message=(
                    f"Tool '{tool_name}' is not allowed for {actor.role.value} "
                    f"during {phase.value} (allowed: {', '.join(permitted) or 'none'})."
                ),
            )

        # Parse JSON arguments
        if isinstance(raw_arguments, str):
            try:
                loaded = json.loads(raw_arguments)
            except json.JSONDecodeError as exc:
                return ToolExecutionResult(
                    ok=False,
                    tool_name=tool_name,
                    error_type="MalformedArguments",
                    error_message=f"Arguments are not valid JSON: {exc.msg}",
                )
        elif isinstance(raw_arguments, dict):
            loaded = raw_arguments
        else:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error_type="MalformedArguments",
                error_message="Arguments must be a JSON object.",
            )

        if not isinstance(loaded, dict):
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error_type="MalformedArguments",
                error_message="Arguments must decode to a JSON object.",
            )

        # Validate with Pydantic
        model_cls = TOOL_ARG_MODELS[tool_name]
        try:
            validated = model_cls.model_validate(loaded)
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = ".".join(str(x) for x in first.get("loc", ()))
            msg = f"{loc}: {first.get('msg', 'invalid')}" if loc else str(first.get("msg", "invalid"))
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                error_type="MalformedArguments",
                error_message=f"Invalid arguments for '{tool_name}': {msg}",
            )

        parsed = validated.model_dump()

        # Dispatch domain rules
        if tool_name == "whisper_to_coven":
            return ToolExecutionResult(
                ok=True,
                tool_name=tool_name,
                parsed_args=parsed,
                data={"ok": True, "delivered_to": "coven", "message": parsed["message"]},
            )

        if tool_name == "speak":
            return ToolExecutionResult(
                ok=True,
                tool_name=tool_name,
                parsed_args=parsed,
                data={"ok": True, "public_message": parsed["public_message"]},
            )

        if tool_name == "bite":
            return self._validate_target_action(
                state=state,
                actor_name=actor.name,
                tool_name=tool_name,
                parsed=parsed,
                allow_self=False,
                self_error_type="InvalidTarget",
                forbid_fellow_vampires=True,
            )

        if tool_name == "inspect":
            result = self._validate_target_action(
                state=state,
                actor_name=actor.name,
                tool_name=tool_name,
                parsed=parsed,
                allow_self=False,
                self_error_type="InvalidTarget",
            )
            if result.ok:
                target_player = state.get_player(result.data["target"])
                is_vampire = target_player.role == Role.VAMPIRE
                result.data["is_vampire"] = is_vampire
                result.data["verdict"] = "vampire" if is_vampire else "not vampire"
            return result

        if tool_name == "protect":
            result = self._validate_target_action(
                state=state,
                actor_name=actor.name,
                tool_name=tool_name,
                parsed=parsed,
                allow_self=True,
                self_error_type="InvalidTarget",
            )
            if result.ok and actor.last_protected_target == result.data["target"]:
                return ToolExecutionResult(
                    ok=False,
                    tool_name=tool_name,
                    parsed_args=parsed,
                    error_type="InvalidTarget",
                    error_message=(
                        f"Cannot protect {result.data['target']} two nights in a row. "
                        f"Choose a different living player."
                    ),
                )
            return result

        if tool_name == "accuse":
            result = self._validate_target_action(
                state=state,
                actor_name=actor.name,
                tool_name=tool_name,
                parsed=parsed,
                allow_self=False,
                self_error_type="SelfVote",
            )
            if result.ok:
                result.data["reason"] = parsed["reason"]
            return result

        if tool_name == "vote":
            if parsed["target"].lower() == "abstain":
                parsed["target"] = "abstain"
                return ToolExecutionResult(
                    ok=True,
                    tool_name=tool_name,
                    parsed_args=parsed,
                    data={"ok": True, "target": "abstain"},
                )
            return self._validate_target_action(
                state=state,
                actor_name=actor.name,
                tool_name=tool_name,
                parsed=parsed,
                allow_self=False,
                self_error_type="SelfVote",
            )

        return ToolExecutionResult(
            ok=False,
            tool_name=tool_name,
            error_type="UnknownTool",
            error_message=f"Unhandled tool '{tool_name}'.",
        )

    @staticmethod
    def _validate_target_action(
        *,
        state: GameState,
        actor_name: str,
        tool_name: str,
        parsed: dict[str, Any],
        allow_self: bool,
        self_error_type: str,
        forbid_fellow_vampires: bool = False,
    ) -> ToolExecutionResult:
        """Validate that `target` resolves to an eligible living player."""
        raw_target = str(parsed["target"])
        resolved = state.find_player_name(raw_target)
        if resolved is None:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                parsed_args=parsed,
                error_type="InvalidTarget",
                error_message=(
                    f"Unknown player '{raw_target}'. Living players: {', '.join(state.living_names())}."
                ),
            )

        target_player = state.get_player(resolved)
        if not target_player.alive:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                parsed_args=parsed,
                error_type="DeadTarget",
                error_message=(
                    f"Cannot target {target_player.name}: they are already dead. "
                    f"Living players: {', '.join(state.living_names())}."
                ),
            )

        if not allow_self and target_player.name == actor_name:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                parsed_args=parsed,
                error_type=self_error_type,
                error_message=f"You cannot target yourself ({actor_name}) with '{tool_name}'.",
            )

        if forbid_fellow_vampires and target_player.role == Role.VAMPIRE:
            return ToolExecutionResult(
                ok=False,
                tool_name=tool_name,
                parsed_args=parsed,
                error_type="InvalidTarget",
                error_message=f"Cannot bite {target_player.name}: they are a fellow vampire.",
            )

        parsed["target"] = target_player.name
        return ToolExecutionResult(
            ok=True,
            tool_name=tool_name,
            parsed_args=parsed,
            data={"ok": True, "target": target_player.name},
        )
