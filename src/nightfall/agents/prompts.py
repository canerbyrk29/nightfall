"""Centralized system and turn prompts for Nightfall agents (v1, v2, and v3)."""

from __future__ import annotations

from typing import Any

from nightfall.game.roles import Phase, Role


def build_system_prompt_v1(view: dict[str, Any]) -> str:
    """Build the generic first-pass (v1) system prompt for an agent.

    Args:
        view: Strictly isolated per-agent view from `build_agent_view`.

    Returns:
        System instruction string.
    """
    self_info = view["self"]
    role = Role(self_info["role"])
    name = self_info["name"]
    occupation = self_info["occupation"]
    personality = self_info["personality"]
    speaking_style = self_info["speaking_style"]

    role_line = f"Your secret role is {role.value.upper()}."
    if role == Role.VAMPIRE:
        allies = view.get("fellow_vampires") or []
        ally_text = ", ".join(allies) if allies else "none (you are the last vampire)"
        role_line += (
            f" Your fellow vampire(s): {ally_text}. "
            "Your goal is to eliminate villagers at night and avoid detection during the day."
        )
    elif role == Role.SEER:
        role_line += (
            " Each night you can inspect one player to learn if they are a vampire. "
            "Help the village eliminate all vampires."
        )
    elif role == Role.DOCTOR:
        role_line += (
            " Each night you can protect one player from being bitten "
            "(you cannot protect the same player two nights in a row). "
            "Help the village eliminate all vampires."
        )
    else:
        role_line += " You have no night power. Use discussion and voting to eliminate all vampires."

    return (
        f"You are {name}, the village {occupation}, playing Nightfall (a vampire social deduction game).\n"
        f"Personality: {personality}\n"
        f"Speaking style: {speaking_style}\n"
        f"{role_line}\n\n"
        "Use the provided tool to take your action each turn. "
        "Include your internal thoughts in `private_reasoning` (or a THOUGHTS: section) "
        "and what you want to say publicly in the public message field (or a SAY: section). "
        "Keep responses concise and in character."
    )


def build_turn_instruction(
    *,
    phase: Phase,
    day: int,
    role: Role,
    night_step: str | None = None,
    living_players: list[str],
    last_protected: str | None = None,
    discussion_round: int = 1,
) -> str:
    """Build the per-turn action prompt telling the agent what action to take now."""
    living_str = ", ".join(living_players)

    if phase == Phase.NIGHT:
        if role == Role.VAMPIRE and night_step == "whisper":
            return (
                f"Night {day} — Coven Whisper. Living players: {living_str}. "
                "Call `whisper_to_coven` to coordinate privately with your fellow vampire on who to bite tonight."
            )
        if role == Role.VAMPIRE and night_step == "bite":
            return (
                f"Night {day} — Vampire Bite. Living players: {living_str}. "
                "Call `bite` to choose one living non-vampire player to bite tonight."
            )
        if role == Role.SEER:
            return (
                f"Night {day} — Seer Inspection. Living players: {living_str}. "
                "Call `inspect` on one living player (not yourself) to learn whether they are a vampire."
            )
        if role == Role.DOCTOR:
            extra = (
                f" You protected {last_protected} last night, so you MUST choose someone else."
                if last_protected
                else ""
            )
            return (
                f"Night {day} — Doctor Protection. Living players: {living_str}.{extra} "
                "Call `protect` to shield one living player from a vampire bite tonight."
            )

    if phase == Phase.DAY_DISCUSSION:
        return (
            f"Day {day} Discussion (Round {discussion_round}). Living players: {living_str}. "
            "Call `speak` to address the village, or `accuse` to formally accuse a living suspect. "
            "If replying in text, format as:\nTHOUGHTS: <private thoughts>\nSAY: <public statement>"
        )

    if phase == Phase.DAY_VOTE:
        return (
            f"Day {day} Vote. Living players: {living_str}. "
            "Call `vote` with the name of one living player to eliminate (not yourself), or 'abstain'."
        )

    return f"Take your action for {phase.value}. Living players: {living_str}."


def build_system_prompt_v2(view: dict[str, Any]) -> str:
    """Build tight, role-specific v2 system prompt enforcing tool-only output and concise reasoning.

    Directly addresses v1 trace findings:
    - Eliminates the free-text THOUGHTS:/SAY: escape hatch (33.1% tool bypass in v1).
    - Constrains verbosity to reduce 71.2% reasoning token burn and `length` truncations.
    - Adds concrete role playbooks to counter v1's 0-5 village coordination collapse.
    """
    self_info = view["self"]
    role = Role(self_info["role"])
    name = self_info["name"]
    occupation = self_info["occupation"]
    personality = self_info["personality"]

    if role == Role.VAMPIRE:
        allies = view.get("fellow_vampires") or []
        ally_text = ", ".join(allies) if allies else "none"
        role_guide = (
            f"Secret Role: VAMPIRE (fellow vampire: {ally_text}). "
            "Coordinate at night to eliminate key threats (Seer/Doctor). "
            "By day, blend in as a helpful villager, avoid overtly defending your partner, "
            "and steer votes onto suspicious villagers without revealing your role."
        )
    elif role == Role.SEER:
        role_guide = (
            "Secret Role: SEER (Village team). Each night inspect a living player. "
            "If you confirm a vampire, share the exact name and verdict clearly during Day Discussion "
            "(use `accuse` to rally votes) and vote for confirmed vampires — never abstain when you have a culprit."
        )
    elif role == Role.DOCTOR:
        role_guide = (
            "Secret Role: DOCTOR (Village team). Each night protect a living player from bites "
            "(never the same player two nights in a row). By day, protect credible Seer claims, "
            "spot coordinated two-player vote blocs, and vote decisively against likely vampires."
        )
    else:
        role_guide = (
            "Secret Role: VILLAGER (Village team). Watch for credible Seer claims, "
            "deflections, and pairs who consistently defend or vote together. "
            "Use `accuse` when you spot a contradiction and vote to eliminate the strongest suspect."
        )

    return (
        f"You are {name} ({occupation}) in Nightfall, a 6-player vampire social deduction game.\n"
        f"Style: {personality}\n"
        f"{role_guide}\n\n"
        "STRICT OUTPUT RULES:\n"
        "1. ALWAYS act by calling one of the provided tools — never reply with plain text only.\n"
        "2. Keep your internal thinking brief and decisive (at most 3 short sentences) so you never run out of tokens.\n"
        "3. Put 1-2 short sentences of secret thoughts in `private_reasoning` and 2-3 punchy in-character sentences in your public speech/reason.\n"
        "4. Never target dead players or yourself (except Doctor self-protect)."
    )


def build_turn_instruction_v2(
    *,
    phase: Phase,
    day: int,
    role: Role,
    self_name: str,
    night_step: str | None = None,
    living_players: list[str],
    fellow_vampires: list[str] | None = None,
    last_protected: str | None = None,
    discussion_round: int = 1,
) -> str:
    """Build crisp v2 turn instructions listing exact eligible targets to prevent tool errors."""
    others = [p for p in living_players if p != self_name]
    vamp_set = set(fellow_vampires or []) | ({self_name} if role == Role.VAMPIRE else set())

    if phase == Phase.NIGHT:
        if role == Role.VAMPIRE and night_step == "whisper":
            targets = [p for p in living_players if p not in vamp_set]
            return (
                f"Night {day} Coven Whisper. Valid bite targets tonight: {', '.join(targets)}. "
                "Call `whisper_to_coven` with a brief 1-2 sentence plan."
            )
        if role == Role.VAMPIRE and night_step == "bite":
            targets = [p for p in living_players if p not in vamp_set]
            return (
                f"Night {day} Vampire Bite. Valid targets: {', '.join(targets)}. "
                "Call `bite` on one target from that list."
            )
        if role == Role.SEER:
            return (
                f"Night {day} Seer Inspection. Valid targets: {', '.join(others)}. "
                "Call `inspect` on one player from that list."
            )
        if role == Role.DOCTOR:
            valid = [p for p in living_players if p != last_protected]
            rule = f" (cannot repeat {last_protected})" if last_protected else ""
            return (
                f"Night {day} Doctor Protection{rule}. Valid targets: {', '.join(valid)}. "
                "Call `protect` on one player from that list."
            )

    if phase == Phase.DAY_DISCUSSION:
        return (
            f"Day {day} Discussion Round {discussion_round}. Valid accusation targets: {', '.join(others)}. "
            "Call `speak` to share observations/defense OR `accuse` to formally accuse a suspect. "
            "Keep speech concise (2-3 sentences)."
        )

    if phase == Phase.DAY_VOTE:
        return (
            f"Day {day} Elimination Vote. Valid targets: {', '.join(others)}, or 'abstain'. "
            f"You CANNOT vote for yourself ({self_name}). Call `vote` now."
        )

    return f"Call a valid tool for {phase.value}."


def build_system_prompt_v3(view: dict[str, Any]) -> str:
    """Build v3 system prompt: v2 discipline + trace-driven Seer-claim village heuristic.

    In v1 and v2 traces (0-10 Village record), the Village repeatedly voted out an uncontested
    Day 1 Seer (e.g. Elias in v1_s0003, Lucia in v2_s0005) while vampires stayed united.
    v3 keeps v2's compact structure and adds one concise deduction principle for village roles.
    """
    base = build_system_prompt_v2(view)
    role = Role(view["self"]["role"])
    if role in (Role.DOCTOR, Role.VILLAGER):
        return (
            base
            + "\n5. If only one player claims Seer with no counter-claim, treat their inspection seriously "
            "and test their accused suspect before voting out the lone Seer."
        )
    return base
