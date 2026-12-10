"""v1 naive memory builder: resends the full visible game transcript on every call."""

from __future__ import annotations

from typing import Any

from nightfall.game.roles import Phase, Role
from nightfall.agents.prompts import build_turn_instruction


def _format_event_line(ev: dict[str, Any]) -> str:
    """Format one visible event record as a human-readable transcript line."""
    day = ev.get("day", 0)
    phase = ev.get("phase", "")
    kind = ev.get("kind", "")
    actor = ev.get("actor")
    target = ev.get("target")
    text = ev.get("text")
    vis = ev.get("visibility", "public")
    own_thought = ev.get("own_private_reasoning")

    prefix = f"[Day {day} | {phase}]"
    if vis == "coven":
        prefix += " [COVEN]"
    elif vis == "private":
        prefix += " [PRIVATE]"

    if kind == "game_start":
        body = text or "The game has started."
    elif kind == "whisper":
        body = f"{actor} whispered to the coven: {text}"
    elif kind == "bite":
        body = f"{actor} chose to bite {target}."
    elif kind == "inspect":
        body = text or f"You inspected {target}."
    elif kind == "protect":
        body = text or f"You protected {target}."
    elif kind == "dawn_result":
        body = text or "Dawn broke."
    elif kind == "speak":
        body = f'{actor} said: "{text}"'
    elif kind == "accuse":
        body = f'{actor} accused {target}: "{text}"'
    elif kind == "vote":
        body = f"{actor} voted for {target}."
    elif kind == "elimination":
        body = text or f"{target} was eliminated."
    else:
        body = text or f"{kind} ({actor or 'village'})"

    line = f"{prefix} {body}"
    if own_thought:
        line += f"\n  (Your earlier private thought: {own_thought})"
    return line


def build_messages_v1(
    view: dict[str, Any],
    *,
    phase: Phase,
    night_step: str | None = None,
    discussion_round: int = 1,
    total_vampires: int = 2,
) -> list[dict[str, Any]]:
    """Build OpenAI chat messages (excluding system prompt) using the full visible transcript.

    The first user message is formatted descriptively so Sentry Conversations derives a clear
    conversation title.

    Args:
        view: Strictly isolated per-agent view from `build_agent_view`.
        phase: Current game phase.
        night_step: Optional night sub-step ("whisper" or "bite").
        discussion_round: Current discussion round number.
        total_vampires: Starting vampire count for the opening narration.

    Returns:
        List of OpenAI user/assistant message dicts (without the system message).
    """
    game_id = view["game_id"]
    players = view["players"]
    player_names = ", ".join(p["name"] for p in players)
    intro = (
        f"Nightfall game {game_id} — Night 1 begins. "
        f"{len(players)} players ({player_names}), {total_vampires} vampires hidden."
    )

    events = view.get("events") or []
    transcript_lines = [_format_event_line(ev) for ev in events if ev.get("kind") != "game_start"]

    status_lines = [
        f"Living players: {', '.join(view['living_players'])}",
        f"Dead players: {', '.join(view['dead_players']) if view['dead_players'] else 'none'}",
    ]
    revealed = [
        f"{p['name']} ({p['role']})"
        for p in players
        if not p["alive"] and "role" in p
    ]
    if revealed:
        status_lines.append(f"Revealed dead roles: {', '.join(revealed)}")

    transcript_block = (
        "\n".join(transcript_lines)
        if transcript_lines
        else "(No events yet — this is the start of the game.)"
    )

    instruction = build_turn_instruction(
        phase=phase,
        day=view["day"],
        role=Role(view["self"]["role"]),
        night_step=night_step,
        living_players=view["living_players"],
        last_protected=view.get("last_protected_target"),
        discussion_round=discussion_round,
    )

    full_user_prompt = (
        f"{intro}\n\n"
        f"=== Current Village Status ===\n"
        + "\n".join(status_lines)
        + f"\n\n=== Full Visible Transcript ({len(transcript_lines)} events) ===\n"
        f"{transcript_block}\n\n"
        f"=== Your Turn ===\n"
        f"{instruction}"
    )

    return [{"role": "user", "content": full_user_prompt}]
