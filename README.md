# NIGHTFALL — Multi-Agent Vampire Deduction Traced with Sentry

**Six local AI agents (`qwen3.5-9b` via LM Studio). Two hidden vampires. Zero frameworks. Every lie, broken tool call, and wasted token traced with Sentry Python SDK 3.x.**

[**Live Interactive Demo**](https://canerbyrk29.github.io/nightfall/) · [**DEV.to Challenge Post**](https://dev.to/canerbyrk29/i-made-6-ai-agents-play-a-vampire-game-sentry-showed-me-who-lied-where-they-broke-and-why-it-5f69) · [**Full Experiment Journal (`docs/FINDINGS.md`)**](docs/FINDINGS.md)

![Nightfall 5-Slide Demo Walkthrough](docs/nightfall_demo.gif)

---

## What This Project Shows (3-Act Tracing Story)

Built for the **DEV × Sentry Agent Tracing Challenge**, Nightfall runs the **same open-weight model (`qwen3.5-9b`)** on the **same 5 seeds (`1–5`)** across three harness generations so every change is measured directly in Sentry:

- **Act 1 (`v1` Naive)** — Traces caught a **5.49× input-token snowball**, **33.1% silent free-text tool skips**, a real **`SelfVote` tool error** (35.7s cascade), **71.2% `<think>` token burn**, and a shared batch Trace ID bug.
- **Act 2 (`v2` Memory + Tools)** — Rolling compact memory (`1,400`-token budget) and `tool_choice="required"` cut input tokens **-32.6%** and tool errors to **0**, **but** raising `max_tokens` (`1024 → 1536`) accidentally pushed **p95 latency +48.9% worse** (`18.8s → 28.1s`).
- **Act 3 (`v3` Adaptive Reasoning)** — Restoring `max_tokens=1024` and routing `reasoning_effort` per turn (`low` on social turns, `none` on action/vote turns + automatic retry downgrade) cut **avg latency -43.8%**, **game duration -37.9%**, **total tokens/game -31.0%**, and **fallbacks to 0** (8/8 retries rescued in `1.85s–2.85s`).

### Benchmark Results (Matched Seeds 1–5, `qwen3.5-9b`)

| Metric | v1 (Baseline) | v2 (Memory + Tools) | v3 (Adaptive Reasoning) | v3 vs. v1 |
|---|---:|---:|---:|---:|
| Avg input tokens / LLM call | 1,559.7 | 1,050.8 | **1,026.3** | **-34.2%** |
| Peak input tokens / LLM call | 3,385 *(Day 2)* | 1,440 *(Day 3)* | **1,445** *(Day 2)* | **-57.3%** |
| Avg reasoning tokens / LLM call | 455.0 | 444.5 | **238.2** | **-47.6%** |
| **Avg total tokens / game** | 54,528 | 47,425 | **37,626** | **-31.0%** |
| Free-text tool bypasses *(LLM calls)* | 33.1% *(41/124)* | 0.0% *(0/147)* | **0.0%** *(0/137)* | **-100%** |
| Tool error rate *(tool calls)* | 1.33% *(`SelfVote`)* | 0.00% *(0/137)* | **0.00%** *(0/129)* | **-100%** |
| **Turn fallbacks** | 1 | 2 | **0** | **-100%** |
| **Avg LLM latency / call** | 12.3s | 10.7s | **6.9s** | **-43.8%** |
| **p95 LLM latency / call** | 18.8s | 28.1s *(+48.9%)* | **19.1s** *(-32.1% vs. v2)* | Recovered |
| **Avg game duration** | 305.6s | 313.5s | **189.7s** | **-37.9%** |

> **Inside `v3`**: `reasoning_effort="none"` (`n=65`) averaged **2.0s** (`2.7s` p95, **0.0% truncations**) vs. `reasoning_effort="low"` (`n=72`) at **11.3s** (`19.4s` p95, **11.1% truncations**) — a **5.6× speedup**.

---

## Judge Map: Where to Look in the Code

| What to inspect | File | Why it matters |
|---|---|---|
| **Sentry SDK 3.x init & isolation** | [`src/nightfall/telemetry/sentry_setup.py`](src/nightfall/telemetry/sentry_setup.py) | `disabled_integrations=[OpenAIIntegration]`, `data_collection`, `set_conversation_id()` |
| **Manual `gen_ai` spans** | [`src/nightfall/telemetry/spans.py`](src/nightfall/telemetry/spans.py) | `invoke_agent`, sibling `chat` & `execute_tool`, `nightfall.reasoning_effort`, low-cardinality `error.type` |
| **`reasoning` vs. `text` mapping** | [`src/nightfall/telemetry/messages.py`](src/nightfall/telemetry/messages.py) | Separates private thoughts from public speech for Sentry Conversations |
| **v1 vs. v2 vs. v3 agent loop** | [`src/nightfall/agents/player.py`](src/nightfall/agents/player.py) | `select_reasoning_effort_v3()`, retry downgrade, structured error feedback |
| **Rolling memory & context guard** | [`src/nightfall/agents/memory_v2.py`](src/nightfall/agents/memory_v2.py) | Caps input tokens around `1,400` across multi-day games |
| **Tool validation & error codes** | [`src/nightfall/tools/executor.py`](src/nightfall/tools/executor.py) | Pydantic validation emitting `SelfVote`, `DeadTarget`, `InvalidTarget`, etc. |
| **Zero-secret Replay Viewer** | [`viewer/`](viewer/) | Static HTML/JS app deployed at https://canerbyrk29.github.io/nightfall/ |
| **Offline test suite (24 tests)** | [`tests/`](tests/) | Proves zero information leakage, rules, tool errors, telemetry JSON, and `v3` routing |

### Span Hierarchy Sent to Sentry

```text
game Nightfall #<game_id>                (op: game.run)
├── phase night_1                        (op: game.phase)
│   ├── invoke_agent Vampire:Tomas       (op: gen_ai.invoke_agent)
│   │   ├── chat qwen3.5-9b              (op: gen_ai.chat)
│   │   └── execute_tool whisper_to_coven (op: gen_ai.execute_tool)
├── phase day_1_discussion
└── phase day_1_vote
```

---

## Quickstart

**Prerequisites**: Python 3.11+, [LM Studio](https://lmstudio.ai/) serving a tool-calling model (tested with `qwen3.5-9b`), and a Sentry Python DSN.

```powershell
# 1. Install
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env   # add SENTRY_DSN, LMSTUDIO_BASE_URL, MODEL_ID

# 2. Run offline tests (no LM Studio or Sentry needed — 24 tests)
.\.venv\Scripts\pytest.exe -q

# 3. Play one match with Detective Mode in the terminal
.\.venv\Scripts\nightfall.exe play --profile v3 --seed 4 --detective

# 4. Run a reproducible batch and regenerate 3-way charts
.\.venv\Scripts\python.exe scripts\run_batch.py --profile v3 --games 5 --seed-start 1
.\.venv\Scripts\python.exe scripts\analyze_runs.py runs/ --compare v1 v2 v3

# 5. Open the Replay Viewer locally
python -m http.server 8000 -d viewer
```

## License

MIT — see [LICENSE](LICENSE).
