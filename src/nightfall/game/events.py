"""Public and private event model with strict per-agent information isolation."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from nightfall.game.roles import Role

if TYPE_CHECKING:
    from nightfall.game.state import GameState


class Visibility(StrEnum):
    """Controls which players are allowed to observe a game event."""

    PUBLIC = "public"
    COVEN = "coven"  # Visible to Vampires only (shared whispers & coven actions)
    PRIVATE = "private"  # Visible to `recipient` only (e.g. Seer inspect, Doctor protect, own notes)


@dataclass(slots=True)
class GameEvent:
    """Immutable record of something that happened during a Nightfall game."""

    event_id: int
    day: int
    phase: str
    kind: str
    visibility: Visibility
    actor: str | None = None
    target: str | None = None
    public_text: str | None = None
    private_reasoning: str | None = None
    recipient: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_agent_record(self, viewer_name: str) -> dict[str, Any]:
        """Serialize this event safely for a specific viewer.

        Guarantees that another player's `private_reasoning` is NEVER included.
        """
        record: dict[str, Any] = {
            "event_id": self.event_id,
            "day": self.day,
            "phase": self.phase,
            "kind": self.kind,
            "visibility": self.visibility.value,
        }
        if self.actor is not None:
            record["actor"] = self.actor
        if self.target is not None:
            record["target"] = self.target
        if self.public_text is not None:
            record["text"] = self.public_text

        # Only include private_reasoning if the viewer IS the actor themselves.
        if self.private_reasoning and self.actor == viewer_name:
            record["own_private_reasoning"] = self.private_reasoning

        # Only expose safe public metadata fields (never hidden roles of living players)
        safe_meta = {
            k: v
            for k, v in self.metadata.items()
            if k not in ("actor_role", "hidden_roles", "private_reasoning")
        }
        if safe_meta:
            record["details"] = safe_meta
        return record


def is_event_visible_to(event: GameEvent, viewer_name: str, viewer_role: Role) -> bool:
    """Return True if `viewer_name` with `viewer_role` is allowed to see `event`."""
    if event.visibility == Visibility.PUBLIC:
        return True
    if event.visibility == Visibility.COVEN:
        return viewer_role == Role.VAMPIRE
    if event.visibility == Visibility.PRIVATE:
        return event.recipient == viewer_name
    return False


def build_agent_view(state: GameState, player_name: str) -> dict[str, Any]:
    """Construct the strictly isolated game state view for one player.

    Enforces Section 3.3 information rules in code:
    - Living players' roles are NEVER revealed, except:
      - The player's own role
      - Fellow vampires (for vampires only)
      - Dead players whose roles were revealed upon elimination
    - Other players' private reasoning is NEVER included.
    - Coven whispers are ONLY included for vampires.
    - Seer inspection results and Doctor protection logs are ONLY included for that player.

    Args:
        state: Current authoritative GameState.
        player_name: Name of the player requesting their view.

    Returns:
        Dictionary safe to feed into prompts / memory builders for `player_name`.
    """
    viewer = state.get_player(player_name)

    visible_events = [
        ev.to_agent_record(viewer.name)
        for ev in state.events
        if is_event_visible_to(ev, viewer.name, viewer.role)
    ]

    fellow_vampires: list[str] = []
    if viewer.role == Role.VAMPIRE:
        fellow_vampires = [
            p.name
            for p in state.players.values()
            if p.role == Role.VAMPIRE and p.name != viewer.name
        ]

    players_summary: list[dict[str, Any]] = []
    for name in state.player_order:
        p = state.players[name]
        entry: dict[str, Any] = {
            "name": p.name,
            "occupation": p.persona.occupation,
            "alive": p.alive,
        }
        if p.name == viewer.name:
            entry["role"] = p.role.value
        elif viewer.role == Role.VAMPIRE and p.role == Role.VAMPIRE:
            entry["role"] = p.role.value
        elif not p.alive and p.role_revealed:
            entry["role"] = p.role.value
        players_summary.append(entry)

    view: dict[str, Any] = {
        "game_id": state.game_id,
        "day": state.day,
        "phase": state.phase.value,
        "self": {
            "name": viewer.name,
            "role": viewer.role.value,
            "occupation": viewer.persona.occupation,
            "personality": viewer.persona.personality,
            "speaking_style": viewer.persona.speaking_style,
            "alive": viewer.alive,
        },
        "living_players": state.living_names(),
        "dead_players": [p.name for p in state.players.values() if not p.alive],
        "players": players_summary,
        "events": visible_events,
        "private_notes": list(viewer.private_notes),
    }
    if viewer.role == Role.VAMPIRE:
        view["fellow_vampires"] = fellow_vampires
    if viewer.role == Role.DOCTOR and viewer.last_protected_target:
        view["last_protected_target"] = viewer.last_protected_target
    return view
