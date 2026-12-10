"""Unit tests for deterministic Nightfall game rules and win conditions."""

from __future__ import annotations

import random

from nightfall.config import load_config
from nightfall.game.roles import Role, Team
from nightfall.game.rules import (
    check_win_condition,
    resolve_day_vote,
    resolve_night,
    resolve_vampire_bite,
)
from nightfall.game.state import create_initial_state


def test_resolve_vampire_bite_majority_and_seeded_tie() -> None:
    """Bite resolution picks majority or breaks ties deterministically with RNG."""
    assert resolve_vampire_bite({}, random.Random(1)) is None
    assert resolve_vampire_bite({"Mara": "Viktor", "Elias": "Viktor"}, random.Random(1)) == "Viktor"

    tie_pick_1 = resolve_vampire_bite({"Mara": "Viktor", "Elias": "Tomas"}, random.Random(99))
    tie_pick_2 = resolve_vampire_bite({"Mara": "Viktor", "Elias": "Tomas"}, random.Random(99))
    assert tie_pick_1 in ("Viktor", "Tomas")
    assert tie_pick_1 == tie_pick_2


def test_resolve_night_with_and_without_doctor_protection() -> None:
    """Doctor protection saves the bitten target; otherwise the bitten target dies."""
    assert resolve_night(None, "Viktor") is None
    assert resolve_night("Viktor", None) == "Viktor"
    assert resolve_night("Viktor", "Tomas") == "Viktor"
    assert resolve_night("Viktor", "Viktor") is None


def test_resolve_day_vote_plurality_tie_and_abstain() -> None:
    """Strict plurality eliminates; ties and all-abstain eliminate nobody."""
    elim, tally = resolve_day_vote(
        {"Mara": "Viktor", "Elias": "Viktor", "Ines": "Tomas", "Tomas": "abstain"}
    )
    assert elim == "Viktor"
    assert tally == {"Viktor": 2, "Tomas": 1}

    # Exact tie -> no elimination
    elim_tie, tally_tie = resolve_day_vote(
        {"Mara": "Viktor", "Elias": "Tomas", "Ines": "abstain"}
    )
    assert elim_tie is None
    assert tally_tie == {"Viktor": 1, "Tomas": 1}

    # All abstain -> no elimination
    elim_abs, tally_abs = resolve_day_vote({"Mara": "abstain", "Elias": "abstain"})
    assert elim_abs is None
    assert tally_abs == {}


def test_win_conditions_village_vampire_and_draw() -> None:
    """Win check detects village victory, vampire parity victory, and max_days draw."""
    cfg = load_config()

    # Village wins when all vampires are dead
    state_v = create_initial_state(cfg, game_id="r1", seed=42, rng=random.Random(42))
    for p in state_v.players.values():
        if p.role == Role.VAMPIRE:
            p.alive = False
    winner, _ = check_win_condition(state_v, max_days=6, day_completed=True)
    assert winner == Team.VILLAGE

    # Vampires win when living vampires >= living villagers (2 vs 2)
    state_w = create_initial_state(cfg, game_id="r2", seed=42, rng=random.Random(42))
    non_vamps = [p for p in state_w.players.values() if p.role != Role.VAMPIRE]
    non_vamps[0].alive = False
    non_vamps[1].alive = False
    winner, _ = check_win_condition(state_w, max_days=6, day_completed=False)
    assert winner == Team.VAMPIRES

    # Draw on max_days reached
    state_d = create_initial_state(cfg, game_id="r3", seed=42, rng=random.Random(42))
    state_d.day = 6
    winner_mid, _ = check_win_condition(state_d, max_days=6, day_completed=False)
    assert winner_mid is None
    winner_end, _ = check_win_condition(state_d, max_days=6, day_completed=True)
    assert winner_end == "draw"
