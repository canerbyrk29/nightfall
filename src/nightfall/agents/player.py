"""Single-turn agent execution: build isolated view -> chat -> validate/execute tool."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

from nightfall.agents.memory_v1 import build_messages_v1
from nightfall.agents.memory_v2 import build_messages_v2
from nightfall.agents.prompts import (
    build_system_prompt_v1,
    build_system_prompt_v2,
    build_system_prompt_v3,
)
from nightfall.config import NightfallConfig
from nightfall.game.events import build_agent_view
from nightfall.game.roles import Phase, Role
from nightfall.game.state import GameState, PlayerState
from nightfall.llm.client import LLMError, LLMResponse
from nightfall.logging.game_log import GameLogWriter
from nightfall.telemetry.spans import (
    agent_span,
    chat_span,
    record_agent_output,
    record_chat_error,
    record_chat_response,
    record_tool_error,
    record_tool_result,
    tool_span,
)
from nightfall.tools.executor import ToolExecutionResult, ToolExecutor
from nightfall.tools.schemas import TOOL_DESCRIPTIONS, get_tools_for_turn

_THOUGHTS_SAY_RE = re.compile(
    r"THOUGHTS\s*:\s*(.*?)\s*SAY\s*:\s*(.*)",
    re.DOTALL | re.IGNORECASE,
)


class ChatLLMProtocol(Protocol):
    """Protocol satisfied by LMStudioClient and test FakeLLMClient implementations."""

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> LLMResponse: ...


@dataclass(slots=True)
class TurnOutcome:
    """Result of running a single agent turn."""

    actor: str
    tool_name: str | None
    result: ToolExecutionResult | None
    public_text: str | None = None
    private_reasoning: str | None = None
    used_fallback: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0
    tool_errors: int = 0


def parse_thoughts_and_say(text: str) -> tuple[str | None, str]:
    """Parse v1 free-text `THOUGHTS: ... SAY: ...` replies using regex.

    Returns `(thoughts_or_None, public_speech)`. If the regex does not match, the
    entire raw text is returned as public speech (which can expose reasoning leaks
    in v1 traces!).
    """
    match = _THOUGHTS_SAY_RE.search(text or "")
    if not match:
        return None, (text or "").strip()
    thoughts = match.group(1).strip() or None
    say = match.group(2).strip()
    return thoughts, say


def _extract_reasoning_and_public(
    tool_name: str,
    raw_arguments: str,
    fallback_content: str,
) -> tuple[str | None, str | None]:
    """Pull private_reasoning and public-facing text out of tool arguments for Sentry spans."""
    try:
        parsed = json.loads(raw_arguments)
    except json.JSONDecodeError:
        return None, fallback_content or None

    if not isinstance(parsed, dict):
        return None, fallback_content or None

    private_reasoning = parsed.get("private_reasoning")
    if isinstance(private_reasoning, str):
        private_reasoning = private_reasoning.strip() or None
    else:
        private_reasoning = None

    public_text: str | None = None
    if tool_name == "speak":
        public_text = str(parsed.get("public_message") or "").strip() or None
    elif tool_name == "accuse":
        target = parsed.get("target", "")
        reason = parsed.get("reason", "")
        public_text = f"I accuse {target}: {reason}".strip()
    elif tool_name == "vote":
        public_text = f"I vote for {parsed.get('target', 'abstain')}."
    elif tool_name == "whisper_to_coven":
        public_text = str(parsed.get("message") or "").strip() or None
    elif tool_name in ("bite", "inspect", "protect"):
        public_text = f"[{tool_name} -> {parsed.get('target', '')}]"

    return private_reasoning, public_text


def select_reasoning_effort_v3(
    phase: Phase,
    night_step: str | None,
    attempt: int,
) -> str:
    """Choose adaptive model-level `reasoning_effort` for v3 turns.

    - Retry attempts (`attempt > 0`): `"none"` to break any thinking spiral immediately.
    - Strategic persuasion/coordination (`day_discussion`, `night` coven whisper): `"low"`
      for bounded chain-of-thought without runaway `<think>` truncations.
    - Structured execution turns (`bite`, `inspect`, `protect`, `day_vote`): `"none"`,
      relying on the tool's explicit `private_reasoning` argument instead of hidden thinking.
    """
    if attempt > 0:
        return "none"
    if phase == Phase.DAY_DISCUSSION:
        return "low"
    if phase == Phase.NIGHT and night_step == "whisper":
        return "low"
    return "none"


class AgentPlayer:
    """Executes one Nightfall agent turn with full Sentry tracing and JSONL logging."""

    def __init__(
        self,
        *,
        cfg: NightfallConfig,
        llm: ChatLLMProtocol,
        executor: ToolExecutor,
        game_log: GameLogWriter | None = None,
    ) -> None:
        self.cfg = cfg
        self.llm = llm
        self.executor = executor
        self.game_log = game_log

    def take_turn(
        self,
        *,
        state: GameState,
        player: PlayerState,
        phase: Phase,
        phase_label: str,
        model_id: str,
        night_step: str | None = None,
        discussion_round: int = 1,
    ) -> TurnOutcome:
        """Run one agent turn: build isolated context -> LLM call(s) -> tool validation/execution."""
        view = build_agent_view(state, player.name)
        tools = get_tools_for_turn(player.role, phase, night_step=night_step)
        is_v3 = state.profile == "v3"
        is_v2_plus = state.profile in ("v2", "v3")

        if is_v2_plus:
            system_prompt = (
                build_system_prompt_v3(view) if is_v3 else build_system_prompt_v2(view)
            )
            messages = build_messages_v2(
                view,
                phase=phase,
                system_prompt=system_prompt,
                tools=tools,
                token_budget=self.cfg.agent.token_budget,
                night_step=night_step,
                discussion_round=discussion_round,
                total_vampires=self.cfg.game.roles.vampire,
            )
            max_attempts = self.cfg.agent.max_steps_per_turn
            tool_choice: str = "required"
            # v2 raised max_tokens to 1536 (which worsened p95 latency); v3 restores 1024
            # and bounds thinking directly via model-level `reasoning_effort`.
            effective_max_tokens = (
                self.cfg.agent.max_tokens if is_v3 else max(self.cfg.agent.max_tokens, 1536)
            )
        else:
            system_prompt = build_system_prompt_v1(view)
            messages = build_messages_v1(
                view,
                phase=phase,
                night_step=night_step,
                discussion_round=discussion_round,
                total_vampires=self.cfg.game.roles.vampire,
            )
            # v1 uses a simple fixed retry count (2 total attempts) with no structured correction prompt.
            max_attempts = 2
            tool_choice = "auto"
            effective_max_tokens = self.cfg.agent.max_tokens

        total_in = 0
        total_out = 0
        total_tok = 0
        llm_calls = 0
        tool_errors = 0
        last_result: ToolExecutionResult | None = None
        last_tool_name: str | None = None
        final_public: str | None = None
        final_reasoning: str | None = None

        with agent_span(
            player.agent_name,
            phase_label,
            system_instructions=system_prompt,
            input_messages=messages,
            tools=tools,
        ) as a_span:
            convo = list(messages)

            for attempt in range(max_attempts):
                llm_calls += 1
                response: LLMResponse | None = None
                active_reasoning_effort = (
                    select_reasoning_effort_v3(phase, night_step, attempt) if is_v3 else None
                )

                chat_params: dict[str, Any] = {
                    "temperature": self.cfg.agent.temperature,
                    "max_tokens": effective_max_tokens,
                    "seed": state.seed,
                }
                if active_reasoning_effort is not None:
                    chat_params["reasoning_effort"] = active_reasoning_effort

                with chat_span(
                    agent=player.agent_name,
                    model=model_id,
                    system=system_prompt,
                    messages=convo,
                    tools=tools,
                    params=chat_params,
                ) as c_span:
                    try:
                        chat_kwargs: dict[str, Any] = {
                            "messages": [{"role": "system", "content": system_prompt}, *convo],
                            "tools": tools,
                            "tool_choice": tool_choice,
                            "temperature": self.cfg.agent.temperature,
                            "max_tokens": effective_max_tokens,
                            "model": model_id,
                        }
                        if active_reasoning_effort is not None:
                            chat_kwargs["reasoning_effort"] = active_reasoning_effort
                        response = self.llm.chat(**chat_kwargs)
                    except LLMError as exc:
                        record_chat_error(c_span, exc.error_type, str(exc), exc=exc)
                        self._log(
                            {
                                "kind": "llm_error",
                                "day": state.day,
                                "phase": phase_label,
                                "actor": player.name,
                                "agent": player.agent_name,
                                "error_type": exc.error_type,
                                "error_message": str(exc),
                            }
                        )
                        break

                    total_in += response.input_tokens
                    total_out += response.output_tokens
                    total_tok += response.total_tokens

                    # Determine reasoning vs visible text before ending the chat span
                    extracted_reasoning: str | None = response.reasoning_content
                    extracted_public: str | None = response.content or None

                    if response.tool_calls:
                        tc0 = response.tool_calls[0]
                        arg_reasoning, arg_public = _extract_reasoning_and_public(
                            tc0.name, tc0.arguments_raw, response.content
                        )
                        if arg_reasoning:
                            extracted_reasoning = arg_reasoning
                        if arg_public is not None:
                            extracted_public = arg_public
                    elif response.content:
                        parsed_thoughts, parsed_say = parse_thoughts_and_say(response.content)
                        if parsed_thoughts:
                            extracted_reasoning = parsed_thoughts
                        extracted_public = parsed_say

                    record_chat_response(
                        c_span,
                        response,
                        private_reasoning=extracted_reasoning,
                        public_text=extracted_public,
                    )

                self._log(
                    {
                        "kind": "llm_call",
                        "day": state.day,
                        "phase": phase_label,
                        "actor": player.name,
                        "role": player.role.value,
                        "agent": player.agent_name,
                        "model": response.model,
                        "attempt": attempt + 1,
                        "input_tokens": response.input_tokens,
                        "output_tokens": response.output_tokens,
                        "total_tokens": response.total_tokens,
                        "reasoning_tokens": response.reasoning_tokens,
                        "latency_ms": round(response.latency_ms, 2),
                        "finish_reason": response.finish_reason,
                        "tool_call_count": len(response.tool_calls),
                        "reasoning_effort": active_reasoning_effort,
                    }
                )

                # Case A: model returned a tool call — execute it in a SIBLING tool_span
                if response.tool_calls:
                    tc = response.tool_calls[0]
                    last_tool_name = tc.name
                    desc = TOOL_DESCRIPTIONS.get(tc.name, "Unknown tool")

                    with tool_span(
                        agent=player.agent_name,
                        tool_name=tc.name,
                        description=desc,
                        arguments=tc.arguments_raw,
                    ) as t_span:
                        exec_result = self.executor.execute(
                            state=state,
                            actor_name=player.name,
                            phase=phase,
                            tool_name=tc.name,
                            raw_arguments=tc.arguments_raw,
                            night_step=night_step,
                        )
                        if exec_result.ok:
                            record_tool_result(t_span, exec_result.data)
                        else:
                            tool_errors += 1
                            record_tool_error(
                                t_span,
                                exec_result.error_type or "ToolError",
                                exec_result.error_message or "Tool execution failed.",
                            )

                    last_result = exec_result
                    self._log(
                        {
                            "kind": "tool_call" if exec_result.ok else "tool_error",
                            "day": state.day,
                            "phase": phase_label,
                            "actor": player.name,
                            "role": player.role.value,
                            "agent": player.agent_name,
                            "tool_name": tc.name,
                            "arguments_raw": tc.arguments_raw,
                            "ok": exec_result.ok,
                            "error_type": exec_result.error_type,
                            "error_message": exec_result.error_message,
                            "result": exec_result.data if exec_result.ok else None,
                        }
                    )

                    if exec_result.ok:
                        parsed_args = exec_result.parsed_args or {}
                        final_reasoning = (
                            parsed_args.get("private_reasoning") or response.reasoning_content or None
                        )
                        if tc.name == "speak":
                            final_public = parsed_args.get("public_message")
                        elif tc.name == "accuse":
                            final_public = f"I accuse {parsed_args['target']}: {parsed_args['reason']}"
                        elif tc.name == "whisper_to_coven":
                            final_public = parsed_args.get("message")
                        elif tc.name == "vote":
                            final_public = f"Vote: {parsed_args['target']}"
                        else:
                            final_public = f"{tc.name}: {parsed_args.get('target', '')}"
                        break

                    # Tool failed — append assistant tool_call + tool_call_response for retry
                    convo.append(
                        {
                            "role": "assistant",
                            "content": response.content,
                            "tool_calls": [
                                {
                                    "id": tc.id,
                                    "type": "function",
                                    "function": {"name": tc.name, "arguments": tc.arguments_raw},
                                }
                            ],
                        }
                    )
                    error_feedback = (
                        json.dumps({"ok": False, "error": exec_result.error_message})
                        if not is_v2_plus
                        else json.dumps(
                            {
                                "ok": False,
                                "error_type": exec_result.error_type,
                                "error": exec_result.error_message,
                                "valid_living_players": [
                                    n for n in state.living_names() if n != player.name
                                ],
                                "hint": "Reply immediately with a corrected tool call. Keep thinking to 1 sentence.",
                            }
                        )
                    )
                    convo.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": tc.name,
                            "content": error_feedback,
                        }
                    )
                    continue

                # Case B: model replied in plain text without calling a tool
                if phase == Phase.DAY_DISCUSSION and state.profile == "v1" and response.content.strip():
                    # v1 regex fallback for THOUGHTS: / SAY: free text during discussion
                    parsed_thoughts, parsed_say = parse_thoughts_and_say(response.content)
                    if parsed_say:
                        synth_args = {
                            "public_message": parsed_say,
                            "private_reasoning": parsed_thoughts or "",
                        }
                        with tool_span(
                            agent=player.agent_name,
                            tool_name="speak",
                            description=TOOL_DESCRIPTIONS["speak"],
                            arguments=synth_args,
                        ) as t_span:
                            exec_result = self.executor.execute(
                                state=state,
                                actor_name=player.name,
                                phase=phase,
                                tool_name="speak",
                                raw_arguments=synth_args,
                            )
                            if exec_result.ok:
                                record_tool_result(t_span, exec_result.data)
                            else:
                                tool_errors += 1
                                record_tool_error(
                                    t_span,
                                    exec_result.error_type or "MalformedArguments",
                                    exec_result.error_message or "Failed to speak.",
                                )
                        last_tool_name = "speak"
                        last_result = exec_result
                        final_reasoning = parsed_thoughts or response.reasoning_content
                        final_public = parsed_say
                        break

                # Otherwise ask once more to use one of the offered tools
                convo.append({"role": "assistant", "content": response.content})
                convo.append(
                    {
                        "role": "user",
                        "content": (
                            "Keep thinking to 1 sentence and immediately call one of the provided tools."
                            if is_v2_plus
                            else "Please call one of the provided tools to submit your action."
                        ),
                    }
                )

            # Record summarized output on the parent invoke_agent span
            record_agent_output(
                a_span,
                public_text=final_public,
                private_reasoning=final_reasoning,
                input_tokens=total_in,
                output_tokens=total_out,
                total_tokens=total_tok,
            )

        if final_reasoning:
            player.private_notes.append(f"[Day {state.day} {phase_label}] {final_reasoning}")

        used_fallback = last_result is None or not last_result.ok
        return TurnOutcome(
            actor=player.name,
            tool_name=last_tool_name if not used_fallback else None,
            result=last_result if not used_fallback else None,
            public_text=final_public,
            private_reasoning=final_reasoning,
            used_fallback=used_fallback,
            input_tokens=total_in,
            output_tokens=total_out,
            total_tokens=total_tok,
            llm_calls=llm_calls,
            tool_errors=tool_errors,
        )

    def _log(self, record: dict[str, Any]) -> None:
        if self.game_log is not None:
            self.game_log.write(record)
