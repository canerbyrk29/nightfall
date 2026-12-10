"""Configuration loading and validation for Nightfall."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.yaml"
DEFAULT_PERSONAS_PATH = PROJECT_ROOT / "config" / "personas.yaml"


class RolesConfig(BaseModel):
    """Role counts for a Nightfall match."""

    vampire: int = Field(default=2, ge=1)
    seer: int = Field(default=1, ge=0)
    doctor: int = Field(default=1, ge=0)
    villager: int = Field(default=2, ge=0)

    @property
    def total(self) -> int:
        """Return total number of players across all roles."""
        return self.vampire + self.seer + self.doctor + self.villager


class GameConfig(BaseModel):
    """Core game rules and match parameters."""

    players: int = Field(default=6, ge=4)
    roles: RolesConfig = Field(default_factory=RolesConfig)
    whisper_rounds: int = Field(default=1, ge=0, le=5)
    discussion_rounds: int = Field(default=2, ge=1, le=5)
    max_days: int = Field(default=6, ge=1, le=20)
    seed: int = Field(default=42)

    @model_validator(mode="after")
    def validate_role_sum(self) -> GameConfig:
        """Ensure configured role counts equal the player count."""
        if self.roles.total != self.players:
            raise ValueError(
                f"Role counts sum to {self.roles.total}, but game.players is {self.players}."
            )
        if self.roles.vampire >= self.players - self.roles.vampire:
            raise ValueError("Vampires must start strictly outnumbered by villagers.")
        return self


class AgentConfig(BaseModel):
    """Agent profile and generation parameters."""

    profile: Literal["v1", "v2", "v3"] = "v1"
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, ge=32, le=8192)
    token_budget: int = Field(default=2048, ge=256)
    max_steps_per_turn: int = Field(default=3, ge=1, le=10)


class LLMConfig(BaseModel):
    """LM Studio OpenAI-compatible server settings."""

    base_url: str = "http://localhost:1234/v1"
    api_key: str = "lm-studio"
    model_id: str = ""
    timeout_seconds: float = Field(default=120.0, gt=0.0)
    max_retries: int = Field(default=1, ge=0, le=5)


class TelemetryConfig(BaseModel):
    """Sentry Agent Tracing configuration."""

    enabled: bool = True
    dsn: str = ""
    environment: str = "local"
    conversation_mode: Literal["game", "player"] = "game"
    org_url: str = ""


class LoggingConfig(BaseModel):
    """Local JSONL game log configuration."""

    runs_dir: str = "runs"


class PersonaConfig(BaseModel):
    """Fixed low-cardinality persona definition for an agent."""

    name: str
    occupation: str
    personality: str
    speaking_style: str


class NightfallConfig(BaseModel):
    """Top-level validated Nightfall application configuration."""

    game: GameConfig = Field(default_factory=GameConfig)
    agent: AgentConfig = Field(default_factory=AgentConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    personas: list[PersonaConfig] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_persona_count(self) -> NightfallConfig:
        """Ensure there are enough unique personas for all players."""
        if len(self.personas) < self.game.players:
            raise ValueError(
                f"Need at least {self.game.players} personas, found {len(self.personas)}."
            )
        names = [p.name for p in self.personas]
        if len(names) != len(set(names)):
            raise ValueError("Persona names must be unique.")
        return self


def load_config(
    config_path: Path | None = None,
    personas_path: Path | None = None,
    env_path: Path | None = None,
) -> NightfallConfig:
    """Load Nightfall configuration from YAML files and environment variables.

    Args:
        config_path: Optional path to main YAML config (defaults to config/default.yaml).
        personas_path: Optional path to personas YAML (defaults to config/personas.yaml).
        env_path: Optional path to .env file (defaults to project root .env).

    Returns:
        Validated NightfallConfig instance.
    """
    resolved_env = env_path or (PROJECT_ROOT / ".env")
    if resolved_env.exists():
        load_dotenv(dotenv_path=resolved_env, override=False)
    else:
        load_dotenv(override=False)

    cfg_file = config_path or DEFAULT_CONFIG_PATH
    personas_file = personas_path or DEFAULT_PERSONAS_PATH

    raw_cfg: dict = {}
    if cfg_file.exists():
        with cfg_file.open("r", encoding="utf-8") as fh:
            raw_cfg = yaml.safe_load(fh) or {}

    raw_personas: list[dict] = []
    if personas_file.exists():
        with personas_file.open("r", encoding="utf-8") as fh:
            personas_data = yaml.safe_load(fh) or {}
            raw_personas = personas_data.get("personas", [])

    # Apply environment overrides
    llm_section = dict(raw_cfg.get("llm") or {})
    if env_base_url := os.getenv("LMSTUDIO_BASE_URL"):
        llm_section["base_url"] = env_base_url.strip()
    if env_api_key := os.getenv("LMSTUDIO_API_KEY"):
        llm_section["api_key"] = env_api_key.strip()
    if env_model_id := os.getenv("MODEL_ID"):
        llm_section["model_id"] = env_model_id.strip()
    raw_cfg["llm"] = llm_section

    telemetry_section = dict(raw_cfg.get("telemetry") or {})
    if env_dsn := os.getenv("SENTRY_DSN"):
        telemetry_section["dsn"] = env_dsn.strip()
    if env_env := os.getenv("SENTRY_ENVIRONMENT"):
        telemetry_section["environment"] = env_env.strip()
    if env_org_url := os.getenv("SENTRY_ORG_URL"):
        telemetry_section["org_url"] = env_org_url.strip().rstrip("/")
    raw_cfg["telemetry"] = telemetry_section

    raw_cfg["personas"] = raw_personas
    return NightfallConfig.model_validate(raw_cfg)
