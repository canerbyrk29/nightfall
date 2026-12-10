"""JSONL game log writer for local analysis and the static replay viewer."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class GameLogWriter:
    """Appends structured JSONL records for a single Nightfall match to `runs/<game_id>/game.jsonl`."""

    def __init__(self, path: Path, *, trace_id: str = "", org_url: str = "") -> None:
        self.path = path
        self.trace_id = trace_id
        self.org_url = org_url.strip().rstrip("/")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Start fresh for this game_id
        self.path.write_text("", encoding="utf-8")

    def set_trace_id(self, trace_id: str) -> None:
        """Update the Sentry trace ID recorded on subsequent log lines."""
        self.trace_id = trace_id

    def write(self, record: dict[str, Any]) -> None:
        """Append one JSON object line to the JSONL file."""
        payload = dict(record)
        payload.setdefault("timestamp", time.time())
        if self.trace_id and "trace_id" not in payload:
            payload["trace_id"] = self.trace_id
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
