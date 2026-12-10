"""OpenAI-compatible client wrapper for LM Studio with typed error mapping."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    BadRequestError,
    OpenAI,
)

from nightfall.config import LLMConfig

_THINK_TAG_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL | re.IGNORECASE)


class LLMError(Exception):
    """Base error for LLM interactions with a low-cardinality Sentry error.type."""

    error_type: str = "LLMError"

    def __init__(self, message: str, error_type: str | None = None) -> None:
        super().__init__(message)
        if error_type:
            self.error_type = error_type


class LMStudioUnavailableError(LLMError):
    """Raised when LM Studio is unreachable or has no model loaded."""

    error_type: str = "ConnectionError"


class LLMTimeoutError(LLMError):
    """Raised when an LLM request times out."""

    error_type: str = "Timeout"


class LLMContextOverflowError(LLMError):
    """Raised when the prompt exceeds LM Studio's configured context length."""

    error_type: str = "ContextOverflow"


class LLMServerError(LLMError):
    """Raised when LM Studio returns a 5xx or unexpected API status error."""

    error_type: str = "ServerError"


@dataclass(slots=True)
class ToolCallResult:
    """Normalized tool call returned by the model."""

    id: str
    name: str
    arguments_raw: str


@dataclass(slots=True)
class LLMResponse:
    """Normalized chat completion response returned by LMStudioClient."""

    model: str
    response_id: str | None
    content: str
    reasoning_content: str | None = None
    tool_calls: list[ToolCallResult] = field(default_factory=list)
    finish_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int | None = None
    latency_ms: float = 0.0
    raw_response: Any = None


def extract_inline_think(content: str) -> tuple[str | None, str]:
    """Split <think>...</think> blocks emitted by reasoning models from visible text.

    Args:
        content: Raw assistant content string.

    Returns:
        Tuple of (extracted_reasoning_or_None, cleaned_visible_content).
    """
    matches = _THINK_TAG_RE.findall(content)
    if not matches:
        return None, content
    reasoning = "\n\n".join(m.strip() for m in matches if m.strip()) or None
    cleaned = _THINK_TAG_RE.sub("", content).strip()
    return reasoning, cleaned


def _format_unavailable_help(base_url: str, detail: str) -> str:
    """Build a clear actionable message when LM Studio is down or unready."""
    return (
        f"Could not connect to LM Studio at {base_url} ({detail}).\n"
        "How to start LM Studio:\n"
        "  1. Open LM Studio and load a model that supports tool/function calling.\n"
        "  2. Go to the Developer / Local Server tab and click 'Start Server'.\n"
        f"  3. Confirm the server listens on {base_url} (or update LMSTUDIO_BASE_URL in .env).\n"
        "  4. Verify available models with: nightfall models"
    )


def _is_context_overflow(message: str) -> bool:
    """Detect common LM Studio / llama.cpp context overflow error strings."""
    lowered = message.lower()
    keywords = (
        "context length",
        "context window",
        "maximum context",
        "exceeds the available context",
        "n_ctx",
        "prompt is too long",
        "too many tokens",
    )
    return any(k in lowered for k in keywords)


class LMStudioClient:
    """Sequential OpenAI-compatible client targeting a local LM Studio server."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._client = OpenAI(
            base_url=config.base_url,
            api_key=config.api_key,
            timeout=config.timeout_seconds,
            max_retries=0,
        )
        self._resolved_model_id: str | None = config.model_id or None

    def list_models(self) -> list[str]:
        """List model IDs currently served by LM Studio via GET /v1/models.

        Returns:
            List of model identifier strings.

        Raises:
            LMStudioUnavailableError: If LM Studio cannot be reached.
        """
        try:
            models_page = self._client.models.list()
            return [m.id for m in models_page.data]
        except (APIConnectionError, APITimeoutError) as exc:
            raise LMStudioUnavailableError(
                _format_unavailable_help(self.config.base_url, str(exc))
            ) from exc
        except APIStatusError as exc:
            raise LLMServerError(f"LM Studio returned HTTP {exc.status_code}: {exc.message}") from exc

    def resolve_model_id(self) -> str:
        """Return the configured model ID, or auto-select the first loaded model.

        Returns:
            Active LM Studio model identifier.

        Raises:
            LMStudioUnavailableError: If LM Studio is unreachable or has no models loaded.
        """
        if self._resolved_model_id:
            return self._resolved_model_id

        models = self.list_models()
        if not models:
            raise LMStudioUnavailableError(
                f"LM Studio at {self.config.base_url} responded, but no model is loaded.\n"
                "Load a tool-calling model in LM Studio or set MODEL_ID in .env."
            )
        self._resolved_model_id = models[0]
        return self._resolved_model_id

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 512,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> LLMResponse:
        """Execute a single chat completion call against LM Studio.

        Args:
            messages: OpenAI-formatted list of messages (including optional system message).
            tools: Optional OpenAI function-calling tool schemas.
            tool_choice: Optional tool_choice parameter ("auto", "required", or specific tool).
            temperature: Sampling temperature.
            max_tokens: Maximum output tokens.
            model: Optional explicit model ID override.

        Returns:
            Normalized LLMResponse containing text, reasoning, tool calls, and token usage.

        Raises:
            LMStudioUnavailableError: Server unreachable.
            LLMTimeoutError: Request exceeded timeout.
            LLMContextOverflowError: Prompt exceeded model context window.
            LLMServerError: Unexpected API error.
        """
        target_model = model or self.resolve_model_id()

        kwargs: dict[str, Any] = {
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            if tool_choice is not None:
                kwargs["tool_choice"] = tool_choice
        if reasoning_effort is not None:
            kwargs["extra_body"] = {"reasoning_effort": reasoning_effort}

        attempts = self.config.max_retries + 1
        last_error: LLMError | None = None

        for attempt in range(attempts):
            started = time.perf_counter()
            try:
                raw = self._client.chat.completions.create(**kwargs)
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                return self._parse_response(raw, requested_model=target_model, latency_ms=elapsed_ms)
            except APITimeoutError as exc:
                last_error = LLMTimeoutError(
                    f"LM Studio timed out after {self.config.timeout_seconds}s: {exc}"
                )
            except APIConnectionError as exc:
                raise LMStudioUnavailableError(
                    _format_unavailable_help(self.config.base_url, str(exc))
                ) from exc
            except BadRequestError as exc:
                msg = str(exc)
                if _is_context_overflow(msg):
                    raise LLMContextOverflowError(f"Context length exceeded: {msg}") from exc
                raise LLMServerError(f"Bad request to LM Studio: {msg}") from exc
            except APIStatusError as exc:
                msg = str(exc)
                if _is_context_overflow(msg):
                    raise LLMContextOverflowError(f"Context length exceeded: {msg}") from exc
                last_error = LLMServerError(f"LM Studio API error ({exc.status_code}): {msg}")

            if attempt < attempts - 1:
                time.sleep(0.5)

        assert last_error is not None
        raise last_error

    @staticmethod
    def _parse_response(raw: Any, *, requested_model: str, latency_ms: float) -> LLMResponse:
        """Convert an OpenAI SDK ChatCompletion response into LLMResponse."""
        choice = raw.choices[0] if getattr(raw, "choices", None) else None
        message = choice.message if choice else None

        raw_content = (getattr(message, "content", None) or "") if message else ""
        model_reasoning = getattr(message, "reasoning_content", None) if message else None

        inline_reasoning, clean_content = extract_inline_think(raw_content)
        if model_reasoning and inline_reasoning:
            combined_reasoning = f"{model_reasoning.strip()}\n\n{inline_reasoning}"
        else:
            combined_reasoning = (
                model_reasoning.strip() if isinstance(model_reasoning, str) and model_reasoning.strip()
                else inline_reasoning
            )

        tool_calls: list[ToolCallResult] = []
        raw_tool_calls = getattr(message, "tool_calls", None) or []
        for idx, tc in enumerate(raw_tool_calls):
            fn = getattr(tc, "function", None)
            if fn is None:
                continue
            tool_calls.append(
                ToolCallResult(
                    id=getattr(tc, "id", None) or f"call_{idx}",
                    name=getattr(fn, "name", "") or "",
                    arguments_raw=getattr(fn, "arguments", "") or "{}",
                )
            )

        usage = getattr(raw, "usage", None)
        input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
        output_tokens = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
        total_tokens = int(getattr(usage, "total_tokens", 0) or (input_tokens + output_tokens)) if usage else 0

        reasoning_tokens: int | None = None
        if usage is not None:
            details = getattr(usage, "completion_tokens_details", None)
            if details is not None and getattr(details, "reasoning_tokens", None) is not None:
                reasoning_tokens = int(details.reasoning_tokens)

        return LLMResponse(
            model=getattr(raw, "model", None) or requested_model,
            response_id=getattr(raw, "id", None),
            content=clean_content,
            reasoning_content=combined_reasoning,
            tool_calls=tool_calls,
            finish_reason=getattr(choice, "finish_reason", None) if choice else None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            reasoning_tokens=reasoning_tokens,
            latency_ms=latency_ms,
            raw_response=raw,
        )
