"""Sentry SDK 3.x initialization, tagging, and conversation helpers."""

from __future__ import annotations

import sentry_sdk
from sentry_sdk.integrations.openai import OpenAIIntegration

from nightfall import __version__
from nightfall.config import NightfallConfig


def init_sentry(
    cfg: NightfallConfig,
    *,
    game_id: str | None = None,
    seed: int | None = None,
    profile: str | None = None,
    model_id: str | None = None,
) -> bool:
    """Initialize Sentry SDK 3.x with manual AI Agent Tracing defaults.

    Disables automatic `OpenAIIntegration` so manual `gen_ai.chat` spans do not
    produce duplicate model spans in Sentry.

    Args:
        cfg: Loaded NightfallConfig.
        game_id: Optional game identifier tag.
        seed: Optional game RNG seed tag.
        profile: Optional agent profile tag ("v1" or "v2").
        model_id: Optional model identifier tag.

    Returns:
        True if Sentry was initialized with a DSN, False otherwise.
    """
    if not cfg.telemetry.enabled or not cfg.telemetry.dsn:
        return False

    env = cfg.telemetry.environment or "local"
    traces_sample_rate = 0.1 if env.lower() == "production" else 1.0

    sentry_sdk.init(
        dsn=cfg.telemetry.dsn,
        traces_sample_rate=traces_sample_rate,
        environment=env,
        release=f"nightfall@{__version__}",
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
        disabled_integrations=[OpenAIIntegration],
    )

    set_game_tags(
        game_id=game_id,
        seed=seed,
        profile=profile or cfg.agent.profile,
        model_id=model_id or cfg.llm.model_id,
    )
    return True


def set_game_tags(
    *,
    game_id: str | None = None,
    seed: int | None = None,
    profile: str | None = None,
    model_id: str | None = None,
) -> None:
    """Attach low-cardinality Nightfall tags to the active Sentry scope."""
    if game_id is not None:
        sentry_sdk.set_tag("game.id", str(game_id))
    if seed is not None:
        sentry_sdk.set_tag("game.seed", str(seed))
    if profile is not None:
        sentry_sdk.set_tag("agent.profile", str(profile))
    if model_id:
        sentry_sdk.set_tag("model.id", str(model_id))


def set_conversation_id(conversation_id: str) -> None:
    """Bind a Sentry AI conversation ID to the current scope."""
    sentry_sdk.ai.set_conversation_id(conversation_id)


def build_trace_url(org_url: str, trace_id: str) -> str:
    """Build a direct Sentry trace URL from SENTRY_ORG_URL and a trace ID."""
    base = org_url.strip().rstrip("/")
    if not base or not trace_id:
        return ""
    return f"{base}/explore/traces/trace/{trace_id}/"


def flush_sentry(timeout: float = 5.0) -> None:
    """Flush queued Sentry spans, logs, and error events before process exit."""
    sentry_sdk.flush(timeout=timeout)
