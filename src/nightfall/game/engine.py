"""Main Nightfall game engine orchestrating Night, Dawn, Discussion, and Vote phases."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import sentry_sdk

from nightfall.agents.player import AgentPlayer, ChatLLMProtocol, TurnOutcome
from nightfall.config import NightfallConfig
from nightfall.game.events import Visibility
from nightfall.game.roles import Phase, Role, Team
from nightfall.game.rules import (
    check_win_condition,
    resolve_day_vote,
    resolve_night,
    resolve_vampire_bite,
)
from nightfall.game.state import GameState, create_initial_state
from nightfall.logging.game_log import GameLogWriter
from nightfall.telemetry.sentry_setup import set_conversation_id, set_game_tags
from nightfall.telemetry.spans import game_span, phase_span
from nightfall.tools.executor import ToolExecutor

EventCallback = Callable[[dict[str, Any]], None]


@dataclass(slots=True)
class GameSummary:
    """Aggregated summary returned after a Nightfall match finishes."""

    game_id: str
    seed: int
    profile: str
    model_id: str
    winner: str
    win_reason: str
    days_played: int
    total_llm_calls: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_tokens: int = 0
    total_tool_errors: int = 0
    fallbacks: int = 0
    duration_seconds: float = 0.0
    trace_id: str = ""
    log_path: str = ""
    roles: dict[str, str] = field(default_factory=dict)
    survivors: list[str] = field(default_factory=list)


class GameEngine:
    """Runs a complete Nightfall match sequentially with Sentry tracing and JSONL logging."""

    def __init__(
        self,
        *,
        cfg: NightfallConfig,
        llm: ChatLLMProtocol,
        runs_dir: Path | None = None,
        on_event: EventCallback | None = None,
    ) -> None:
        self.cfg = cfg
        self.llm = llm
        self.runs_dir = runs_dir or Path(cfg.logging.runs_dir)
        self.on_event = on_event
        self.executor = ToolExecutor()

    def run_game(
        self,
        *,
        game_id: str,
        seed: int | None = None,
        profile: str | None = None,
        model_id: str | None = None,
    ) -> tuple[GameState, GameSummary]:
        """Play one complete Nightfall game from Night 1 until a win condition or max_days draw.

        Args:
            game_id: Unique match identifier (used for folder name and Sentry conversation ID).
            seed: Optional RNG seed override (defaults to config `game.seed`).
            profile: Optional profile override ("v1" or "v2").
            model_id: Active model ID string.

        Returns:
            Tuple of `(final_GameState, GameSummary)`.
        """
        started = time.perf_counter()
        active_seed = self.cfg.game.seed if seed is None else seed
        active_profile = profile or self.cfg.agent.profile
        active_model = model_id or self.cfg.llm.model_id or "unknown-model"
        rng = random.Random(active_seed)

        state = create_initial_state(
            self.cfg,
            game_id=game_id,
            seed=active_seed,
            rng=rng,
            profile=active_profile,
            model_id=active_model,
        )

        log_path = self.runs_dir / game_id / "game.jsonl"
        game_log = GameLogWriter(log_path, org_url=self.cfg.telemetry.org_url)
        runner = AgentPlayer(
            cfg=self.cfg,
            llm=self.llm,
            executor=self.executor,
            game_log=game_log,
        )

        summary = GameSummary(
            game_id=game_id,
            seed=active_seed,
            profile=active_profile,
            model_id=active_model,
            winner="draw",
            win_reason="",
            days_played=0,
            log_path=str(log_path),
            roles={name: p.role.value for name, p in state.players.items()},
        )

        # Isolate each game in its own Sentry scope + fresh trace_id (fixes Finding 5
        # where sequential batch games previously shared one trace_id in SDK 3.x).
        with sentry_sdk.isolation_scope() as scope:
            scope.set_new_propagation_context()
            set_game_tags(
                game_id=game_id,
                seed=active_seed,
                profile=active_profile,
                model_id=active_model,
            )
            if self.cfg.telemetry.conversation_mode == "game":
                set_conversation_id(f"game_{game_id}")

            return self._run_game_in_scope(
                state=state,
                summary=summary,
                rng=rng,
                game_log=game_log,
                runner=runner,
                started=started,
                game_id=game_id,
                active_seed=active_seed,
                active_profile=active_profile,
                active_model=active_model,
            )

    def _run_game_in_scope(
        self,
        *,
        state: GameState,
        summary: GameSummary,
        rng: random.Random,
        game_log: GameLogWriter,
        runner: AgentPlayer,
        started: float,
        game_id: str,
        active_seed: int,
        active_profile: str,
        active_model: str,
    ) -> tuple[GameState, GameSummary]:
        """Execute the traced game loop inside an isolated Sentry scope."""
        with game_span(
            game_id,
            seed=active_seed,
            profile=active_profile,
            model_id=active_model,
        ) as g_span:
            trace_id = getattr(g_span, "trace_id", "") or ""
            state.trace_id = trace_id
            summary.trace_id = trace_id
            game_log.set_trace_id(trace_id)

            sentry_sdk.logger.info(
                "Nightfall game {game_id} started (seed={seed}, profile={profile}, model={model})",
                game_id=game_id,
                seed=active_seed,
                profile=active_profile,
                model=active_model,
            )

            self._record_and_emit(
                game_log,
                {
                    "kind": "game_start",
                    "day": 0,
                    "phase": "setup",
                    "game_id": game_id,
                    "seed": active_seed,
                    "profile": active_profile,
                    "model_id": active_model,
                    "sentry_org_url": self.cfg.telemetry.org_url,
                    "players": [
                        {
                            "name": p.name,
                            "role": p.role.value,
                            "occupation": p.persona.occupation,
                            "personality": p.persona.personality,
                        }
                        for p in state.players.values()
                    ],
                },
            )
            state.add_event(
                phase="setup",
                kind="game_start",
                visibility=Visibility.PUBLIC,
                public_text=(
                    f"Nightfall game {game_id} begins with {len(state.players)} players "
                    f"and {self.cfg.game.roles.vampire} hidden vampires."
                ),
            )

            while state.day < self.cfg.game.max_days:
                state.day += 1
                summary.days_played = state.day

                # 1. NIGHT PHASE
                victim = self._run_night_phase(
                    state=state,
                    runner=runner,
                    rng=rng,
                    game_log=game_log,
                    summary=summary,
                )

                # 2. DAWN PHASE
                self._run_dawn_phase(
                    state=state,
                    victim=victim,
                    game_log=game_log,
                )

                winner, reason = check_win_condition(
                    state, max_days=self.cfg.game.max_days, day_completed=False
                )
                if winner is not None:
                    state.winner = winner
                    state.win_reason = reason
                    break

                # 3. DAY DISCUSSION PHASE
                self._run_discussion_phase(
                    state=state,
                    runner=runner,
                    rng=rng,
                    game_log=game_log,
                    summary=summary,
                )

                # 4. DAY VOTE PHASE
                self._run_vote_phase(
                    state=state,
                    runner=runner,
                    rng=rng,
                    game_log=game_log,
                    summary=summary,
                )

                winner, reason = check_win_condition(
                    state, max_days=self.cfg.game.max_days, day_completed=True
                )
                if winner is not None:
                    state.winner = winner
                    state.win_reason = reason
                    break

            if state.winner is None:
                state.winner = "draw"
                state.win_reason = (
                    f"Reached maximum day limit ({self.cfg.game.max_days} days)."
                )

            state.phase = Phase.GAME_OVER
            summary.winner = (
                state.winner.value if isinstance(state.winner, Team) else str(state.winner)
            )
            summary.win_reason = state.win_reason
            summary.survivors = state.living_names()
            summary.duration_seconds = round(time.perf_counter() - started, 2)

            self._record_and_emit(
                game_log,
                {
                    "kind": "game_over",
                    "day": state.day,
                    "phase": "game_over",
                    "winner": summary.winner,
                    "win_reason": summary.win_reason,
                    "survivors": summary.survivors,
                    "roles": summary.roles,
                    "days_played": summary.days_played,
                    "total_llm_calls": summary.total_llm_calls,
                    "total_input_tokens": summary.total_input_tokens,
                    "total_output_tokens": summary.total_output_tokens,
                    "total_tokens": summary.total_tokens,
                    "total_tool_errors": summary.total_tool_errors,
                    "fallbacks": summary.fallbacks,
                    "duration_seconds": summary.duration_seconds,
                },
            )

            sentry_sdk.logger.info(
                "Nightfall game {game_id} finished: winner={winner}, days={days}, tokens={tokens}",
                game_id=game_id,
                winner=summary.winner,
                days=summary.days_played,
                tokens=summary.total_tokens,
            )

        return state, summary

    def _run_night_phase(
        self,
        *,
        state: GameState,
        runner: AgentPlayer,
        rng: random.Random,
        game_log: GameLogWriter,
        summary: GameSummary,
    ) -> str | None:
        """Execute Night phase: Vampire whispers -> Vampire bites -> Seer inspect -> Doctor protect."""
        state.phase = Phase.NIGHT
        phase_label = f"night_{state.day}"

        self._record_and_emit(
            game_log,
            {"kind": "phase_change", "day": state.day, "phase": phase_label},
        )

        bites: dict[str, str] = {}
        protected_target: str | None = None

        with phase_span(phase_label, day=state.day):
            vampires = state.living_by_role(Role.VAMPIRE)

            # Vampires whisper to coven (only meaningful if whisper_rounds > 0 and >=2 vampires,
            # though even 1 vampire may skip whispers)
            if len(vampires) >= 2:
                for _ in range(self.cfg.game.whisper_rounds):
                    for vamp in vampires:
                        self._maybe_set_player_conversation(state, vamp.name)
                        outcome = runner.take_turn(
                            state=state,
                            player=vamp,
                            phase=Phase.NIGHT,
                            phase_label=phase_label,
                            model_id=state.model_id,
                            night_step="whisper",
                        )
                        self._accumulate(summary, outcome)
                        if outcome.result and outcome.result.ok and outcome.result.parsed_args:
                            msg = outcome.result.parsed_args["message"]
                            state.add_event(
                                phase=phase_label,
                                kind="whisper",
                                visibility=Visibility.COVEN,
                                actor=vamp.name,
                                public_text=msg,
                                private_reasoning=outcome.private_reasoning,
                            )
                            self._record_and_emit(
                                game_log,
                                {
                                    "kind": "whisper",
                                    "day": state.day,
                                    "phase": phase_label,
                                    "visibility": "coven",
                                    "actor": vamp.name,
                                    "role": vamp.role.value,
                                    "public_text": msg,
                                    "private_reasoning": outcome.private_reasoning,
                                },
                            )

            # Vampires choose bite target
            for vamp in vampires:
                self._maybe_set_player_conversation(state, vamp.name)
                outcome = runner.take_turn(
                    state=state,
                    player=vamp,
                    phase=Phase.NIGHT,
                    phase_label=phase_label,
                    model_id=state.model_id,
                    night_step="bite",
                )
                self._accumulate(summary, outcome)
                if outcome.result and outcome.result.ok:
                    target = outcome.result.data["target"]
                    bites[vamp.name] = target
                    state.add_event(
                        phase=phase_label,
                        kind="bite",
                        visibility=Visibility.COVEN,
                        actor=vamp.name,
                        target=target,
                        private_reasoning=outcome.private_reasoning,
                    )
                    self._record_and_emit(
                        game_log,
                        {
                            "kind": "bite",
                            "day": state.day,
                            "phase": phase_label,
                            "visibility": "coven",
                            "actor": vamp.name,
                            "role": vamp.role.value,
                            "target": target,
                            "private_reasoning": outcome.private_reasoning,
                        },
                    )
                else:
                    # Safe fallback: seeded random non-vampire living player
                    candidates = [p.name for p in state.living_players() if p.role != Role.VAMPIRE]
                    if candidates:
                        fallback_target = rng.choice(candidates)
                        bites[vamp.name] = fallback_target
                        self._record_and_emit(
                            game_log,
                            {
                                "kind": "fallback",
                                "day": state.day,
                                "phase": phase_label,
                                "actor": vamp.name,
                                "role": vamp.role.value,
                                "action": "bite",
                                "target": fallback_target,
                            },
                        )

            # Seer inspects one living player
            for seer in state.living_by_role(Role.SEER):
                self._maybe_set_player_conversation(state, seer.name)
                outcome = runner.take_turn(
                    state=state,
                    player=seer,
                    phase=Phase.NIGHT,
                    phase_label=phase_label,
                    model_id=state.model_id,
                )
                self._accumulate(summary, outcome)
                if outcome.result and outcome.result.ok:
                    target = outcome.result.data["target"]
                    verdict = outcome.result.data["verdict"]
                    text = f"Your night {state.day} inspection revealed: {target} is {verdict}."
                    state.add_event(
                        phase=phase_label,
                        kind="inspect",
                        visibility=Visibility.PRIVATE,
                        actor=seer.name,
                        target=target,
                        recipient=seer.name,
                        public_text=text,
                        private_reasoning=outcome.private_reasoning,
                        metadata={"verdict": verdict},
                    )
                    self._record_and_emit(
                        game_log,
                        {
                            "kind": "inspect",
                            "day": state.day,
                            "phase": phase_label,
                            "visibility": "private",
                            "actor": seer.name,
                            "role": seer.role.value,
                            "target": target,
                            "verdict": verdict,
                            "private_reasoning": outcome.private_reasoning,
                        },
                    )

            # Doctor protects one living player
            for doctor in state.living_by_role(Role.DOCTOR):
                self._maybe_set_player_conversation(state, doctor.name)
                outcome = runner.take_turn(
                    state=state,
                    player=doctor,
                    phase=Phase.NIGHT,
                    phase_label=phase_label,
                    model_id=state.model_id,
                )
                self._accumulate(summary, outcome)
                if outcome.result and outcome.result.ok:
                    target = outcome.result.data["target"]
                    protected_target = target
                    doctor.last_protected_target = target
                    text = f"You protected {target} on night {state.day}."
                    state.add_event(
                        phase=phase_label,
                        kind="protect",
                        visibility=Visibility.PRIVATE,
                        actor=doctor.name,
                        target=target,
                        recipient=doctor.name,
                        public_text=text,
                        private_reasoning=outcome.private_reasoning,
                    )
                    self._record_and_emit(
                        game_log,
                        {
                            "kind": "protect",
                            "day": state.day,
                            "phase": phase_label,
                            "visibility": "private",
                            "actor": doctor.name,
                            "role": doctor.role.value,
                            "target": target,
                            "private_reasoning": outcome.private_reasoning,
                        },
                    )
                else:
                    doctor.last_protected_target = None

        chosen_bite = resolve_vampire_bite(bites, rng)
        return resolve_night(chosen_bite, protected_target)

    def _run_dawn_phase(
        self,
        *,
        state: GameState,
        victim: str | None,
        game_log: GameLogWriter,
    ) -> None:
        """Apply night death (if unprotected) and broadcast the public dawn announcement."""
        state.phase = Phase.DAWN
        phase_label = f"dawn_{state.day}"

        if victim is not None:
            victim_player = state.get_player(victim)
            victim_player.alive = False
            victim_player.role_revealed = True
            announcement = (
                f"Dawn of Day {state.day}: {victim_player.name} was found dead! "
                f"They were a {victim_player.role.value}."
            )
            state.add_event(
                phase=phase_label,
                kind="dawn_result",
                visibility=Visibility.PUBLIC,
                target=victim_player.name,
                public_text=announcement,
                metadata={"killed": victim_player.name, "revealed_role": victim_player.role.value},
            )
            self._record_and_emit(
                game_log,
                {
                    "kind": "dawn_result",
                    "day": state.day,
                    "phase": phase_label,
                    "killed": victim_player.name,
                    "revealed_role": victim_player.role.value,
                    "public_text": announcement,
                },
            )
        else:
            announcement = f"Dawn of Day {state.day}: Nobody died during the night."
            state.add_event(
                phase=phase_label,
                kind="dawn_result",
                visibility=Visibility.PUBLIC,
                public_text=announcement,
                metadata={"killed": None},
            )
            self._record_and_emit(
                game_log,
                {
                    "kind": "dawn_result",
                    "day": state.day,
                    "phase": phase_label,
                    "killed": None,
                    "public_text": announcement,
                },
            )

    def _run_discussion_phase(
        self,
        *,
        state: GameState,
        runner: AgentPlayer,
        rng: random.Random,
        game_log: GameLogWriter,
        summary: GameSummary,
    ) -> None:
        """Execute R rounds of day discussion in seeded random speaking order."""
        state.phase = Phase.DAY_DISCUSSION
        phase_label = f"day_{state.day}_discussion"

        self._record_and_emit(
            game_log,
            {"kind": "phase_change", "day": state.day, "phase": phase_label},
        )

        with phase_span(phase_label, day=state.day):
            for disc_round in range(1, self.cfg.game.discussion_rounds + 1):
                speakers = list(state.living_players())
                rng.shuffle(speakers)
                for speaker in speakers:
                    self._maybe_set_player_conversation(state, speaker.name)
                    outcome = runner.take_turn(
                        state=state,
                        player=speaker,
                        phase=Phase.DAY_DISCUSSION,
                        phase_label=phase_label,
                        model_id=state.model_id,
                        discussion_round=disc_round,
                    )
                    self._accumulate(summary, outcome)
                    if outcome.result and outcome.result.ok and outcome.result.parsed_args:
                        if outcome.tool_name == "accuse":
                            target = outcome.result.parsed_args["target"]
                            reason = outcome.result.parsed_args["reason"]
                            state.add_event(
                                phase=phase_label,
                                kind="accuse",
                                visibility=Visibility.PUBLIC,
                                actor=speaker.name,
                                target=target,
                                public_text=reason,
                                private_reasoning=outcome.private_reasoning,
                                metadata={"round": disc_round},
                            )
                            self._record_and_emit(
                                game_log,
                                {
                                    "kind": "accuse",
                                    "day": state.day,
                                    "phase": phase_label,
                                    "round": disc_round,
                                    "actor": speaker.name,
                                    "role": speaker.role.value,
                                    "target": target,
                                    "public_text": reason,
                                    "private_reasoning": outcome.private_reasoning,
                                },
                            )
                        else:
                            speech = outcome.result.parsed_args["public_message"]
                            state.add_event(
                                phase=phase_label,
                                kind="speak",
                                visibility=Visibility.PUBLIC,
                                actor=speaker.name,
                                public_text=speech,
                                private_reasoning=outcome.private_reasoning,
                                metadata={"round": disc_round},
                            )
                            self._record_and_emit(
                                game_log,
                                {
                                    "kind": "speak",
                                    "day": state.day,
                                    "phase": phase_label,
                                    "round": disc_round,
                                    "actor": speaker.name,
                                    "role": speaker.role.value,
                                    "public_text": speech,
                                    "private_reasoning": outcome.private_reasoning,
                                },
                            )
                    else:
                        fallback_msg = "..."
                        state.add_event(
                            phase=phase_label,
                            kind="speak",
                            visibility=Visibility.PUBLIC,
                            actor=speaker.name,
                            public_text=fallback_msg,
                            metadata={"round": disc_round, "fallback": True},
                        )
                        self._record_and_emit(
                            game_log,
                            {
                                "kind": "fallback",
                                "day": state.day,
                                "phase": phase_label,
                                "round": disc_round,
                                "actor": speaker.name,
                                "role": speaker.role.value,
                                "action": "speak",
                                "public_text": fallback_msg,
                            },
                        )

    def _run_vote_phase(
        self,
        *,
        state: GameState,
        runner: AgentPlayer,
        rng: random.Random,
        game_log: GameLogWriter,
        summary: GameSummary,
    ) -> None:
        """Execute day vote; eliminate strict plurality target and reveal their role."""
        state.phase = Phase.DAY_VOTE
        phase_label = f"day_{state.day}_vote"

        self._record_and_emit(
            game_log,
            {"kind": "phase_change", "day": state.day, "phase": phase_label},
        )

        votes: dict[str, str] = {}
        with phase_span(phase_label, day=state.day):
            voters = list(state.living_players())
            rng.shuffle(voters)
            for voter in voters:
                self._maybe_set_player_conversation(state, voter.name)
                outcome = runner.take_turn(
                    state=state,
                    player=voter,
                    phase=Phase.DAY_VOTE,
                    phase_label=phase_label,
                    model_id=state.model_id,
                )
                self._accumulate(summary, outcome)
                if outcome.result and outcome.result.ok:
                    target = outcome.result.data["target"]
                else:
                    target = "abstain"
                    self._record_and_emit(
                        game_log,
                        {
                            "kind": "fallback",
                            "day": state.day,
                            "phase": phase_label,
                            "actor": voter.name,
                            "role": voter.role.value,
                            "action": "vote",
                            "target": "abstain",
                        },
                    )
                votes[voter.name] = target
                state.add_event(
                    phase=phase_label,
                    kind="vote",
                    visibility=Visibility.PUBLIC,
                    actor=voter.name,
                    target=target,
                    private_reasoning=outcome.private_reasoning,
                )
                self._record_and_emit(
                    game_log,
                    {
                        "kind": "vote",
                        "day": state.day,
                        "phase": phase_label,
                        "actor": voter.name,
                        "role": voter.role.value,
                        "target": target,
                        "private_reasoning": outcome.private_reasoning,
                    },
                )

        eliminated, tally = resolve_day_vote(votes)
        if eliminated is not None:
            elim_player = state.get_player(eliminated)
            elim_player.alive = False
            elim_player.role_revealed = True
            text = (
                f"The village voted to eliminate {elim_player.name} "
                f"(tally: {tally}). Their role was: {elim_player.role.value}."
            )
            state.add_event(
                phase=phase_label,
                kind="elimination",
                visibility=Visibility.PUBLIC,
                target=elim_player.name,
                public_text=text,
                metadata={"tally": tally, "revealed_role": elim_player.role.value},
            )
            self._record_and_emit(
                game_log,
                {
                    "kind": "elimination",
                    "day": state.day,
                    "phase": phase_label,
                    "target": elim_player.name,
                    "revealed_role": elim_player.role.value,
                    "tally": tally,
                    "public_text": text,
                },
            )
        else:
            text = f"The vote ended with no elimination (tally: {tally or 'all abstained'})."
            state.add_event(
                phase=phase_label,
                kind="elimination",
                visibility=Visibility.PUBLIC,
                public_text=text,
                metadata={"tally": tally, "revealed_role": None},
            )
            self._record_and_emit(
                game_log,
                {
                    "kind": "elimination",
                    "day": state.day,
                    "phase": phase_label,
                    "target": None,
                    "revealed_role": None,
                    "tally": tally,
                    "public_text": text,
                },
            )

    def _maybe_set_player_conversation(self, state: GameState, player_name: str) -> None:
        if self.cfg.telemetry.conversation_mode == "player":
            set_conversation_id(f"game_{state.game_id}_{player_name.lower()}")

    @staticmethod
    def _accumulate(summary: GameSummary, outcome: TurnOutcome) -> None:
        summary.total_llm_calls += outcome.llm_calls
        summary.total_input_tokens += outcome.input_tokens
        summary.total_output_tokens += outcome.output_tokens
        summary.total_tokens += outcome.total_tokens
        summary.total_tool_errors += outcome.tool_errors
        if outcome.used_fallback:
            summary.fallbacks += 1

    def _record_and_emit(self, game_log: GameLogWriter, record: dict[str, Any]) -> None:
        game_log.write(record)
        if self.on_event is not None:
            self.on_event(record)
