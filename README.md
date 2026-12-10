# NIGHTFALL — Multi-Agent Vampire Deduction Traced with Sentry

> *"I made 6 AI agents play a vampire game. Sentry showed me who lied, where they broke, and why my game was secretly burning tokens."*

**Nightfall** is a hand-rolled, open-source Python multi-agent social deduction game (like Werewolf / Mafia, with vampires) played by 6 local AI agents running on **`qwen3.5-9b`** via **LM Studio**, and instrumented end-to-end with **Sentry Agent Tracing (`sentry-sdk` 3.x)** — without LangChain or any agent framework.

Every agent has **private reasoning** (what it actually thinks) and **public speech** (what it tells the village). Using manual `gen_ai` spans and Sentry **Conversations**, Sentry becomes a detective's X-ray of the game: revealing the exact moment a vampire decided to lie, which tool calls broke, how full-transcript memory snowballed input tokens **5.49× in two days**, and why raising `max_tokens` on a reasoning model unexpectedly inflated p95 latency by **+48.9%**.

---

## Demo & Replay Viewer

- **Static Replay Viewer (`viewer/`)**: Zero-secret HTML/CSS/JS app bundled with 4 real matches (`v2_s0004`, `v1_s0005`, `v1_s0003`, `v2_s0001`), featuring a **Detective Mode** toggle (public Village Square on the left, private reasoning + coven whispers + Sentry tool errors on the right), an input-token sparkline, and direct links to each game's Sentry trace and Conversation.
  - Deploy `viewer/` directly to **GitHub Pages** or **Netlify** (no build step, no secrets, no DSN).
  - Run locally:
    ```bash
    python -m http.server 8000 -d viewer
    # Open http://localhost:8000
    ```
- **Live Demo Link**: Push this repo to GitHub and enable **Settings → Pages → GitHub Actions** (`.github/workflows/pages.yml` is already included!), or drag-and-drop `viewer/` to Netlify Drop.
- **Demo Video**: `TODO: add short video link (Rich terminal -> Replay Viewer -> Sentry Trace/Conversations)`

![Nightfall Replay Viewer — Detective Mode](docs/screenshots/01_viewer_detective_v2_s0004.png)
![Sentry AI Spans — Input Token Snowball vs v2 Rolling Budget](docs/charts/input_tokens_vs_turn.png)
![Sentry Failed Tool Call SelfVote](docs/screenshots/11_sentry_failed_tool_selfvote_v1_s0005.png)

---

## Real Results: v1 (Naive) vs. v2 (Fixed) on Matched Seeds 1–5

All runs executed sequentially on local **`qwen3.5-9b`** (LM Studio, `temperature=0.7`, 6 players):

| Metric (Seeds 1–5) | v1 (Baseline) | v2 (Fixed) | Delta |
|---|---:|---:|---:|
| Avg input tokens / LLM call | 1,559.7 | **1,050.8** | **-32.6%** |
| Peak input tokens / LLM call | 3,385 *(Day 2)* | **1,440** *(Day 3!)* | **-57.5%** |
| Avg total tokens / game | 54,528 | **47,425** | **-13.0%** *(–30% to –42% on matched 1-day seeds)* |
| Free-text tool bypasses (`stop`, 0 tools) | 33.1% *(41/124)* | **0.0%** *(0/147)* | **-100%** |
| `accuse` tool usage | 0 | **8** | **0 → 8** |
| Tool error rate (`Tool Errors` widget) | 1.33% *(`SelfVote`)* | **0.00%** | **-100%** |
| Avg LLM latency / call | 12.3s | **10.7s** | **-13.5%** |
| p95 LLM latency / call | 18.8s | **28.1s** | **+48.9%** *(trade-off from raising `max_tokens` on a reasoning model)* |
| Unique Sentry Trace IDs / 5-game batch | 1 / 5 *(SDK scope bug)* | **5 / 5** | **Fixed** |

See [docs/FINDINGS.md](docs/FINDINGS.md) for the complete experiment journal and trace links, and [docs/charts/](docs/charts/) for generated comparison charts:

- `docs/charts/input_tokens_vs_turn.png`
- `docs/charts/tokens_and_latency_comparison.png`
- `docs/charts/tool_discipline_and_usage.png`
- `docs/charts/latency_by_role.png`

---

## Sentry Instrumentation Architecture (`sentry-sdk` 3.x)

Manual instrumentation following the official [Sentry Python SDK 3.x Agent Tracing docs](https://docs.sentry.io/platforms/python/agent-tracing/manual-instrumentation/):

- **Automatic `OpenAIIntegration` disabled** (`disabled_integrations=[OpenAIIntegration]`) so every LM Studio call creates exactly one manual `gen_ai.chat` span (no duplicates).
- **Per-game trace isolation** (`with sentry_sdk.isolation_scope() as scope: scope.set_new_propagation_context()`) so sequential batch games get distinct Trace IDs.
- **Span hierarchy**:
  ```text
  game Nightfall #<game_id>                    (op: game.run)
  ├── phase night_1                             (op: game.phase)
  │   ├── invoke_agent Vampire:Elias            (op: gen_ai.invoke_agent)
  │   │   ├── chat qwen3.5-9b                   (op: gen_ai.chat)
  │   │   └── execute_tool whisper_to_coven     (op: gen_ai.execute_tool)
  │   └── ...
  ├── phase day_1_discussion
  └── phase day_1_vote
  ```
- **Private vs. Public separation**: Agent `private_reasoning` and Qwen 3.5's `reasoning_content` map to `{"type": "reasoning"}` message parts; village speech maps to `{"type": "text"}`. Sentry Conversations renders them as collapsible thinking vs. visible replies.
- **Conversations**: `sentry_sdk.ai.set_conversation_id(f"game_{game_id}")` (configurable via `conversation_mode: game | player`).
- **Tool Errors**: Validation failures (`InvalidTarget`, `DeadTarget`, `SelfVote`, `MalformedArguments`, `WrongPhase`, `UnknownTool`) mark `execute_tool` spans with `status="error"` and low-cardinality `error.type`.

---

## Setup & Usage

### Prerequisites
- **Python 3.11+**
- **LM Studio** running its Local Server with a tool-calling model loaded (tested with `qwen3.5-9b`)
- A **Sentry** project (Python platform) and its DSN

### Install
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Edit `.env` (gitignored — never commit secrets):
```env
SENTRY_DSN=https://<key>@<org>.ingest.sentry.io/<project>
SENTRY_ENVIRONMENT=local
SENTRY_ORG_URL=https://<your-org>.sentry.io
LMSTUDIO_BASE_URL=http://localhost:1234/v1
MODEL_ID=qwen3.5-9b
```

### Commands
```powershell
# 1. Verify LM Studio server & loaded models
.\.venv\Scripts\nightfall.exe models
.\.venv\Scripts\nightfall.exe smoke-llm

# 2. Verify Sentry Agent Tracing smoke trace
.\.venv\Scripts\nightfall.exe smoke-sentry

# 3. Play one full game in the Rich terminal UI (with Detective Mode)
.\.venv\Scripts\nightfall.exe play --profile v1 --seed 42 --detective
.\.venv\Scripts\nightfall.exe play --profile v2 --seed 42 --detective

# 4. Run a reproducible batch across seeds
.\.venv\Scripts\python.exe scripts\run_batch.py --profile v1 --games 5 --seed-start 1
.\.venv\Scripts\python.exe scripts\run_batch.py --profile v2 --games 5 --seed-start 1

# 5. Analyze local JSONL runs and regenerate PNG comparison charts
.\.venv\Scripts\python.exe scripts\analyze_runs.py runs/ --compare v1 v2

# 6. Run the full offline test suite (no LM Studio or Sentry network required)
.\.venv\Scripts\pytest.exe -v
```

---

## Project Structure

```text
├── config/                  # default.yaml (rules/budgets) & personas.yaml (6+ fixed personas)
├── src/nightfall/
│   ├── telemetry/           # sentry_setup.py, spans.py, messages.py (SDK 3.x manual gen_ai)
│   ├── llm/                 # client.py (LM Studio wrapper), tokens.py (context guard estimator)
│   ├── game/                # roles.py, events.py (strict isolation), state.py, rules.py, engine.py
│   ├── agents/              # prompts.py, memory_v1.py, memory_v2.py, player.py
│   ├── tools/               # schemas.py, models.py (Pydantic), executor.py (error.type codes)
│   ├── logging/             # game_log.py (JSONL writer)
│   ├── ui.py                # Rich terminal game UI + Detective Mode
│   ├── batch.py             # Sequential multi-seed batch runner
│   └── cli.py               # `nightfall` CLI
├── scripts/                 # run_batch.py & analyze_runs.py (charts)
├── viewer/                  # Static zero-secret HTML/CSS/JS Replay Viewer + bundled games
├── tests/                   # 23 unit & scripted end-to-end tests
└── docs/                    # FINDINGS.md, SCREENSHOTS.md, POST_DRAFT.md, charts/
```

## License

MIT — see [LICENSE](LICENSE).
