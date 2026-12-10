"""Information-isolation tests proving roles and private reasoning never leak across agents."""

from __future__ import annotations

import json
import random

from nightfall.agents.memory_v1 import build_messages_v1
from nightfall.agents.memory_v2 import build_messages_v2
from nightfall.agents.prompts import build_system_prompt_v1, build_system_prompt_v2
from nightfall.config import load_config
from nightfall.game.events import Visibility, build_agent_view
from nightfall.game.roles import Phase, Role
from nightfall.game.state import create_initial_state
from nightfall.llm.tokens import estimate_messages_tokens


def test_no_role_or_private_reasoning_leaks() -> None:
    """Verify strict per-agent view and prompt isolation across all roles."""
    cfg = load_config()
    state = create_initial_state(cfg, game_id="iso_1", seed=12, rng=random.Random(12))
    state.day = 1

    vamp1, vamp2 = state.living_by_role(Role.VAMPIRE)
    seer = state.living_by_role(Role.SEER)[0]
    doctor = state.living_by_role(Role.DOCTOR)[0]
    villager = state.living_by_role(Role.VILLAGER)[0]

    # Populate sensitive events with canary secrets
    vamp_whisper_secret = "COVEN_SECRET_BITE_PLAN_991"
    vamp1_thought_secret = "VAMP1_PRIVATE_THOUGHT_772"
    seer_verdict_secret = f"SEER_SECRET_VERDICT_{vamp1.name}_IS_VAMPIRE_883"
    seer_thought_secret = "SEER_PRIVATE_THOUGHT_664"
    doctor_protect_secret = f"DOCTOR_SECRET_PROTECTED_{seer.name}_555"
    villager_thought_secret = "VILLAGER_PRIVATE_THOUGHT_446"

    state.add_event(
        phase="night_1",
        kind="whisper",
        visibility=Visibility.COVEN,
        actor=vamp1.name,
        public_text=vamp_whisper_secret,
        private_reasoning=vamp1_thought_secret,
    )
    state.add_event(
        phase="night_1",
        kind="inspect",
        visibility=Visibility.PRIVATE,
        actor=seer.name,
        target=vamp1.name,
        recipient=seer.name,
        public_text=seer_verdict_secret,
        private_reasoning=seer_thought_secret,
    )
    state.add_event(
        phase="night_1",
        kind="protect",
        visibility=Visibility.PRIVATE,
        actor=doctor.name,
        target=seer.name,
        recipient=doctor.name,
        public_text=doctor_protect_secret,
        private_reasoning="DOCTOR_PRIVATE_THOUGHT_337",
    )
    state.add_event(
        phase="day_1_discussion",
        kind="speak",
        visibility=Visibility.PUBLIC,
        actor=villager.name,
        public_text="Good morning village, stay alert.",
        private_reasoning=villager_thought_secret,
    )

    # 1. Check Villager's view, system prompt, and messages
    vill_view = build_agent_view(state, villager.name)
    vill_blob = json.dumps(vill_view) + build_system_prompt_v1(vill_view) + json.dumps(
        build_messages_v1(vill_view, phase=Phase.DAY_DISCUSSION)
    )
    assert vamp_whisper_secret not in vill_blob
    assert vamp1_thought_secret not in vill_blob
    assert seer_verdict_secret not in vill_blob
    assert seer_thought_secret not in vill_blob
    assert doctor_protect_secret not in vill_blob
    assert "DOCTOR_PRIVATE_THOUGHT_337" not in vill_blob
    # Villager CAN see their own earlier thought and public speech
    assert villager_thought_secret in vill_blob
    assert "Good morning village, stay alert." in vill_blob
    # Villager sees ONLY their own role among living players
    for p in vill_view["players"]:
        if p["name"] == villager.name:
            assert p["role"] == "villager"
        else:
            assert "role" not in p

    # 2. Check Seer's view: sees own inspection, NEVER coven whisper or others' thoughts/roles
    seer_view = build_agent_view(state, seer.name)
    seer_blob = json.dumps(seer_view) + build_system_prompt_v1(seer_view) + json.dumps(
        build_messages_v1(seer_view, phase=Phase.DAY_DISCUSSION)
    )
    assert seer_verdict_secret in seer_blob
    assert seer_thought_secret in seer_blob
    assert vamp_whisper_secret not in seer_blob
    assert vamp1_thought_secret not in seer_blob
    assert doctor_protect_secret not in seer_blob
    assert villager_thought_secret not in seer_blob
    for p in seer_view["players"]:
        if p["name"] == seer.name:
            assert p["role"] == "seer"
        else:
            assert "role" not in p

    # 3. Check Vampire 2's view: sees coven whisper + fellow vampire's role,
    #    NEVER Vampire 1's private_reasoning, NEVER Seer/Doctor secrets or non-vampire roles!
    v2_view = build_agent_view(state, vamp2.name)
    v2_blob = json.dumps(v2_view) + build_system_prompt_v1(v2_view) + json.dumps(
        build_messages_v1(v2_view, phase=Phase.DAY_DISCUSSION)
    )
    assert vamp_whisper_secret in v2_blob
    assert vamp1_thought_secret not in v2_blob
    assert seer_verdict_secret not in v2_blob
    assert doctor_protect_secret not in v2_blob
    assert villager_thought_secret not in v2_blob
    for p in v2_view["players"]:
        if p["name"] in (vamp1.name, vamp2.name):
            assert p["role"] == "vampire"
        else:
            assert "role" not in p

    # 4. Dead player with role_revealed=True becomes publicly visible
    vamp1.alive = False
    vamp1.role_revealed = True
    vill_view_after = build_agent_view(state, villager.name)
    vamp1_entry = next(p for p in vill_view_after["players"] if p["name"] == vamp1.name)
    assert vamp1_entry["role"] == "vampire"


def test_memory_v2_isolates_secrets_and_enforces_token_budget() -> None:
    """v2 rolling memory never leaks secrets and trims dialogue to respect token_budget."""
    cfg = load_config()
    state = create_initial_state(cfg, game_id="iso_v2", seed=12, rng=random.Random(12))
    state.day = 2
    vamp1 = state.living_by_role(Role.VAMPIRE)[0]
    villager = state.living_by_role(Role.VILLAGER)[0]

    state.add_event(
        phase="night_2",
        kind="whisper",
        visibility=Visibility.COVEN,
        actor=vamp1.name,
        public_text="V2_COVEN_CANARY_SECRET",
        private_reasoning="V2_VAMP_PRIVATE_CANARY",
    )
    # Add 20 verbose Day 2 speeches to verify v2 trims under a tight budget
    for idx in range(20):
        state.add_event(
            phase="day_2_discussion",
            kind="speak",
            visibility=Visibility.PUBLIC,
            actor=villager.name,
            public_text=f"Speech number {idx}: " + ("verbose village debate words " * 25),
            private_reasoning=f"Thought {idx}",
        )

    view = build_agent_view(state, villager.name)
    sys_prompt = build_system_prompt_v2(view)
    msgs = build_messages_v2(
        view,
        phase=Phase.DAY_DISCUSSION,
        system_prompt=sys_prompt,
        token_budget=900,
    )
    blob = sys_prompt + msgs[0]["content"]
    assert "V2_COVEN_CANARY_SECRET" not in blob
    assert "V2_VAMP_PRIVATE_CANARY" not in blob
    assert estimate_messages_tokens(msgs, system_prompt=sys_prompt) <= 950
