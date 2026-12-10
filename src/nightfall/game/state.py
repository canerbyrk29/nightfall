"""Authoritative game state and seeded role assignment for Nightfall."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Literal

from nightfall.config import NightfallConfig, PersonaConfig
from nightfall.game.events import GameEvent, Visibility
from nightfall.game.roles import Phase, Role, Team, agent_display_name


@dataclass(slots=True)
class PlayerState:
    """Authoritative state for a single AI player."""

    name: str
    role: Role
    persona: PersonaConfig
    alive: bool = True
    role_revealed: bool = False
    last_protected_target: str | None = None
    private_notes: list[str] = field(default_factory=list)

    @property
    def agent_name(self) -> str:
        """Return low-cardinality Sentry agent identifier (`{Role}:{Name}`)."""
        return agent_display_name(self.role, self.name)


@dataclass(slots=True)
class GameState:
    """Complete authoritative state of a single Nightfall match."""

    game_id: str
    seed: int
    profile: str
    model_id: str
    players: dict[str, PlayerState]
    player_order: list[str]
    day: int = 0
    phase: Phase = Phase.NIGHT
    events: list[GameEvent] = field(default_factory=list)
    winner: Team | Literal["draw"] | None = None
    win_reason: str = ""
    trace_id: str = ""
    _next_event_id: int = 1

    def get_player(self, name: str) -> PlayerState:
        """Fetch a player by exact name (case-sensitive)."""
        if name not in self.players:
            raise KeyError(f"Unknown player: {name}")
        return self.players[name]

    def find_player_name(self, candidate: str) -> str | None:
        """Resolve a player name (exact or case-insensitive strip match)."""
        cleaned = candidate.strip()
        if cleaned in self.players:
            return cleaned
        lowered = cleaned.lower()
        for name in self.player_order:
            if name.lower() == lowered:
                return name
        return None

    def living_players(self) -> list[PlayerState]:
        """Return all living PlayerState objects in canonical player_order."""
        return [self.players[n] for n in self.player_order if self.players[n].alive]

    def living_names(self) -> list[str]:
        """Return names of all currently living players."""
        return [n for n in self.player_order if self.players[n].alive]

    def living_by_role(self, role: Role) -> list[PlayerState]:
        """Return all living players with the specified role."""
        return [p for p in self.living_players() if p.role == role]

    def add_event(
        self,
        *,
        phase: str,
        kind: str,
        visibility: Visibility,
        actor: str | None = None,
        target: str | None = None,
        public_text: str | None = None,
        private_reasoning: str | None = None,
        recipient: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> GameEvent:
        """Append a new GameEvent with a monotonic event_id."""
        event = GameEvent(
            event_id=self._next_event_id,
            day=self.day,
            phase=phase,
            kind=kind,
            visibility=visibility,
            actor=actor,
            target=target,
            public_text=public_text,
            private_reasoning=private_reasoning,
            recipient=recipient,
            metadata=dict(metadata or {}),
        )
        self._next_event_id += 1
        self.events.append(event)
        return event


def create_initial_state(
    cfg: NightfallConfig,
    *,
    game_id: str,
    seed: int,
    rng: random.Random,
    profile: str | None = None,
    model_id: str | None = None,
) -> GameState:
    """Create a fresh GameState with roles assigned deterministically via `rng`.

    Args:
        cfg: Validated NightfallConfig.
        game_id: Unique match identifier (e.g. "0001").
        seed: Seed integer recorded for reproducibility.
        rng: Seeded random.Random instance.
        profile: Optional override for agent profile ("v1" or "v2").
        model_id: Optional active model ID string.

    Returns:
        Initialized GameState ready for Night 1.
    """
    selected_personas = list(cfg.personas[: cfg.game.players])
    role_pool: list[Role] = (
        [Role.VAMPIRE] * cfg.game.roles.vampire
        + [Role.SEER] * cfg.game.roles.seer
        + [Role.DOCTOR] * cfg.game.roles.doctor
        + [Role.VILLAGER] * cfg.game.roles.villager
    )
    rng.shuffle(role_pool)

    players: dict[str, PlayerState] = {}
    player_order: list[str] = []
    for persona, role in zip(selected_personas, role_pool, strict=True):
        players[persona.name] = PlayerState(
            name=persona.name,
            role=role,
            persona=persona,
        )
        player_order.append(persona.name)

    return GameState(
        game_id=game_id,
        seed=seed,
        profile=profile or cfg.agent.profile,
        model_id=model_id or cfg.llm.model_id,
        players=players,
        player_order=player_order,
        day=0,
        phase=Phase.NIGHT,
    )
