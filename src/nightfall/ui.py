"""Rich terminal UI renderer for live Nightfall matches (great for demo recordings)."""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from nightfall.telemetry.sentry_setup import build_trace_url

ROLE_STYLES: dict[str, str] = {
    "vampire": "bold red",
    "seer": "bold cyan",
    "doctor": "bold green",
    "villager": "bold white",
}


class RichGameUI:
    """Renders live Nightfall game events to the terminal using `rich`."""

    def __init__(
        self,
        console: Console | None = None,
        *,
        detective_mode: bool = False,
        org_url: str = "",
    ) -> None:
        self.console = console or Console()
        self.detective_mode = detective_mode
        self.org_url = org_url
        self._roles: dict[str, str] = {}

    def handle_event(self, event: dict[str, Any]) -> None:
        """Render a single GameEngine event dictionary to the terminal."""
        kind = event.get("kind", "")

        if kind == "game_start":
            self._render_game_start(event)
        elif kind == "phase_change":
            self._render_phase_change(event)
        elif kind == "whisper":
            self._render_whisper(event)
        elif kind == "bite":
            self._render_night_action("Bite", event, style="red")
        elif kind == "inspect":
            self._render_night_action("Inspect", event, style="cyan")
        elif kind == "protect":
            self._render_night_action("Protect", event, style="green")
        elif kind == "dawn_result":
            self._render_dawn(event)
        elif kind == "speak":
            self._render_speak(event)
        elif kind == "accuse":
            self._render_accuse(event)
        elif kind == "vote":
            self._render_vote(event)
        elif kind == "elimination":
            self._render_elimination(event)
        elif kind == "fallback":
            self._render_fallback(event)
        elif kind == "game_over":
            self._render_game_over(event)

    def _render_game_start(self, event: dict[str, Any]) -> None:
        players = event.get("players") or []
        for p in players:
            self._roles[p["name"]] = p["role"]

        table = Table(title="Village Roster", expand=True)
        table.add_column("Player", style="bold")
        table.add_column("Occupation", style="dim")
        if self.detective_mode:
            table.add_column("Secret Role")
        table.add_column("Personality")

        for p in players:
            row = [p["name"], p["occupation"]]
            if self.detective_mode:
                role = p["role"]
                row.append(f"[{ROLE_STYLES.get(role, 'white')}]{role.upper()}[/]")
            row.append(p["personality"])
            table.add_row(*row)

        header = (
            f"[bold magenta]NIGHTFALL[/] — Game [bold cyan]#{event.get('game_id')}[/]  |  "
            f"Profile: [bold yellow]{event.get('profile')}[/]  |  "
            f"Seed: [bold]{event.get('seed')}[/]  |  "
            f"Model: [bold green]{event.get('model_id')}[/]"
        )
        if self.detective_mode:
            header += "  |  [bold magenta]DETECTIVE MODE ON[/]"

        self.console.print(Panel(header, border_style="magenta"))
        self.console.print(table)

    def _render_phase_change(self, event: dict[str, Any]) -> None:
        phase = str(event.get("phase", ""))
        if phase.startswith("night"):
            self.console.print()
            self.console.print(Rule(f"[bold blue]MOONRISE — {phase.upper()}[/]", style="blue"))
        elif "discussion" in phase:
            self.console.print()
            self.console.print(
                Rule(f"[bold yellow]VILLAGE SQUARE — {phase.upper()}[/]", style="yellow")
            )
        elif "vote" in phase:
            self.console.print()
            self.console.print(Rule(f"[bold red]JUDGMENT — {phase.upper()}[/]", style="red"))
        else:
            self.console.print(Rule(phase.upper()))

    def _render_whisper(self, event: dict[str, Any]) -> None:
        if not self.detective_mode:
            return
        actor = event.get("actor", "?")
        text = event.get("public_text", "")
        thought = event.get("private_reasoning")
        body = f"[italic red]\"{text}\"[/]"
        if thought:
            body = f"[dim italic]Thought: {thought}[/]\n{body}"
        self.console.print(
            Panel(body, title=f"[red]Coven Whisper — {actor}[/]", border_style="dim red")
        )

    def _render_night_action(self, label: str, event: dict[str, Any], *, style: str) -> None:
        if not self.detective_mode:
            return
        actor = event.get("actor", "?")
        target = event.get("target", "?")
        verdict = event.get("verdict")
        extra = f" -> verdict: [bold]{verdict}[/]" if verdict else ""
        thought = event.get("private_reasoning")
        line = f"[{style}]{label}[/]: [bold]{actor}[/] -> [bold]{target}[/]{extra}"
        if thought:
            line += f"\n  [dim italic]Thought: {thought}[/]"
        self.console.print(line)

    def _render_dawn(self, event: dict[str, Any]) -> None:
        killed = event.get("killed")
        text = event.get("public_text", "")
        border = "red" if killed else "green"
        title = "DAWN — BLOOD IN THE VILLAGE" if killed else "DAWN — A QUIET NIGHT"
        self.console.print(Panel(f"[bold]{text}[/]", title=title, border_style=border))

    def _render_speak(self, event: dict[str, Any]) -> None:
        actor = event.get("actor", "?")
        role = event.get("role", "")
        speech = event.get("public_text", "")
        thought = event.get("private_reasoning")
        rnd = event.get("round", 1)

        title = f"[bold]{actor}[/] (Round {rnd})"
        if self.detective_mode and role:
            title = f"[{ROLE_STYLES.get(role, 'white')}]{role.upper()}:{actor}[/] (Round {rnd})"

        body = Text()
        if self.detective_mode and thought:
            body.append(f"Private thought: {thought}\n\n", style="dim italic magenta")
        body.append(speech, style="white")
        self.console.print(Panel(body, title=title, border_style="cyan"))

    def _render_accuse(self, event: dict[str, Any]) -> None:
        actor = event.get("actor", "?")
        target = event.get("target", "?")
        role = event.get("role", "")
        reason = event.get("public_text", "")
        thought = event.get("private_reasoning")

        title = f"[bold yellow]{actor} ACCUSES {target}![/]"
        if self.detective_mode and role:
            title = f"[{ROLE_STYLES.get(role, 'yellow')}]{role.upper()}:{actor}[/] [bold yellow]ACCUSES {target}![/]"

        body = Text()
        if self.detective_mode and thought:
            body.append(f"Private thought: {thought}\n\n", style="dim italic magenta")
        body.append(reason, style="bold yellow")
        self.console.print(Panel(body, title=title, border_style="yellow"))

    def _render_vote(self, event: dict[str, Any]) -> None:
        actor = event.get("actor", "?")
        target = event.get("target", "abstain")
        thought = event.get("private_reasoning")
        role = event.get("role", "")
        actor_label = (
            f"[{ROLE_STYLES.get(role, 'white')}]{role.upper()}:{actor}[/]"
            if self.detective_mode and role
            else f"[bold]{actor}[/]"
        )
        target_style = "dim" if target == "abstain" else "bold red"
        self.console.print(f"  Vote: {actor_label} -> [{target_style}]{target}[/]")
        if self.detective_mode and thought:
            self.console.print(f"    [dim italic]Thought: {thought}[/]")

    def _render_elimination(self, event: dict[str, Any]) -> None:
        target = event.get("target")
        text = event.get("public_text", "")
        border = "red" if target else "yellow"
        self.console.print(Panel(f"[bold]{text}[/]", title="VOTE RESULT", border_style=border))

    def _render_fallback(self, event: dict[str, Any]) -> None:
        actor = event.get("actor", "?")
        action = event.get("action", "action")
        self.console.print(
            f"  [bold red][FALLBACK][/] {actor} failed to produce a valid '{action}' call; "
            "safe default applied."
        )

    def _render_game_over(self, event: dict[str, Any]) -> None:
        winner = str(event.get("winner", "draw")).upper()
        reason = event.get("win_reason", "")
        roles = event.get("roles") or {}
        survivors = set(event.get("survivors") or [])

        role_table = Table(title="Final Role Reveal", expand=True)
        role_table.add_column("Player", style="bold")
        role_table.add_column("Role")
        role_table.add_column("Status")
        for name, role in roles.items():
            status = "[green]Alive[/]" if name in survivors else "[red]Dead[/]"
            role_table.add_row(name, f"[{ROLE_STYLES.get(role, 'white')}]{role.upper()}[/]", status)

        metrics = Table(show_header=False, box=None)
        metrics.add_row("Winner", f"[bold]{winner}[/] — {reason}")
        metrics.add_row("Days Played", str(event.get("days_played", 0)))
        metrics.add_row("LLM Calls", str(event.get("total_llm_calls", 0)))
        metrics.add_row(
            "Tokens",
            f"in={event.get('total_input_tokens', 0):,}  "
            f"out={event.get('total_output_tokens', 0):,}  "
            f"total={event.get('total_tokens', 0):,}",
        )
        metrics.add_row("Tool Errors", str(event.get("total_tool_errors", 0)))
        metrics.add_row("Fallbacks", str(event.get("fallbacks", 0)))
        metrics.add_row("Duration", f"{event.get('duration_seconds', 0):.1f}s")

        trace_id = str(event.get("trace_id", ""))
        if trace_id:
            metrics.add_row("Sentry Trace ID", trace_id)
            trace_url = build_trace_url(self.org_url, trace_id)
            if trace_url:
                metrics.add_row("Sentry Trace URL", trace_url)

        self.console.print()
        self.console.print(Panel(metrics, title=f"GAME OVER — {winner} WIN", border_style="magenta"))
        self.console.print(role_table)
