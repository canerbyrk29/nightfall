"""v2 rolling compact memory builder with strict token budgeting and context guard."""

from __future__ import annotations

from typing import Any

from nightfall.agents.prompts import build_turn_instruction_v2
from nightfall.game.roles import Phase, Role
from nightfall.llm.tokens import estimate_messages_tokens


def _truncate(text: str, max_chars: int) -> str:
    """Compact whitespace and truncate long strings cleanly."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rstrip() + "..."


def _summarize_events_v2(
    events: list[dict[str, Any]],
    *,
    current_day: int,
    max_recent_speeches: int = 8,
    speech_char_limit: int = 220,
) -> tuple[list[str], list[str], list[str]]:
    """Split visible events into compact facts, own secrets, and recent dialogue.

    Returns:
        Tuple of `(village_facts, secret_intel, recent_dialogue)`.
    """
    facts: list[str] = []
    secrets: list[str] = []
    dialogue: list[str] = []
    older_day_counts: dict[int, int] = {}

    for ev in events:
        kind = ev.get("kind", "")
        day = int(ev.get("day", 0))
        actor = ev.get("actor")
        target = ev.get("target")
        text = ev.get("text") or ""
        vis = ev.get("visibility", "public")

        if kind == "dawn_result":
            facts.append(f"Day {day} dawn: {_truncate(text, 140)}")
        elif kind == "elimination":
            facts.append(f"Day {day} vote: {_truncate(text, 160)}")
        elif kind == "vote" and day == current_day:
            dialogue.append(f"[Vote] {actor} -> {target}")
        elif vis == "private" and kind in ("inspect", "protect"):
            secrets.append(f"[Night {day}] {_truncate(text, 140)}")
        elif vis == "coven" and day == current_day:
            if kind == "whisper":
                secrets.append(f"[Coven N{day}] {actor}: {_truncate(text, 180)}")
            elif kind == "bite":
                secrets.append(f"[Coven N{day}] {actor} bit {target}")
        elif kind in ("speak", "accuse"):
            if day == current_day:
                if kind == "accuse":
                    dialogue.append(f"[Accuse] {actor} -> {target}: {_truncate(text, speech_char_limit)}")
                else:
                    dialogue.append(f"{actor}: {_truncate(text, speech_char_limit)}")
            else:
                older_day_counts[day] = older_day_counts.get(day, 0) + 1

    for old_day in sorted(older_day_counts):
        facts.append(
            f"Day {old_day} discussion: {older_day_counts[old_day]} speeches (summarized above by vote result)."
        )

    if len(dialogue) > max_recent_speeches:
        dropped = len(dialogue) - max_recent_speeches
        dialogue = [f"(...{dropped} earlier Day {current_day} statements omitted for brevity...)"] + dialogue[
            -max_recent_speeches:
        ]

    return facts, secrets, dialogue


def build_messages_v2(
    view: dict[str, Any],
    *,
    phase: Phase,
    system_prompt: str,
    tools: list[dict[str, Any]] | None = None,
    token_budget: int = 1400,
    night_step: str | None = None,
    discussion_round: int = 1,
    total_vampires: int = 2,
) -> list[dict[str, Any]]:
    """Build compact, token-budgeted chat messages for v2 agents.

    Keeps the first user line descriptive for Sentry Conversations while replacing
    the unbounded v1 transcript with structured facts, role-specific intel, a
    sliding dialogue window, and a hard context-guard trimmer.

    Args:
        view: Strictly isolated per-agent view from `build_agent_view`.
        phase: Current game phase.
        system_prompt: System prompt string (included in token budget accounting).
        tools: Offered OpenAI tool schemas (included in token budget accounting).
        token_budget: Maximum estimated input tokens allowed for this request.
        night_step: Optional night sub-step ("whisper" or "bite").
        discussion_round: Current discussion round number.
        total_vampires: Starting vampire count.

    Returns:
        Single-element OpenAI user message list guaranteed to respect `token_budget`
        as closely as possible by trimming older dialogue/notes first.
    """
    game_id = view["game_id"]
    players = view["players"]
    player_names = ", ".join(p["name"] for p in players)
    current_day = int(view["day"])
    self_info = view["self"]
    role = Role(self_info["role"])

    intro = (
        f"Nightfall game {game_id} — Day {current_day} ({phase.value}). "
        f"{len(players)} players ({player_names}), {total_vampires} vampires started."
    )

    revealed = [f"{p['name']}={p['role']}" for p in players if not p["alive"] and "role" in p]
    status_block = (
        f"Alive ({len(view['living_players'])}): {', '.join(view['living_players'])}\n"
        f"Dead: {', '.join(revealed) if revealed else 'none'}"
    )

    instruction = build_turn_instruction_v2(
        phase=phase,
        day=current_day,
        role=role,
        self_name=self_info["name"],
        night_step=night_step,
        living_players=view["living_players"],
        fellow_vampires=view.get("fellow_vampires") or [],
        last_protected=view.get("last_protected_target"),
        discussion_round=discussion_round,
    )

    events = view.get("events") or []
    recent_notes = [_truncate(n, 140) for n in (view.get("private_notes") or [])[-2:]]

    # Iteratively tighten dialogue window if estimated tokens exceed `token_budget`
    for max_speeches, char_limit, keep_notes in (
        (8, 220, True),
        (5, 160, True),
        (3, 120, False),
        (2, 90, False),
    ):
        facts, secrets, dialogue = _summarize_events_v2(
            events,
            current_day=current_day,
            max_recent_speeches=max_speeches,
            speech_char_limit=char_limit,
        )

        sections = [intro, f"Status:\n{status_block}"]
        if facts:
            sections.append("Key Events:\n" + "\n".join(f"- {f}" for f in facts[-6:]))
        if secrets:
            sections.append("Your Private Intel:\n" + "\n".join(f"- {s}" for s in secrets[-5:]))
        if dialogue:
            sections.append(f"Recent Day {current_day} Dialogue:\n" + "\n".join(f"- {d}" for d in dialogue))
        if keep_notes and recent_notes:
            sections.append("Your Recent Notes:\n" + "\n".join(f"- {n}" for n in recent_notes))
        sections.append(f"Action Required:\n{instruction}")

        messages = [{"role": "user", "content": "\n\n".join(sections)}]
        est = estimate_messages_tokens(messages, system_prompt=system_prompt, tools=tools)
        if est <= token_budget:
            return messages

    return messages
