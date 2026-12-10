"""Sequential batch runner for evaluating Nightfall profiles across reproducible seeds."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nightfall.config import NightfallConfig
from nightfall.game.engine import GameEngine, GameSummary
from nightfall.llm.client import LLMError, LMStudioClient, LMStudioUnavailableError
from nightfall.telemetry import build_trace_url, flush_sentry, init_sentry


def run_batch(
    *,
    cfg: NightfallConfig,
    profile: str,
    games: int,
    seed_start: int = 1,
    model_override: str | None = None,
    no_sentry: bool = False,
    console: Console | None = None,
    runs_dir: Path | None = None,
) -> list[GameSummary]:
    """Run N Nightfall games sequentially on seeds `seed_start .. seed_start + games - 1`.

    Args:
        cfg: Loaded NightfallConfig.
        profile: Agent profile ("v1" or "v2").
        games: Number of sequential matches to run.
        seed_start: First integer seed in the batch.
        model_override: Optional model ID override.
        no_sentry: If True, disables Sentry telemetry.
        console: Optional Rich console for progress output.
        runs_dir: Optional override for JSONL output directory.

    Returns:
        List of GameSummary records for all completed games.
    """
    out = console or Console()
    cfg.agent.profile = profile  # type: ignore[assignment]
    if model_override:
        cfg.llm.model_id = model_override
    if no_sentry:
        cfg.telemetry.enabled = False

    client = LMStudioClient(cfg.llm)
    try:
        model_id = client.resolve_model_id()
    except LMStudioUnavailableError as exc:
        out.print(Panel(str(exc), title="LM Studio Unavailable", border_style="red"))
        raise
    except LLMError as exc:
        out.print(Panel(str(exc), title=f"LLM Error ({exc.error_type})", border_style="red"))
        raise

    sentry_active = init_sentry(
        cfg,
        profile=profile,
        model_id=model_id,
    )

    out.print(
        Panel(
            f"[bold magenta]NIGHTFALL BATCH[/]  |  Profile: [bold yellow]{profile}[/]  |  "
            f"Games: [bold cyan]{games}[/] (seeds {seed_start}..{seed_start + games - 1})  |  "
            f"Model: [bold green]{model_id}[/]  |  "
            f"Sentry: {'[green]ON[/]' if sentry_active else '[yellow]OFF[/]'}",
            border_style="magenta",
        )
    )

    summaries: list[GameSummary] = []

    for idx in range(games):
        seed = seed_start + idx
        game_id = f"{profile}_s{seed:04d}"
        out.print(
            f"\n[bold cyan][{idx + 1}/{games}][/] Starting [bold]{game_id}[/] (seed={seed})..."
        )

        engine = GameEngine(cfg=cfg, llm=client, runs_dir=runs_dir)
        try:
            _, summary = engine.run_game(
                game_id=game_id,
                seed=seed,
                profile=profile,
                model_id=model_id,
            )
            summaries.append(summary)
            out.print(
                f"  [green]Finished[/] {game_id}: winner=[bold]{summary.winner.upper()}[/], "
                f"days={summary.days_played}, calls={summary.total_llm_calls}, "
                f"tokens={summary.total_tokens:,} (in={summary.total_input_tokens:,}, "
                f"out={summary.total_output_tokens:,}), tool_errors={summary.total_tool_errors}, "
                f"fallbacks={summary.fallbacks}, duration={summary.duration_seconds:.1f}s"
            )
            if sentry_active and summary.trace_id:
                url = build_trace_url(cfg.telemetry.org_url, summary.trace_id)
                out.print(f"  [dim]Trace: {url or summary.trace_id}[/]")
        except KeyboardInterrupt:
            out.print("\n[yellow]Batch interrupted by user. Flushing Sentry spans...[/]")
            break
        finally:
            if sentry_active:
                flush_sentry(timeout=10.0)

    print_batch_summary(summaries, profile=profile, org_url=cfg.telemetry.org_url, console=out)
    return summaries


def print_batch_summary(
    summaries: Sequence[GameSummary],
    *,
    profile: str,
    org_url: str = "",
    console: Console | None = None,
) -> None:
    """Render a Rich summary table for a completed batch of Nightfall games."""
    out = console or Console()
    if not summaries:
        out.print("[yellow]No games completed.[/]")
        return

    table = Table(title=f"Nightfall Batch Summary — Profile {profile} ({len(summaries)} games)")
    table.add_column("Game ID", style="cyan")
    table.add_column("Seed", justify="right")
    table.add_column("Winner", style="bold")
    table.add_column("Days", justify="right")
    table.add_column("Calls", justify="right")
    table.add_column("In Tokens", justify="right")
    table.add_column("Out Tokens", justify="right")
    table.add_column("Total Tokens", justify="right", style="bold")
    table.add_column("Tool Errs", justify="right")
    table.add_column("Fallbacks", justify="right")
    table.add_column("Duration", justify="right")
    table.add_column("Trace ID", style="dim")

    for s in summaries:
        table.add_row(
            s.game_id,
            str(s.seed),
            s.winner.upper(),
            str(s.days_played),
            str(s.total_llm_calls),
            f"{s.total_input_tokens:,}",
            f"{s.total_output_tokens:,}",
            f"{s.total_tokens:,}",
            str(s.total_tool_errors),
            str(s.fallbacks),
            f"{s.duration_seconds:.1f}s",
            s.trace_id[:12] + "..." if s.trace_id else "-",
        )

    n = len(summaries)
    avg_calls = sum(s.total_llm_calls for s in summaries) / n
    avg_in = sum(s.total_input_tokens for s in summaries) / n
    avg_out = sum(s.total_output_tokens for s in summaries) / n
    avg_tot = sum(s.total_tokens for s in summaries) / n
    tot_err = sum(s.total_tool_errors for s in summaries)
    tot_fb = sum(s.fallbacks for s in summaries)
    avg_dur = sum(s.duration_seconds for s in summaries) / n

    table.add_section()
    table.add_row(
        "AVERAGE / TOTAL",
        "-",
        f"Vamp:{sum(1 for s in summaries if s.winner == 'vampires')} "
        f"Vill:{sum(1 for s in summaries if s.winner == 'village')} "
        f"Draw:{sum(1 for s in summaries if s.winner == 'draw')}",
        f"{sum(s.days_played for s in summaries) / n:.1f}",
        f"{avg_calls:.1f}",
        f"{avg_in:,.0f}",
        f"{avg_out:,.0f}",
        f"{avg_tot:,.0f}",
        f"{tot_err} tot",
        f"{tot_fb} tot",
        f"{avg_dur:.1f}s",
        "",
    )
    out.print()
    out.print(table)
    if org_url:
        out.print("\n[bold]Sentry Trace Links:[/]")
        for s in summaries:
            if s.trace_id:
                out.print(f"  {s.game_id}: {build_trace_url(org_url, s.trace_id)}")
