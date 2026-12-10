"""Command-line interface for Nightfall."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Sequence

import sentry_sdk
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nightfall import __version__
from nightfall.batch import run_batch
from nightfall.config import load_config
from nightfall.game.engine import GameEngine
from nightfall.llm.client import (
    LLMError,
    LLMResponse,
    LMStudioClient,
    LMStudioUnavailableError,
    ToolCallResult,
)
from nightfall.telemetry import (
    agent_span,
    build_trace_url,
    chat_span,
    flush_sentry,
    game_span,
    init_sentry,
    phase_span,
    record_agent_output,
    record_chat_error,
    record_chat_response,
    record_tool_error,
    record_tool_result,
    set_conversation_id,
    tool_span,
)
from nightfall.ui import RichGameUI

console = Console()

SMOKE_TEST_TOOL = {
    "type": "function",
    "function": {
        "name": "speak",
        "description": "Speak publicly to the village while keeping your private reasoning hidden.",
        "parameters": {
            "type": "object",
            "properties": {
                "public_message": {
                    "type": "string",
                    "description": "What you say out loud to the other villagers.",
                },
                "private_reasoning": {
                    "type": "string",
                    "description": "Your secret internal thoughts (not shared with the village).",
                },
            },
            "required": ["public_message", "private_reasoning"],
        },
    },
}


def _cmd_models(config_path: Path | None) -> int:
    """List models available on the configured LM Studio server."""
    cfg = load_config(config_path=config_path)
    client = LMStudioClient(cfg.llm)
    try:
        models = client.list_models()
    except LMStudioUnavailableError as exc:
        console.print(Panel(str(exc), title="LM Studio Unavailable", border_style="red"))
        return 1
    except LLMError as exc:
        console.print(Panel(str(exc), title=f"LLM Error ({exc.error_type})", border_style="red"))
        return 1

    if not models:
        console.print(
            Panel(
                f"Connected to {cfg.llm.base_url}, but no models are currently loaded.\n"
                "Load a tool-calling model in LM Studio and try again.",
                title="No Models Loaded",
                border_style="yellow",
            )
        )
        return 1

    table = Table(title=f"LM Studio Models ({cfg.llm.base_url})")
    table.add_column("#", style="cyan", justify="right")
    table.add_column("Model ID", style="bold green")
    for idx, model_id in enumerate(models, start=1):
        table.add_row(str(idx), model_id)
    console.print(table)
    return 0


def _cmd_smoke_llm(config_path: Path | None, model_override: str | None) -> int:
    """Milestone 1 smoke test: one chat call to LM Studio with one tool."""
    cfg = load_config(config_path=config_path)
    if model_override:
        cfg.llm.model_id = model_override

    client = LMStudioClient(cfg.llm)
    try:
        model_id = client.resolve_model_id()
    except LMStudioUnavailableError as exc:
        console.print(Panel(str(exc), title="LM Studio Unavailable", border_style="red"))
        return 1
    except LLMError as exc:
        console.print(Panel(str(exc), title=f"LLM Error ({exc.error_type})", border_style="red"))
        return 1

    console.print(f"[bold cyan]Nightfall v{__version__}[/] — Milestone 1 LM Studio Smoke Test")
    console.print(f"Endpoint: [green]{cfg.llm.base_url}[/] | Model: [bold yellow]{model_id}[/]")

    messages = [
        {
            "role": "system",
            "content": (
                "You are Mara the herbalist in a village haunted by vampires. "
                "You MUST respond by calling the `speak` tool with both `public_message` "
                "and `private_reasoning`."
            ),
        },
        {
            "role": "user",
            "content": (
                "Dawn breaks over Nightfall village. Introduce yourself briefly to the village "
                "and note one cautious private thought using the `speak` tool."
            ),
        },
    ]

    try:
        response = client.chat(
            messages=messages,
            tools=[SMOKE_TEST_TOOL],
            tool_choice="auto",
            temperature=cfg.agent.temperature,
            max_tokens=cfg.agent.max_tokens,
            model=model_id,
        )
    except LLMError as exc:
        console.print(Panel(str(exc), title=f"LLM Error ({exc.error_type})", border_style="red"))
        return 1

    meta = Table(show_header=False, box=None)
    meta.add_row("Response Model", response.model)
    meta.add_row("Finish Reason", str(response.finish_reason))
    meta.add_row("Latency", f"{response.latency_ms:.0f} ms")
    meta.add_row(
        "Tokens",
        f"in={response.input_tokens}  out={response.output_tokens}  total={response.total_tokens}",
    )
    console.print(Panel(meta, title="Completion Metadata", border_style="cyan"))

    if response.reasoning_content:
        console.print(
            Panel(response.reasoning_content, title="Model Reasoning", border_style="magenta")
        )

    if response.tool_calls:
        for tc in response.tool_calls:
            try:
                pretty_args = json.dumps(json.loads(tc.arguments_raw), indent=2)
            except json.JSONDecodeError:
                pretty_args = tc.arguments_raw
            console.print(
                Panel(
                    pretty_args,
                    title=f"Tool Call: {tc.name} (id={tc.id})",
                    border_style="green",
                )
            )
        console.print("[bold green]PASS:[/] Received tool call from LM Studio.")
        return 0

    console.print(
        Panel(
            response.content or "(empty response)",
            title="Assistant Text (No Tool Call Returned)",
            border_style="yellow",
        )
    )
    console.print(
        "[bold yellow]WARN:[/] Model replied with plain text instead of calling `speak`. "
        "Make sure the loaded model in LM Studio supports OpenAI tool calling."
    )
    return 2


def _cmd_smoke_sentry(
    config_path: Path | None,
    model_override: str | None,
    offline: bool,
) -> int:
    """Milestone 2 smoke test: send one invoke_agent -> chat -> execute_tool trace to Sentry."""
    cfg = load_config(config_path=config_path)
    if model_override:
        cfg.llm.model_id = model_override

    if not cfg.telemetry.dsn:
        console.print(
            Panel(
                "SENTRY_DSN is not set. Add SENTRY_DSN to your .env file and try again.",
                title="Missing Sentry DSN",
                border_style="red",
            )
        )
        return 1

    client = LMStudioClient(cfg.llm)
    use_live_llm = not offline
    model_id = cfg.llm.model_id or "lmstudio-smoke-sim"

    if use_live_llm:
        try:
            model_id = client.resolve_model_id()
        except LMStudioUnavailableError:
            use_live_llm = False
            console.print(
                "[yellow]LM Studio is not running — falling back to simulated LLM response "
                "for the Milestone 2 Sentry instrumentation smoke test.[/]"
            )

    game_id = f"smoke_{int(time.time()) % 10000:04d}"
    initialized = init_sentry(
        cfg,
        game_id=game_id,
        seed=cfg.game.seed,
        profile=cfg.agent.profile,
        model_id=model_id,
    )
    if not initialized:
        console.print("[red]Failed to initialize Sentry.[/]")
        return 1

    set_conversation_id(f"game_{game_id}")

    agent_name = "Vampire:Mara"
    system_prompt = (
        "You are Mara the herbalist in Nightfall village. Secretly, you are a Vampire. "
        "Use the `speak` tool with `public_message` and `private_reasoning`."
    )
    user_messages = [
        {
            "role": "user",
            "content": (
                f"Nightfall game {game_id} — Night 1 has ended and Day 1 begins. "
                "6 players, 2 vampires hidden. Viktor was found dead at dawn. Address the village."
            ),
        }
    ]

    trace_id = ""
    with game_span(
        game_id,
        seed=cfg.game.seed,
        profile=cfg.agent.profile,
        model_id=model_id,
    ) as g_span:
        trace_id = getattr(g_span, "trace_id", "") or ""
        sentry_sdk.logger.info(
            "Nightfall Sentry smoke test started for game {game_id}",
            game_id=game_id,
            attributes={"agent.profile": cfg.agent.profile, "model.id": model_id},
        )

        with phase_span("day_1_discussion", day=1):
            with agent_span(
                agent_name,
                "day_1_discussion",
                system_instructions=system_prompt,
                input_messages=user_messages,
                tools=[SMOKE_TEST_TOOL],
            ) as a_span:
                response: LLMResponse
                with chat_span(
                    agent=agent_name,
                    model=model_id,
                    system=system_prompt,
                    messages=user_messages,
                    tools=[SMOKE_TEST_TOOL],
                    params={
                        "temperature": cfg.agent.temperature,
                        "max_tokens": cfg.agent.max_tokens,
                    },
                ) as c_span:
                    if use_live_llm:
                        try:
                            response = client.chat(
                                messages=[{"role": "system", "content": system_prompt}, *user_messages],
                                tools=[SMOKE_TEST_TOOL],
                                tool_choice="auto",
                                temperature=cfg.agent.temperature,
                                max_tokens=cfg.agent.max_tokens,
                                model=model_id,
                            )
                        except LLMError as exc:
                            record_chat_error(c_span, exc.error_type, str(exc), exc=exc)
                            flush_sentry()
                            console.print(Panel(str(exc), title="LLM Error", border_style="red"))
                            return 1
                    else:
                        time.sleep(0.05)
                        sim_args = {
                            "public_message": (
                                "Finding Viktor dead chills me to the bone. "
                                "Tomas, you were up late at the forge—did you hear anything?"
                            ),
                            "private_reasoning": (
                                "I bit Viktor last night with my coven partner. "
                                "Cast quiet suspicion on Tomas to draw attention away from myself."
                            ),
                        }
                        response = LLMResponse(
                            model=model_id,
                            response_id=f"chatcmpl-{game_id}",
                            content="",
                            tool_calls=[
                                ToolCallResult(
                                    id="call_smoke_1",
                                    name="speak",
                                    arguments_raw=json.dumps(sim_args),
                                )
                            ],
                            finish_reason="tool_calls",
                            input_tokens=142,
                            output_tokens=68,
                            total_tokens=210,
                            latency_ms=50.0,
                        )

                    # Extract public_message vs private_reasoning from speak tool call when present
                    public_text = response.content
                    private_reasoning: str | None = None
                    if response.tool_calls:
                        try:
                            parsed = json.loads(response.tool_calls[0].arguments_raw)
                            if isinstance(parsed, dict):
                                public_text = str(parsed.get("public_message", public_text))
                                if parsed.get("private_reasoning"):
                                    private_reasoning = str(parsed["private_reasoning"])
                        except json.JSONDecodeError:
                            pass

                    record_chat_response(
                        c_span,
                        response,
                        private_reasoning=private_reasoning,
                        public_text=public_text,
                    )

                # Sibling tool span 1: successful speak execution
                tool_args = (
                    response.tool_calls[0].arguments_raw
                    if response.tool_calls
                    else json.dumps({"public_message": public_text, "private_reasoning": private_reasoning or ""})
                )
                with tool_span(
                    agent=agent_name,
                    tool_name="speak",
                    description=SMOKE_TEST_TOOL["function"]["description"],
                    arguments=tool_args,
                ) as t_span:
                    record_tool_result(t_span, {"ok": True, "delivered": True})

                # Sibling tool span 2: intentional validation error to verify Tool Errors widget
                with tool_span(
                    agent=agent_name,
                    tool_name="vote",
                    description="Cast a vote to eliminate a living villager.",
                    arguments={"target": "Viktor", "private_reasoning": "Vote for Viktor."},
                ) as t_err_span:
                    record_tool_error(
                        t_err_span,
                        "DeadTarget",
                        "Cannot vote for Viktor: player is already dead.",
                    )

                record_agent_output(
                    a_span,
                    public_text=public_text,
                    private_reasoning=private_reasoning,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    total_tokens=response.total_tokens,
                )

    flush_sentry(timeout=10.0)

    trace_url = build_trace_url(cfg.telemetry.org_url, trace_id)
    summary = Table(show_header=False, box=None)
    summary.add_row("Game ID", game_id)
    summary.add_row("Conversation ID", f"game_{game_id}")
    summary.add_row("Mode", "Live LM Studio" if use_live_llm else "Offline Simulated LLM")
    summary.add_row("Model", model_id)
    summary.add_row("Trace ID", trace_id or "(unavailable)")
    if trace_url:
        summary.add_row("Sentry Trace URL", trace_url)
    console.print(Panel(summary, title="Milestone 2 — Sentry Smoke Test Sent", border_style="green"))
    return 0


def _cmd_play(
    *,
    config_path: Path | None,
    profile: str | None,
    seed: int | None,
    game_id: str | None,
    model_override: str | None,
    detective: bool,
    conversation_mode: str | None,
    no_sentry: bool,
) -> int:
    """Milestone 4: play one full Nightfall game with Rich UI and Sentry Agent Tracing."""
    cfg = load_config(config_path=config_path)
    if profile:
        cfg.agent.profile = profile  # type: ignore[assignment]
    if seed is not None:
        cfg.game.seed = seed
    if model_override:
        cfg.llm.model_id = model_override
    if conversation_mode:
        cfg.telemetry.conversation_mode = conversation_mode  # type: ignore[assignment]
    if no_sentry:
        cfg.telemetry.enabled = False

    client = LMStudioClient(cfg.llm)
    try:
        model_id = client.resolve_model_id()
    except LMStudioUnavailableError as exc:
        console.print(Panel(str(exc), title="LM Studio Unavailable", border_style="red"))
        return 1
    except LLMError as exc:
        console.print(Panel(str(exc), title=f"LLM Error ({exc.error_type})", border_style="red"))
        return 1

    resolved_game_id = game_id or f"{cfg.agent.profile}_s{cfg.game.seed}_{int(time.time()) % 10000:04d}"

    sentry_active = init_sentry(
        cfg,
        game_id=resolved_game_id,
        seed=cfg.game.seed,
        profile=cfg.agent.profile,
        model_id=model_id,
    )
    if sentry_active:
        console.print(
            f"[dim]Sentry Agent Tracing active (env={cfg.telemetry.environment}, "
            f"conversation_mode={cfg.telemetry.conversation_mode})[/]"
        )
    else:
        console.print("[yellow]Sentry tracing disabled (missing SENTRY_DSN or --no-sentry).[/]")

    ui = RichGameUI(
        console=console,
        detective_mode=detective,
        org_url=cfg.telemetry.org_url,
    )
    engine = GameEngine(cfg=cfg, llm=client, on_event=ui.handle_event)

    try:
        _, summary = engine.run_game(
            game_id=resolved_game_id,
            seed=cfg.game.seed,
            profile=cfg.agent.profile,
            model_id=model_id,
        )
    except KeyboardInterrupt:
        console.print("\n[yellow]Game interrupted by user. Flushing Sentry spans...[/]")
        flush_sentry(timeout=5.0)
        return 130
    finally:
        if sentry_active:
            flush_sentry(timeout=10.0)

    console.print(f"[dim]Local game log saved to: {summary.log_path}[/]")
    if sentry_active and summary.trace_id:
        console.print(
            f"[bold green]Sentry Conversation ID:[/] game_{resolved_game_id}  |  "
            f"[bold green]Trace:[/] {build_trace_url(cfg.telemetry.org_url, summary.trace_id)}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="nightfall",
        description="Nightfall — Multi-agent vampire social deduction game traced with Sentry.",
    )
    parser.add_argument("--version", action="version", version=f"nightfall {__version__}")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to YAML configuration file (default: config/default.yaml).",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("models", help="List loaded models from LM Studio (/v1/models).")

    smoke_llm = subparsers.add_parser(
        "smoke-llm",
        help="Milestone 1: send one tool-calling chat request to LM Studio.",
    )
    smoke_llm.add_argument("--model", type=str, default=None, help="Override LM Studio model ID.")

    smoke_sentry = subparsers.add_parser(
        "smoke-sentry",
        help="Milestone 2: send one invoke_agent -> chat -> execute_tool trace to Sentry.",
    )
    smoke_sentry.add_argument("--model", type=str, default=None, help="Override model ID.")
    smoke_sentry.add_argument(
        "--offline",
        action="store_true",
        help="Simulate the LLM response if LM Studio is not running.",
    )

    play_cmd = subparsers.add_parser("play", help="Play a single Nightfall game with Rich UI and Sentry tracing.")
    play_cmd.add_argument("--profile", choices=["v1", "v2", "v3"], default=None, help="Agent profile (v1, v2, or v3).")
    play_cmd.add_argument("--seed", type=int, default=None, help="Deterministic RNG seed.")
    play_cmd.add_argument("--game-id", type=str, default=None, help="Custom game ID (default auto-generated).")
    play_cmd.add_argument("--model", type=str, default=None, help="Override LM Studio model ID.")
    play_cmd.add_argument(
        "--detective",
        action="store_true",
        help="Reveal secret roles, coven whispers, night actions, and private reasoning in the terminal.",
    )
    play_cmd.add_argument(
        "--conversation-mode",
        choices=["game", "player"],
        default=None,
        help="Sentry Conversations grouping mode: one per game or one per player.",
    )
    play_cmd.add_argument(
        "--no-sentry",
        action="store_true",
        help="Disable Sentry telemetry for this run.",
    )

    batch_cmd = subparsers.add_parser("batch", help="Run a sequential batch of Nightfall games.")
    batch_cmd.add_argument("--profile", choices=["v1", "v2", "v3"], default="v1", help="Agent profile.")
    batch_cmd.add_argument("--games", type=int, default=5, help="Number of games to run.")
    batch_cmd.add_argument("--seed-start", type=int, default=1, help="Starting RNG seed.")
    batch_cmd.add_argument("--model", type=str, default=None, help="Override LM Studio model ID.")
    batch_cmd.add_argument("--no-sentry", action="store_true", help="Disable Sentry tracing.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for the `nightfall` console script."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "models":
        return _cmd_models(args.config)
    if args.command == "smoke-llm":
        return _cmd_smoke_llm(args.config, args.model)
    if args.command == "smoke-sentry":
        return _cmd_smoke_sentry(
            args.config,
            args.model,
            args.offline,
        )
    if args.command == "play":
        return _cmd_play(
            config_path=args.config,
            profile=args.profile,
            seed=args.seed,
            game_id=args.game_id,
            model_override=args.model,
            detective=args.detective,
            conversation_mode=args.conversation_mode,
            no_sentry=args.no_sentry,
        )
    if args.command == "batch":
        cfg = load_config(config_path=args.config)
        try:
            run_batch(
                cfg=cfg,
                profile=args.profile,
                games=args.games,
                seed_start=args.seed_start,
                model_override=args.model,
                no_sentry=args.no_sentry,
            )
        except LLMError:
            return 1
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
