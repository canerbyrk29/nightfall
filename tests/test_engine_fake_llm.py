"""End-to-end game engine tests using a scripted FakeLLMClient (no LM Studio required)."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import sentry_sdk

from nightfall.config import load_config
from nightfall.game.engine import GameEngine
from nightfall.game.roles import Role
from nightfall.llm.client import LLMResponse, ToolCallResult


class ScriptedFakeLLM:
    """Deterministic fake LLM that plays Nightfall using offered tool schemas."""

    def __init__(
        self,
        *,
        mode: str = "village_win",
        inject_error_once: bool = False,
        target_vampires: list[str] | None = None,
        target_villagers: list[str] | None = None,
    ) -> None:
        self.mode = mode
        self.inject_error_once = inject_error_once
        self.error_injected = False
        self.target_vampires = target_vampires or []
        self.target_villagers = target_villagers or []
        self.calls = 0
        self.reasoning_efforts: list[tuple[tuple[str, ...], str | None]] = []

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
    ) -> LLMResponse:
        self.calls += 1
        tool_names = [t["function"]["name"] for t in (tools or [])]
        self.reasoning_efforts.append((tuple(tool_names), reasoning_effort))
        user_text = messages[-1]["content"] if messages else ""

        # Extract actor name from system prompt ("You are <Name>, ..." or "You are <Name> (...")
        sys_text = messages[0]["content"] if messages else ""
        if "You are " in sys_text:
            after = sys_text.split("You are ", 1)[1]
            actor = after.split(",", 1)[0].split(" (", 1)[0].strip()
        else:
            actor = "Mara"

        # Extract living players from the prompt status block (supports v1 and v2/v3 formats)
        living: list[str] = []
        for msg in messages:
            content = msg.get("content", "")
            if not isinstance(content, str):
                continue
            if "Living players:" in content:
                line = content.split("Living players:", 1)[1].splitlines()[0]
                living = [n.strip() for n in line.split(",") if n.strip()]
                break
            if "Alive (" in content and "):" in content:
                after = content.split("Alive (", 1)[1]
                line = after.split("):", 1)[1].splitlines()[0]
                living = [n.strip() for n in line.split(",") if n.strip()]
                break

        others = [n for n in living if n != actor]

        # Optionally inject one intentional SelfVote tool error to test retry & telemetry
        if self.inject_error_once and not self.error_injected and "vote" in tool_names:
            self.error_injected = True
            return self._make_tool_resp(
                model or "fake-llm",
                "vote",
                {"target": actor, "private_reasoning": "Accidental self-vote test."},
            )

        if "whisper_to_coven" in tool_names:
            return self._make_tool_resp(
                model or "fake-llm",
                "whisper_to_coven",
                {
                    "message": "Let us strike quietly tonight.",
                    "private_reasoning": "Coordinate with fellow vampire.",
                },
            )

        if "bite" in tool_names:
            non_vamps = [n for n in living if n not in self.target_vampires]
            target = non_vamps[0] if non_vamps else others[0]
            return self._make_tool_resp(
                model or "fake-llm",
                "bite",
                {"target": target, "private_reasoning": f"Bite {target}."},
            )

        if "inspect" in tool_names:
            target = others[0]
            return self._make_tool_resp(
                model or "fake-llm",
                "inspect",
                {"target": target, "private_reasoning": f"Inspect {target}."},
            )

        if "protect" in tool_names:
            # Avoid last protected if mentioned in prompt
            forbidden = None
            if "You protected " in user_text:
                forbidden = user_text.split("You protected ", 1)[1].split(" last night", 1)[0].strip()
            elif "cannot repeat " in user_text:
                forbidden = user_text.split("cannot repeat ", 1)[1].split(")", 1)[0].strip()
            if self.mode == "draw":
                # Always protect the exact villager vampires want if allowed, else first allowed
                non_vamps = [n for n in living if n not in self.target_vampires and n != forbidden]
                target = non_vamps[0] if non_vamps else next(n for n in living if n != forbidden)
            else:
                # Pick someone different from vampire's first target so nights resolve
                candidates = [n for n in living if n != forbidden]
                target = candidates[-1]
            return self._make_tool_resp(
                model or "fake-llm",
                "protect",
                {"target": target, "private_reasoning": f"Protect {target}."},
            )

        if "speak" in tool_names:
            return self._make_tool_resp(
                model or "fake-llm",
                "speak",
                {
                    "public_message": f"I am {actor}, and we must watch carefully.",
                    "private_reasoning": f"Stay composed as {actor}.",
                },
            )

        if "vote" in tool_names:
            if self.mode == "village_win":
                live_vamps = [n for n in self.target_vampires if n in living and n != actor]
                target = live_vamps[0] if live_vamps else "abstain"
            elif self.mode == "vampire_win":
                live_vills = [n for n in self.target_villagers if n in living and n != actor]
                target = live_vills[0] if live_vills else "abstain"
            else:
                target = "abstain"
            return self._make_tool_resp(
                model or "fake-llm",
                "vote",
                {"target": target, "private_reasoning": f"Vote for {target}."},
            )

        return LLMResponse(
            model=model or "fake-llm",
            response_id=f"fake-{self.calls}",
            content="No tool available.",
            input_tokens=50,
            output_tokens=10,
            total_tokens=60,
            latency_ms=1.0,
        )

    def _make_tool_resp(self, model: str, tool_name: str, args: dict[str, Any]) -> LLMResponse:
        return LLMResponse(
            model=model,
            response_id=f"fake-{self.calls}",
            content="",
            tool_calls=[
                ToolCallResult(
                    id=f"call_{self.calls}",
                    name=tool_name,
                    arguments_raw=json.dumps(args),
                )
            ],
            finish_reason="tool_calls",
            input_tokens=80 + self.calls * 5,
            output_tokens=25,
            total_tokens=105 + self.calls * 5,
            latency_ms=2.5,
        )


def _init_dummy_sentry() -> None:
    from sentry_sdk.integrations.openai import OpenAIIntegration

    sentry_sdk.init(
        dsn="",
        traces_sample_rate=0.0,
        disabled_integrations=[OpenAIIntegration],
    )


def _known_factions_for_seed(seed: int) -> tuple[list[str], list[str]]:
    cfg = load_config()
    from nightfall.game.state import create_initial_state

    st = create_initial_state(cfg, game_id="peek", seed=seed, rng=random.Random(seed))
    vamps = [p.name for p in st.players.values() if p.role == Role.VAMPIRE]
    vills = [p.name for p in st.players.values() if p.role != Role.VAMPIRE]
    return vamps, vills


def test_full_game_village_wins_and_writes_jsonl(tmp_path: Path) -> None:
    """Engine runs to a Village victory, retries a tool error, and writes valid JSONL."""
    _init_dummy_sentry()
    cfg = load_config()
    cfg.game.discussion_rounds = 1
    vamps, vills = _known_factions_for_seed(42)

    fake_llm = ScriptedFakeLLM(
        mode="village_win",
        inject_error_once=True,
        target_vampires=vamps,
        target_villagers=vills,
    )
    engine = GameEngine(cfg=cfg, llm=fake_llm, runs_dir=tmp_path)
    state, summary = engine.run_game(game_id="test_village", seed=42, model_id="fake-llm")

    assert summary.winner == "village"
    assert summary.total_tool_errors == 1
    assert summary.total_llm_calls > 0
    assert summary.total_tokens > 0
    assert all(not state.get_player(v).alive for v in vamps)

    log_file = tmp_path / "test_village" / "game.jsonl"
    assert log_file.exists()
    lines = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
    kinds = {row["kind"] for row in lines}
    assert {"game_start", "phase_change", "whisper", "bite", "inspect", "protect", "dawn_result", "speak", "vote", "elimination", "tool_error", "game_over"} <= kinds


def test_full_game_vampires_win(tmp_path: Path) -> None:
    """Engine runs to a Vampires victory when villagers are eliminated to parity."""
    _init_dummy_sentry()
    cfg = load_config()
    cfg.game.discussion_rounds = 1
    vamps, vills = _known_factions_for_seed(11)

    fake_llm = ScriptedFakeLLM(
        mode="vampire_win",
        target_vampires=vamps,
        target_villagers=vills,
    )
    engine = GameEngine(cfg=cfg, llm=fake_llm, runs_dir=tmp_path)
    _, summary = engine.run_game(game_id="test_vampires", seed=11, model_id="fake-llm")
    assert summary.winner == "vampires"
    assert summary.days_played <= 2


def test_full_game_draw_at_max_days_and_seed_reproducibility(tmp_path: Path) -> None:
    """Engine stops at max_days draw and produces identical roles for the same seed."""
    _init_dummy_sentry()
    cfg = load_config()
    cfg.game.discussion_rounds = 1
    cfg.game.max_days = 2
    vamps, vills = _known_factions_for_seed(99)

    fake_a = ScriptedFakeLLM(mode="draw", target_vampires=vamps, target_villagers=vills)
    fake_b = ScriptedFakeLLM(mode="draw", target_vampires=vamps, target_villagers=vills)

    _, sum_a = GameEngine(cfg=cfg, llm=fake_a, runs_dir=tmp_path).run_game(
        game_id="draw_a", seed=99, model_id="fake-llm"
    )
    _, sum_b = GameEngine(cfg=cfg, llm=fake_b, runs_dir=tmp_path).run_game(
        game_id="draw_b", seed=99, model_id="fake-llm"
    )

    assert sum_a.roles == sum_b.roles
    assert sum_a.winner == sum_b.winner
    assert sum_a.days_played == sum_b.days_played <= 2


def test_v3_adaptive_reasoning_effort_routing(tmp_path: Path) -> None:
    """v3 uses reasoning_effort='low' for social turns and 'none' for action/vote/retry turns."""
    _init_dummy_sentry()
    cfg = load_config()
    cfg.game.discussion_rounds = 1
    vamps, vills = _known_factions_for_seed(42)

    fake_llm = ScriptedFakeLLM(
        mode="village_win",
        inject_error_once=True,
        target_vampires=vamps,
        target_villagers=vills,
    )
    engine = GameEngine(cfg=cfg, llm=fake_llm, runs_dir=tmp_path)
    _, summary = engine.run_game(game_id="test_v3", seed=42, profile="v3", model_id="fake-llm")

    assert summary.winner == "village"
    assert summary.profile == "v3"
    assert len(fake_llm.reasoning_efforts) > 0
    for tool_tuple, effort in fake_llm.reasoning_efforts:
        if "whisper_to_coven" in tool_tuple or "speak" in tool_tuple:
            assert effort == "low"
        else:
            assert effort == "none"
