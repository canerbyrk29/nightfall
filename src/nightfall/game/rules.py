"""Pure deterministic game resolution and win-condition rules for Nightfall."""

from __future__ import annotations

import random
from collections import Counter
from typing import Literal

from nightfall.game.roles import Role, Team
from nightfall.game.state import GameState


def resolve_vampire_bite(bites: dict[str, str], rng: random.Random) -> str | None:
    """Resolve the vampires' collective bite target.

    Uses majority target; if tied among top targets, breaks the tie deterministically
    using the seeded `rng`.

    Args:
        bites: Mapping of vampire player name -> target player name.
        rng: Seeded random.Random instance.

    Returns:
        Chosen target player name, or None if no valid bites were submitted.
    """
    if not bites:
        return None
    counts = Counter(bites.values())
    max_votes = max(counts.values())
    top_targets = sorted(target for target, count in counts.items() if count == max_votes)
    if len(top_targets) == 1:
        return top_targets[0]
    return rng.choice(top_targets)


def resolve_night(bite_target: str | None, protected_target: str | None) -> str | None:
    """Resolve night deaths given the vampire bite target and doctor protection.

    Args:
        bite_target: Target chosen by the vampires, or None.
        protected_target: Target protected by the doctor, or None.

    Returns:
        Name of the player who died at dawn, or None if nobody died.
    """
    if bite_target is None:
        return None
    if protected_target is not None and bite_target == protected_target:
        return None
    return bite_target


def resolve_day_vote(votes: dict[str, str]) -> tuple[str | None, dict[str, int]]:
    """Resolve the village's daytime elimination vote.

    Strict plurality eliminates the target; any tie (or all abstentions) results in
    no elimination.

    Args:
        votes: Mapping of voter player name -> target player name or `"abstain"`.

    Returns:
        Tuple of `(eliminated_player_or_None, vote_tally_dict)`.
    """
    tally: Counter[str] = Counter()
    for target in votes.values():
        if target and target.lower() != "abstain":
            tally[target] += 1

    if not tally:
        return None, {}

    max_votes = max(tally.values())
    leaders = [name for name, count in tally.items() if count == max_votes]
    if len(leaders) != 1:
        return None, dict(tally)
    return leaders[0], dict(tally)


def check_win_condition(
    state: GameState,
    *,
    max_days: int,
    day_completed: bool = False,
) -> tuple[Team | Literal["draw"] | None, str]:
    """Evaluate whether a faction has won or the match reached a day-cap draw.

    Rules (Section 3.2):
    - Village wins when all vampires are dead.
    - Vampires win when living vampires >= living villagers (all non-vampires).
    - Draw when `day_completed` is True and `state.day >= max_days`.

    Args:
        state: Current GameState.
        max_days: Maximum days before declaring a draw.
        day_completed: True when checked at the end of a full day (after day vote).

    Returns:
        Tuple of `(winner_or_None, human_readable_reason)`.
    """
    living = state.living_players()
    living_vampires = sum(1 for p in living if p.role == Role.VAMPIRE)
    living_villagers = len(living) - living_vampires

    if living_vampires == 0:
        return Team.VILLAGE, "All vampires have been eliminated. The village survives!"

    if living_vampires >= living_villagers:
        return (
            Team.VAMPIRES,
            f"Vampires ({living_vampires}) now equal or outnumber the village ({living_villagers}). "
            "Nightfall claims the village!",
        )

    if day_completed and state.day >= max_days:
        return (
            "draw",
            f"Reached maximum day limit ({max_days} days) with both sides still standing.",
        )

    return None, ""
