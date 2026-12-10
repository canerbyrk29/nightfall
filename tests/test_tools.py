"""Unit tests for tool validation, domain rules, and low-cardinality Sentry error codes."""

from __future__ import annotations

import random

from nightfall.config import load_config
from nightfall.game.roles import Phase, Role
from nightfall.game.state import create_initial_state
from nightfall.tools.executor import ToolExecutor


def _make_state():
    cfg = load_config()
    return create_initial_state(cfg, game_id="t1", seed=7, rng=random.Random(7))


def test_unknown_tool_and_wrong_phase() -> None:
    """Unknown tool names and disallowed role/phase tools emit structured error codes."""
    state = _make_state()
    executor = ToolExecutor()
    villager = state.living_by_role(Role.VILLAGER)[0]

    res_unknown = executor.execute(
        state=state,
        actor_name=villager.name,
        phase=Phase.DAY_DISCUSSION,
        tool_name="teleport",
        raw_arguments="{}",
    )
    assert not res_unknown.ok
    assert res_unknown.error_type == "UnknownTool"

    res_wrong = executor.execute(
        state=state,
        actor_name=villager.name,
        phase=Phase.DAY_DISCUSSION,
        tool_name="bite",
        raw_arguments='{"target": "Mara", "private_reasoning": "Try biting."}',
    )
    assert not res_wrong.ok
    assert res_wrong.error_type == "WrongPhase"


def test_malformed_json_and_schema_errors() -> None:
    """Invalid JSON or missing required fields produce MalformedArguments."""
    state = _make_state()
    executor = ToolExecutor()
    actor = state.living_players()[0]

    bad_json = executor.execute(
        state=state,
        actor_name=actor.name,
        phase=Phase.DAY_DISCUSSION,
        tool_name="speak",
        raw_arguments="{not valid json",
    )
    assert not bad_json.ok
    assert bad_json.error_type == "MalformedArguments"

    missing_field = executor.execute(
        state=state,
        actor_name=actor.name,
        phase=Phase.DAY_DISCUSSION,
        tool_name="speak",
        raw_arguments='{"private_reasoning": "Forgot public_message"}',
    )
    assert not missing_field.ok
    assert missing_field.error_type == "MalformedArguments"


def test_dead_target_invalid_target_and_self_vote() -> None:
    """Targeting dead, unknown, or self produces DeadTarget / InvalidTarget / SelfVote."""
    state = _make_state()
    executor = ToolExecutor()
    actor, victim = state.living_players()[0], state.living_players()[1]
    victim.alive = False

    res_dead = executor.execute(
        state=state,
        actor_name=actor.name,
        phase=Phase.DAY_VOTE,
        tool_name="vote",
        raw_arguments={"target": victim.name, "private_reasoning": "Vote dead."},
    )
    assert not res_dead.ok
    assert res_dead.error_type == "DeadTarget"

    res_unknown = executor.execute(
        state=state,
        actor_name=actor.name,
        phase=Phase.DAY_VOTE,
        tool_name="vote",
        raw_arguments={"target": "Dracula", "private_reasoning": "Unknown player."},
    )
    assert not res_unknown.ok
    assert res_unknown.error_type == "InvalidTarget"

    res_self = executor.execute(
        state=state,
        actor_name=actor.name,
        phase=Phase.DAY_VOTE,
        tool_name="vote",
        raw_arguments={"target": actor.name, "private_reasoning": "Vote myself."},
    )
    assert not res_self.ok
    assert res_self.error_type == "SelfVote"

    res_abstain = executor.execute(
        state=state,
        actor_name=actor.name,
        phase=Phase.DAY_VOTE,
        tool_name="vote",
        raw_arguments={"target": "abstain", "private_reasoning": "Unsure."},
    )
    assert res_abstain.ok
    assert res_abstain.data["target"] == "abstain"


def test_role_specific_night_validations() -> None:
    """Vampires cannot bite allies, Seer gets exact verdict, Doctor cannot repeat protection."""
    state = _make_state()
    executor = ToolExecutor()
    vamp1, vamp2 = state.living_by_role(Role.VAMPIRE)
    seer = state.living_by_role(Role.SEER)[0]
    doctor = state.living_by_role(Role.DOCTOR)[0]
    villager = state.living_by_role(Role.VILLAGER)[0]

    # Vampire biting fellow vampire -> InvalidTarget
    bite_ally = executor.execute(
        state=state,
        actor_name=vamp1.name,
        phase=Phase.NIGHT,
        night_step="bite",
        tool_name="bite",
        raw_arguments={"target": vamp2.name, "private_reasoning": "Test ally bite."},
    )
    assert not bite_ally.ok
    assert bite_ally.error_type == "InvalidTarget"

    # Seer inspecting vampire vs villager
    inspect_vamp = executor.execute(
        state=state,
        actor_name=seer.name,
        phase=Phase.NIGHT,
        tool_name="inspect",
        raw_arguments={"target": vamp1.name, "private_reasoning": "Check suspect."},
    )
    assert inspect_vamp.ok
    assert inspect_vamp.data["verdict"] == "vampire"

    inspect_vill = executor.execute(
        state=state,
        actor_name=seer.name,
        phase=Phase.NIGHT,
        tool_name="inspect",
        raw_arguments={"target": villager.name, "private_reasoning": "Check villager."},
    )
    assert inspect_vill.ok
    assert inspect_vill.data["verdict"] == "not vampire"

    # Doctor cannot protect same target two nights in a row
    doctor.last_protected_target = villager.name
    repeat_protect = executor.execute(
        state=state,
        actor_name=doctor.name,
        phase=Phase.NIGHT,
        tool_name="protect",
        raw_arguments={"target": villager.name, "private_reasoning": "Protect again."},
    )
    assert not repeat_protect.ok
    assert repeat_protect.error_type == "InvalidTarget"

    valid_protect = executor.execute(
        state=state,
        actor_name=doctor.name,
        phase=Phase.NIGHT,
        tool_name="protect",
        raw_arguments={"target": seer.name, "private_reasoning": "Switch target."},
    )
    assert valid_protect.ok
    assert valid_protect.data["target"] == seer.name
