"""Role, team, and phase definitions for Nightfall."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """Secret player roles in Nightfall."""

    VAMPIRE = "vampire"
    SEER = "seer"
    DOCTOR = "doctor"
    VILLAGER = "villager"


class Team(StrEnum):
    """Winning factions in Nightfall."""

    VAMPIRES = "vampires"
    VILLAGE = "village"


class Phase(StrEnum):
    """Game loop phases."""

    NIGHT = "night"
    DAWN = "dawn"
    DAY_DISCUSSION = "day_discussion"
    DAY_VOTE = "day_vote"
    GAME_OVER = "game_over"


def role_team(role: Role) -> Team:
    """Return the faction team for a given role."""
    if role == Role.VAMPIRE:
        return Team.VAMPIRES
    return Team.VILLAGE


def agent_display_name(role: Role, player_name: str) -> str:
    """Return the low-cardinality Sentry `gen_ai.agent.name` (`{Role}:{Name}`)."""
    return f"{role.value.capitalize()}:{player_name}"
