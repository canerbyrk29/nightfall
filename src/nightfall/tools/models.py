"""Pydantic v2 argument models for all Nightfall agent tools."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _ToolArgsBase(BaseModel):
    """Base model rejecting unknown fields and trimming whitespace."""

    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="before")
    @classmethod
    def _strip_strings(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class WhisperToCovenArgs(_ToolArgsBase):
    """Arguments for `whisper_to_coven` (vampires only, night phase)."""

    message: str = Field(min_length=1, max_length=1000)
    private_reasoning: str = Field(default="", max_length=2000)


class BiteArgs(_ToolArgsBase):
    """Arguments for `bite` (vampires only, night phase)."""

    target: str = Field(min_length=1, max_length=100)
    private_reasoning: str = Field(default="", max_length=2000)


class InspectArgs(_ToolArgsBase):
    """Arguments for `inspect` (seer only, night phase)."""

    target: str = Field(min_length=1, max_length=100)
    private_reasoning: str = Field(default="", max_length=2000)


class ProtectArgs(_ToolArgsBase):
    """Arguments for `protect` (doctor only, night phase)."""

    target: str = Field(min_length=1, max_length=100)
    private_reasoning: str = Field(default="", max_length=2000)


class SpeakArgs(_ToolArgsBase):
    """Arguments for `speak` (all living players, day discussion phase)."""

    public_message: str = Field(min_length=1, max_length=1500)
    private_reasoning: str = Field(default="", max_length=2000)


class AccuseArgs(_ToolArgsBase):
    """Arguments for `accuse` (all living players, day discussion phase)."""

    target: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=1000)
    private_reasoning: str = Field(default="", max_length=2000)


class VoteArgs(_ToolArgsBase):
    """Arguments for `vote` (all living players, day vote phase)."""

    target: str = Field(min_length=1, max_length=100)
    private_reasoning: str = Field(default="", max_length=2000)


TOOL_ARG_MODELS: dict[str, type[BaseModel]] = {
    "whisper_to_coven": WhisperToCovenArgs,
    "bite": BiteArgs,
    "inspect": InspectArgs,
    "protect": ProtectArgs,
    "speak": SpeakArgs,
    "accuse": AccuseArgs,
    "vote": VoteArgs,
}
