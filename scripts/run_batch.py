"""Run a sequential batch of Nightfall games and print a summary table.

Usage:
    python scripts/run_batch.py --profile v1 --games 5 --seed-start 1
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from nightfall.batch import run_batch
from nightfall.config import load_config
from nightfall.llm.client import LLMError


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `scripts/run_batch.py`."""
    parser = argparse.ArgumentParser(
        description="Run N sequential Nightfall games for a given agent profile."
    )
    parser.add_argument("--config", type=Path, default=None, help="Optional YAML config path.")
    parser.add_argument("--profile", choices=["v1", "v2", "v3"], default="v1", help="Agent profile.")
    parser.add_argument("--games", type=int, default=5, help="Number of games to run.")
    parser.add_argument("--seed-start", type=int, default=1, help="First RNG seed.")
    parser.add_argument("--model", type=str, default=None, help="Override LM Studio model ID.")
    parser.add_argument("--no-sentry", action="store_true", help="Disable Sentry tracing.")
    args = parser.parse_args(argv)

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


if __name__ == "__main__":
    sys.exit(main())
