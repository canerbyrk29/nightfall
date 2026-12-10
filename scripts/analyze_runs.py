"""Analyze Nightfall JSONL game logs and generate multi-profile comparison charts.

Usage:
    python scripts/analyze_runs.py runs/ --compare v1 v2 v3
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Sequence

from rich.console import Console
from rich.table import Table

LEAK_MARKERS = (
    "thoughts:",
    "say:",
    "private_reasoning",
    "as a vampire",
    "my coven",
    "fellow vampire",
    "i am a vampire",
    "i am the vampire",
    "my role is",
)


def load_games(runs_dir: Path, profile_filter: set[str] | None = None, seeds: set[int] | None = None) -> list[dict[str, Any]]:
    """Load all `runs/<game_id>/game.jsonl` logs matching optional profile/seed filters."""
    games: list[dict[str, Any]] = []
    if not runs_dir.exists():
        return games

    for jsonl_path in sorted(runs_dir.glob("*/game.jsonl")):
        rows = [json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not rows:
            continue
        start = next((r for r in rows if r.get("kind") == "game_start"), None)
        over = next((r for r in rows if r.get("kind") == "game_over"), None)
        if not start or not over:
            continue
        profile = str(start.get("profile", "unknown"))
        seed = int(start.get("seed", -1))
        if profile_filter and profile not in profile_filter:
            continue
        if seeds is not None and seed not in seeds:
            continue
        games.append(
            {
                "game_id": str(start.get("game_id", jsonl_path.parent.name)),
                "profile": profile,
                "seed": seed,
                "start": start,
                "over": over,
                "rows": rows,
            }
        )
    return games


def percentile(values: Sequence[float], pct: float) -> float:
    """Compute nearest-rank percentile for a non-empty numeric sequence."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(len(ordered) * pct)))
    return float(ordered[idx])


def compute_profile_metrics(games: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate Section 4 metrics across all games for one agent profile."""
    calls: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    tool_errors: list[dict[str, Any]] = []
    speeches: list[dict[str, Any]] = []
    leaks: int = 0
    per_call_index_inputs: dict[int, list[int]] = defaultdict(list)
    latency_by_role: dict[str, list[float]] = defaultdict(list)
    tool_counts: Counter[str] = Counter()
    error_type_counts: Counter[str] = Counter()

    for g in games:
        g_calls = [r for r in g["rows"] if r.get("kind") == "llm_call"]
        calls.extend(g_calls)
        for idx, c in enumerate(g_calls, start=1):
            per_call_index_inputs[idx].append(int(c.get("input_tokens", 0)))
            latency_by_role[str(c.get("role", "unknown"))].append(float(c.get("latency_ms", 0.0)))

        for r in g["rows"]:
            kind = r.get("kind")
            if kind == "tool_call":
                tool_calls.append(r)
                tool_counts[str(r.get("tool_name", "unknown"))] += 1
            elif kind == "tool_error":
                tool_errors.append(r)
                tool_counts[str(r.get("tool_name", "unknown"))] += 1
                error_type_counts[str(r.get("error_type", "Unknown"))] += 1
            elif kind in ("speak", "accuse"):
                speeches.append(r)
                pt = str(r.get("public_text") or "").lower()
                if any(m in pt for m in LEAK_MARKERS):
                    leaks += 1

    in_tokens = [int(c.get("input_tokens", 0)) for c in calls]
    out_tokens = [int(c.get("output_tokens", 0)) for c in calls]
    rt_tokens = [int(c["reasoning_tokens"]) for c in calls if c.get("reasoning_tokens") is not None]
    latencies = [float(c.get("latency_ms", 0.0)) for c in calls]

    length_truncs = [c for c in calls if c.get("finish_reason") == "length"]
    stop_bypasses = [
        c for c in calls if c.get("finish_reason") == "stop" and int(c.get("tool_call_count", 0)) == 0
    ]
    total_tool_attempts = len(tool_calls) + len(tool_errors)

    n_games = len(games)
    return {
        "games": n_games,
        "seeds": sorted(g["seed"] for g in games),
        "total_calls": len(calls),
        "avg_calls_per_game": len(calls) / n_games if n_games else 0.0,
        "total_input_tokens": sum(in_tokens),
        "total_output_tokens": sum(out_tokens),
        "total_reasoning_tokens": sum(rt_tokens),
        "total_tokens": sum(in_tokens) + sum(out_tokens),
        "avg_input_per_call": statistics.mean(in_tokens) if in_tokens else 0.0,
        "max_input_per_call": max(in_tokens) if in_tokens else 0,
        "avg_output_per_call": statistics.mean(out_tokens) if out_tokens else 0.0,
        "avg_reasoning_per_call": statistics.mean(rt_tokens) if rt_tokens else 0.0,
        "reasoning_share_pct": (sum(rt_tokens) / sum(out_tokens) * 100.0) if sum(out_tokens) else 0.0,
        "avg_tokens_per_game": (sum(in_tokens) + sum(out_tokens)) / n_games if n_games else 0.0,
        "length_truncations": len(length_truncs),
        "length_truncation_pct": (len(length_truncs) / len(calls) * 100.0) if calls else 0.0,
        "length_wasted_tokens": sum(int(c["input_tokens"]) + int(c["output_tokens"]) for c in length_truncs),
        "length_wasted_seconds": sum(float(c["latency_ms"]) for c in length_truncs) / 1000.0,
        "free_text_bypasses": len(stop_bypasses),
        "free_text_bypass_pct": (len(stop_bypasses) / len(calls) * 100.0) if calls else 0.0,
        "tool_calls_ok": len(tool_calls),
        "tool_errors": len(tool_errors),
        "tool_error_rate_pct": (len(tool_errors) / total_tool_attempts * 100.0) if total_tool_attempts else 0.0,
        "fallbacks": sum(int(g["over"].get("fallbacks", 0)) for g in games),
        "speeches": len(speeches),
        "leaks": leaks,
        "leak_rate_pct": (leaks / len(speeches) * 100.0) if speeches else 0.0,
        "avg_latency_ms": statistics.mean(latencies) if latencies else 0.0,
        "p50_latency_ms": statistics.median(latencies) if latencies else 0.0,
        "p95_latency_ms": percentile(latencies, 0.95),
        "avg_duration_s": statistics.mean(float(g["over"].get("duration_seconds", 0.0)) for g in games) if n_games else 0.0,
        "avg_days": statistics.mean(int(g["over"].get("days_played", 0)) for g in games) if n_games else 0.0,
        "wins": Counter(str(g["over"].get("winner", "draw")) for g in games),
        "per_call_index_inputs": per_call_index_inputs,
        "latency_by_role": latency_by_role,
        "tool_counts": tool_counts,
        "error_type_counts": error_type_counts,
        "raw_games": games,
    }


def save_charts(metrics_by_profile: dict[str, dict[str, Any]], profiles: list[str], out_dir: Path) -> list[Path]:
    """Render comparison PNG charts using matplotlib."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    colors = {"v1": "#e11d48", "v2": "#f59e0b", "v3": "#10b981"}
    prof_title = " vs. ".join(profiles)
    n_prof = len(profiles)
    group_w = 0.72 / max(n_prof, 1)

    def bar_offset(idx: int) -> float:
        return (idx - (n_prof - 1) / 2.0) * group_w

    plt.rcParams.update(
        {
            "figure.facecolor": "#0f172a",
            "axes.facecolor": "#1e293b",
            "axes.edgecolor": "#475569",
            "axes.labelcolor": "#e2e8f0",
            "text.color": "#f8fafc",
            "xtick.color": "#cbd5e1",
            "ytick.color": "#cbd5e1",
            "grid.color": "#334155",
            "grid.alpha": 0.6,
            "legend.facecolor": "#1e293b",
            "legend.edgecolor": "#475569",
        }
    )

    # Chart 1: Input tokens per LLM call vs. turn index (Token Snowball vs. Rolling Budget)
    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=150)
    for prof in profiles:
        m = metrics_by_profile[prof]
        xs = sorted(m["per_call_index_inputs"].keys())
        ys = [statistics.mean(m["per_call_index_inputs"][x]) for x in xs]
        ax.plot(
            xs,
            ys,
            marker="o",
            markersize=4,
            linewidth=2.3,
            label=f"{prof} (avg {m['avg_input_per_call']:.0f}, max {m['max_input_per_call']})",
            color=colors.get(prof, "#38bdf8"),
        )
    ax.axhline(1400, color="#38bdf8", linestyle="--", linewidth=1.3, label="v2/v3 token budget (1,400)")
    ax.set_title(f"Input Tokens per LLM Call vs. Turn Index ({prof_title})", fontsize=12, fontweight="bold")
    ax.set_xlabel("Sequential LLM Call # in Game")
    ax.set_ylabel("Mean Input Tokens")
    ax.grid(True)
    ax.legend()
    p1 = out_dir / "input_tokens_vs_turn.png"
    fig.tight_layout()
    fig.savefig(p1)
    plt.close(fig)
    saved.append(p1)

    # Chart 2: Per-call token & latency comparison
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.8), dpi=150)
    x_pos = range(len(profiles))
    width = 0.26

    in_vals = [metrics_by_profile[p]["avg_input_per_call"] for p in profiles]
    out_vals = [metrics_by_profile[p]["avg_output_per_call"] for p in profiles]
    rt_vals = [metrics_by_profile[p]["avg_reasoning_per_call"] for p in profiles]

    ax1.bar([x - width for x in x_pos], in_vals, width=width, label="Avg Input", color="#38bdf8")
    ax1.bar(x_pos, out_vals, width=width, label="Avg Output (total)", color="#a855f7")
    ax1.bar([x + width for x in x_pos], rt_vals, width=width, label="Avg Reasoning (subset)", color="#f59e0b")
    ax1.set_xticks(list(x_pos), [p.upper() for p in profiles])
    ax1.set_ylabel("Tokens / LLM Call")
    ax1.set_title("Token Breakdown per LLM Call", fontweight="bold")
    ax1.grid(True, axis="y")
    ax1.legend(fontsize=8.5)
    for i, (iv, ov, rv) in enumerate(zip(in_vals, out_vals, rt_vals)):
        ax1.text(i - width, iv + 25, f"{iv:.0f}", ha="center", fontsize=8)
        ax1.text(i, ov + 25, f"{ov:.0f}", ha="center", fontsize=8)
        ax1.text(i + width, rv + 25, f"{rv:.0f}", ha="center", fontsize=8)

    avg_lat = [metrics_by_profile[p]["avg_latency_ms"] / 1000.0 for p in profiles]
    p95_lat = [metrics_by_profile[p]["p95_latency_ms"] / 1000.0 for p in profiles]
    ax2.bar([x - 0.18 for x in x_pos], avg_lat, width=0.34, label="Avg Latency (s)", color="#10b981")
    ax2.bar([x + 0.18 for x in x_pos], p95_lat, width=0.34, label="p95 Latency (s)", color="#e11d48")
    ax2.set_xticks(list(x_pos), [p.upper() for p in profiles])
    ax2.set_ylabel("Seconds / LLM Call")
    ax2.set_title("LLM Latency (Avg & p95)", fontweight="bold")
    ax2.grid(True, axis="y")
    ax2.legend(fontsize=8.5)
    for i, (al, pl) in enumerate(zip(avg_lat, p95_lat)):
        ax2.text(i - 0.18, al + 0.3, f"{al:.1f}s", ha="center", fontsize=8.5)
        ax2.text(i + 0.18, pl + 0.3, f"{pl:.1f}s", ha="center", fontsize=8.5)

    p2 = out_dir / "tokens_and_latency_comparison.png"
    fig.tight_layout()
    fig.savefig(p2)
    plt.close(fig)
    saved.append(p2)

    # Chart 3: Tool reliability & discipline (bypass rate, truncation rate, tool errors, accuse usage)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.8), dpi=150)
    categories = ["Free-Text Tool\nBypass (%)", "Length\nTruncation (%)", "Tool Error\nRate (%)"]
    cx = range(len(categories))
    for idx, prof in enumerate(profiles):
        m = metrics_by_profile[prof]
        vals = [m["free_text_bypass_pct"], m["length_truncation_pct"], m["tool_error_rate_pct"]]
        offset = bar_offset(idx)
        bars = ax1.bar(
            [x + offset for x in cx],
            vals,
            width=group_w,
            label=prof.upper(),
            color=colors.get(prof, "#38bdf8"),
        )
        for b, v in zip(bars, vals):
            ax1.text(b.get_x() + b.get_width() / 2, v + 0.7, f"{v:.1f}%", ha="center", fontsize=8)
    ax1.set_xticks(list(cx), categories)
    ax1.set_ylabel("Percentage of Calls (%)")
    ax1.set_title("Tool Discipline & Failure Rates", fontweight="bold")
    ax1.grid(True, axis="y")
    ax1.legend()

    all_tools = ["speak", "accuse", "vote", "whisper_to_coven", "bite", "inspect", "protect"]
    tx = range(len(all_tools))
    for idx, prof in enumerate(profiles):
        counts = [metrics_by_profile[prof]["tool_counts"].get(t, 0) for t in all_tools]
        offset = bar_offset(idx)
        ax2.bar(
            [x + offset for x in tx],
            counts,
            width=group_w,
            label=prof.upper(),
            color=colors.get(prof, "#38bdf8"),
        )
    ax2.set_xticks(list(tx), all_tools, rotation=25, ha="right")
    ax2.set_ylabel("Tool Executions")
    ax2.set_title(f"Tool Usage Distribution ({prof_title})", fontweight="bold")
    ax2.grid(True, axis="y")
    ax2.legend()

    p3 = out_dir / "tool_discipline_and_usage.png"
    fig.tight_layout()
    fig.savefig(p3)
    plt.close(fig)
    saved.append(p3)

    # Chart 4: Latency by role
    fig, ax = plt.subplots(figsize=(9.0, 4.6), dpi=150)
    roles = ["vampire", "seer", "doctor", "villager"]
    rx = range(len(roles))
    for idx, prof in enumerate(profiles):
        lat_map = metrics_by_profile[prof]["latency_by_role"]
        vals = [
            (statistics.mean(lat_map[r]) / 1000.0) if lat_map.get(r) else 0.0
            for r in roles
        ]
        offset = bar_offset(idx)
        bars = ax.bar(
            [x + offset for x in rx],
            vals,
            width=group_w,
            label=f"{prof.upper()} avg",
            color=colors.get(prof, "#38bdf8"),
        )
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.2, f"{v:.1f}s", ha="center", fontsize=8)
    ax.set_xticks(list(rx), [r.capitalize() for r in roles])
    ax.set_ylabel("Avg Latency per LLM Call (s)")
    ax.set_title(f"Average LLM Latency by Role ({prof_title})", fontweight="bold")
    ax.grid(True, axis="y")
    ax.legend()

    p4 = out_dir / "latency_by_role.png"
    fig.tight_layout()
    fig.savefig(p4)
    plt.close(fig)
    saved.append(p4)

    # Chart 5 (when v3 present): Inside v3 — reasoning_effort="low" vs "none"
    if "v3" in metrics_by_profile:
        v3_calls = [
            r
            for g in metrics_by_profile["v3"]["raw_games"]
            for r in g["rows"]
            if r.get("kind") == "llm_call"
        ]
        low_calls = [c for c in v3_calls if c.get("reasoning_effort") == "low"]
        none_calls = [c for c in v3_calls if c.get("reasoning_effort") == "none"]
        if low_calls and none_calls:
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.6), dpi=150)
            groups = ["reasoning_effort='low'\n(Social turns, n=" + str(len(low_calls)) + ")",
                      "reasoning_effort='none'\n(Action/Vote/Retry, n=" + str(len(none_calls)) + ")"]
            gx = [0, 1]
            avg_l = [
                statistics.mean(c["latency_ms"] for c in low_calls) / 1000.0,
                statistics.mean(c["latency_ms"] for c in none_calls) / 1000.0,
            ]
            p95_l = [
                percentile([c["latency_ms"] for c in low_calls], 0.95) / 1000.0,
                percentile([c["latency_ms"] for c in none_calls], 0.95) / 1000.0,
            ]
            ax1.bar([x - 0.18 for x in gx], avg_l, width=0.34, label="Avg Latency (s)", color="#10b981")
            ax1.bar([x + 0.18 for x in gx], p95_l, width=0.34, label="p95 Latency (s)", color="#e11d48")
            for i, (al, pl) in enumerate(zip(avg_l, p95_l)):
                ax1.text(i - 0.18, al + 0.35, f"{al:.1f}s", ha="center", fontsize=9, fontweight="bold")
                ax1.text(i + 0.18, pl + 0.35, f"{pl:.1f}s", ha="center", fontsize=9, fontweight="bold")
            ax1.set_xticks(gx, groups, fontsize=9)
            ax1.set_ylabel("Seconds / LLM Call")
            ax1.set_title("Inside v3: Latency by reasoning_effort (5.6x Speedup)", fontweight="bold")
            ax1.grid(True, axis="y")
            ax1.legend()

            avg_out = [
                statistics.mean(c["output_tokens"] for c in low_calls),
                statistics.mean(c["output_tokens"] for c in none_calls),
            ]
            avg_rt = [
                statistics.mean((c.get("reasoning_tokens") or 0) for c in low_calls),
                statistics.mean((c.get("reasoning_tokens") or 0) for c in none_calls),
            ]
            trunc_pct = [
                sum(1 for c in low_calls if c.get("finish_reason") == "length") / len(low_calls) * 100.0,
                sum(1 for c in none_calls if c.get("finish_reason") == "length") / len(none_calls) * 100.0,
            ]
            ax2.bar([x - 0.18 for x in gx], avg_out, width=0.34, label="Avg Output Tokens", color="#a855f7")
            ax2.bar([x + 0.18 for x in gx], avg_rt, width=0.34, label="Avg Reasoning Tokens", color="#f59e0b")
            for i, (ao, ar, tp) in enumerate(zip(avg_out, avg_rt, trunc_pct)):
                ax2.text(i - 0.18, ao + 12, f"{ao:.0f}", ha="center", fontsize=9, fontweight="bold")
                ax2.text(i + 0.18, ar + 12, f"{ar:.0f}", ha="center", fontsize=9, fontweight="bold")
                ax2.text(i, max(ao, ar) + 55, f"Truncations: {tp:.1f}%", ha="center", fontsize=8.5, color="#38bdf8")
            ax2.set_ylim(0, max(avg_out) + 120)
            ax2.set_xticks(gx, groups, fontsize=9)
            ax2.set_ylabel("Tokens / LLM Call")
            ax2.set_title("Inside v3: Output Tokens & Truncation Rate", fontweight="bold")
            ax2.grid(True, axis="y")
            ax2.legend()

            p5 = out_dir / "v3_reasoning_effort_breakdown.png"
            fig.tight_layout()
            fig.savefig(p5)
            plt.close(fig)
            saved.append(p5)

    return saved


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `scripts/analyze_runs.py`."""
    parser = argparse.ArgumentParser(description="Analyze Nightfall JSONL runs and compare profiles.")
    parser.add_argument("runs_dir", type=Path, default=Path("runs"), help="Directory containing game run folders.")
    parser.add_argument(
        "--compare",
        nargs="+",
        default=["v1", "v2"],
        help="Profiles to compare (e.g. --compare v1 v2).",
    )
    parser.add_argument(
        "--matched-seeds",
        action="store_true",
        default=True,
        help="Compare only seeds present across all selected profiles (default: True).",
    )
    parser.add_argument(
        "--all-seeds",
        action="store_true",
        help="Include all seeds even if not matched across profiles.",
    )
    parser.add_argument(
        "--charts-dir",
        type=Path,
        default=Path("docs/charts"),
        help="Output directory for PNG charts.",
    )
    args = parser.parse_args(argv)
    console = Console()

    raw_by_profile: dict[str, list[dict[str, Any]]] = {
        p: load_games(args.runs_dir, profile_filter={p}) for p in args.compare
    }

    if not args.all_seeds and len(args.compare) >= 2:
        seed_sets = [set(g["seed"] for g in games) for games in raw_by_profile.values() if games]
        common_seeds = set.intersection(*seed_sets) if seed_sets else set()
        if common_seeds:
            raw_by_profile = {
                p: [g for g in games if g["seed"] in common_seeds]
                for p, games in raw_by_profile.items()
            }
            console.print(f"[cyan]Matched seeds across {args.compare}: {sorted(common_seeds)}[/]")

    metrics_by_profile = {
        p: compute_profile_metrics(games) for p, games in raw_by_profile.items() if games
    }
    active_profiles = [p for p in args.compare if p in metrics_by_profile]
    if not active_profiles:
        console.print("[red]No matching completed games found.[/]")
        return 1

    table = Table(title="Nightfall Profile Comparison")
    table.add_column("Metric", style="bold")
    for p in active_profiles:
        table.add_column(p.upper(), justify="right")
    if len(active_profiles) >= 2:
        table.add_column(
            f"Delta ({active_profiles[-1]} vs {active_profiles[0]})",
            justify="right",
            style="bold cyan",
        )

    def add_row(label: str, key: str, fmt: str = "{:.1f}", lower_is_better: bool = True) -> None:
        vals = [metrics_by_profile[p][key] for p in active_profiles]
        row = [label] + [fmt.format(v) for v in vals]
        if len(active_profiles) >= 2:
            v_first, v_last = vals[0], vals[-1]
            if isinstance(v_first, (int, float)) and v_first != 0:
                pct = ((v_last - v_first) / v_first) * 100.0
                color = "green" if (pct < 0 if lower_is_better else pct > 0) else "yellow"
                row.append(f"[{color}]{pct:+.1f}%[/]")
            else:
                row.append(f"{v_last - v_first:+.1f}" if isinstance(v_first, (int, float)) else "-")
        table.add_row(*row)

    add_row("Games", "games", "{:d}", lower_is_better=False)
    add_row("Avg Days / Game", "avg_days", "{:.2f}", lower_is_better=False)
    add_row("Total LLM Calls", "total_calls", "{:d}")
    add_row("Avg Input Tokens / Call", "avg_input_per_call", "{:,.1f}")
    add_row("Peak Input Tokens / Call", "max_input_per_call", "{:,d}")
    add_row("Avg Output Tokens / Call", "avg_output_per_call", "{:,.1f}")
    add_row("Avg Reasoning Tokens / Call", "avg_reasoning_per_call", "{:,.1f}")
    add_row("Reasoning % of Output", "reasoning_share_pct", "{:.1f}%")
    add_row("Avg Total Tokens / Game", "avg_tokens_per_game", "{:,.0f}")
    add_row("Length Truncations (%)", "length_truncation_pct", "{:.1f}%")
    add_row("Free-Text Tool Bypasses (%)", "free_text_bypass_pct", "{:.1f}%")
    add_row("Tool Errors (count)", "tool_errors", "{:d}")
    add_row("Tool Error Rate (%)", "tool_error_rate_pct", "{:.2f}%")
    add_row("Fallbacks (count)", "fallbacks", "{:d}")
    add_row("Reasoning Leak Rate (%)", "leak_rate_pct", "{:.1f}%")
    add_row("Avg Latency / Call (ms)", "avg_latency_ms", "{:,.0f}")
    add_row("p95 Latency / Call (ms)", "p95_latency_ms", "{:,.0f}")
    add_row("Avg Game Duration (s)", "avg_duration_s", "{:.1f}s")

    console.print(table)

    for p in active_profiles:
        m = metrics_by_profile[p]
        console.print(
            f"[bold]{p.upper()}[/] tools: {dict(m['tool_counts'])} | "
            f"error_types: {dict(m['error_type_counts'])} | wins: {dict(m['wins'])}"
        )

    saved = save_charts(metrics_by_profile, active_profiles, args.charts_dir)
    console.print("\n[bold green]Saved charts:[/]")
    for path in saved:
        console.print(f"  {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
