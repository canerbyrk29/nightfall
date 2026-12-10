---
title: "I Made 6 AI Agents Play a Vampire Game. Sentry Showed Me Who Lied, Where They Broke, and Why It Burned Tokens."
published: false
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

**Nightfall** is a multi-agent social deduction game (like Werewolf / Mafia, with vampires) played by **6 local AI agents** running on an open-weight model (**`qwen3.5-9b`**) served via **LM Studio** — built with a **100% hand-rolled Python harness** (no LangChain, no agent framework).

Each player has a fixed persona (Mara the herbalist, Elias the old priest, Ines the midwife, Tomas the blacksmith, Lucia the innkeeper, Viktor the hunter) and a randomly assigned secret role per seed: **2 Vampires, 1 Seer, 1 Doctor, and 2 Villagers**. Strict information isolation is enforced in Python so no agent ever receives another player's secret role, coven whispers, or private thoughts.

On every turn, each agent produces **private reasoning** (what it really thinks) and **public speech / actions** (what it tells the village). Because the harness is hand-rolled on a local model, every failure in the traces is either my code's fault or the model's fault — and **Sentry Agent Tracing** turns into a detective's X-ray of the entire village.

## Demo

- **Interactive Replay Viewer (Working Static Demo)**: https://canerbyrk29.github.io/nightfall/
  - Replay 4 real matches (`v2_s0004`, `v1_s0005`, `v1_s0003`, `v2_s0001`) right in your browser, toggle **Detective Mode** to reveal each agent's private thoughts side-by-side with what they said publicly, inspect the live input-token sparkline, and jump straight into each match's Sentry Trace or Conversation.

## Code

- **GitHub Repository**: https://github.com/canerbyrk29/nightfall

## How I Traced My Agent with Sentry

I instrumented Nightfall manually using **`sentry-sdk==3.0.2`** following Sentry's Python SDK 3.x manual instrumentation spec:

```python
sentry_sdk.init(
    dsn=cfg.telemetry.dsn,
    traces_sample_rate=1.0,
    environment=cfg.telemetry.environment,
    release=f"nightfall@{__version__}",
    data_collection={"gen_ai": {"inputs": True, "outputs": True}},
    disabled_integrations=[OpenAIIntegration],  # prevent duplicate model spans
)
```

Key design choices:
1. **No duplicate LLM spans**: Because I use the `openai` Python client pointed at LM Studio (`http://localhost:5529/v1`), I explicitly passed `disabled_integrations=[OpenAIIntegration]` so each completion creates exactly one manual `gen_ai.chat` span.
2. **Clean span hierarchy with sibling `chat` and `execute_tool` spans**:
   ```text
   game Nightfall #<game_id>              (op: game.run)
   ├── phase night_1                      (op: game.phase)
   │   ├── invoke_agent Vampire:Elias     (op: gen_ai.invoke_agent)
   │   │   ├── chat qwen3.5-9b            (op: gen_ai.chat)
   │   │   └── execute_tool whisper_to_coven (op: gen_ai.execute_tool)
   ├── phase day_1_discussion
   └── phase day_1_vote
   ```
   Ending the `gen_ai.chat` span before executing the requested tool keeps LLM latency separate from tool execution latency, and propagating `gen_ai.agent.name` (`"{Role}:{Name}"`, e.g. `"Vampire:Elias"`) and `gen_ai.pipeline.name="nightfall"` onto child spans attributes every token and error per agent in Sentry's **AI Agents** dashboard.
3. **Separating lies from thoughts (`reasoning` vs. `text` parts)**: Both `qwen3.5-9b`'s native `reasoning_content` and the agent's `private_reasoning` argument are recorded as `{"type": "reasoning"}` parts inside `gen_ai.output.messages`, while public speech is recorded as `{"type": "text"}`. Sentry's **Conversations** view renders internal reasoning as a collapsible row right above what the agent said out loud!
4. **Conversations & Tags**: Each game calls `sentry_sdk.ai.set_conversation_id(f"game_{game_id}")` and tags `game.id`, `game.seed`, `agent.profile` (`v1` vs. `v2`), and `model.id` so v1 and v2 can be compared side by side.
5. **Low-cardinality Tool Errors**: Invalid tool calls (dead targets, self-votes, unknown players, malformed JSON, wrong phase) set `span.status = "error"`, `error.type` (`SelfVote`, `DeadTarget`, `InvalidTarget`, `MalformedArguments`, `WrongPhase`, `UnknownTool`), and `sentry.status.message` to feed Sentry's **Tool Errors** widget.

## What the Traces Showed

I built a realistic first-pass **v1** harness (full visible transcript resent every turn, generic prompts, `THOUGHTS:`/`SAY:` free-text regex fallback alongside `tool_choice="auto"`, simple fixed retry), ran **5 sequential games on seeds 1–5** (`v1_s0001`–`v1_s0005`, 124 LLM calls, 272,639 tokens), and examined the real traces in Sentry before writing a single line of **v2**.

### 1. Performance (Latency, Tokens, Cost)
Because `qwen3.5-9b` runs locally on LM Studio, API spend is **\$0** — **wall-clock latency and token burn are the real bill**.
- Across the 5 v1 games: **124 LLM calls**, **272,639 total tokens** (**54,528 tokens/game**), averaging **12.3s per LLM call** (p95 **18.8s**) and **305.6s (~5 min) per game**.
- Sentry's `gen_ai.usage.reasoning.output_tokens` revealed something I hadn't expected: **56,416 of 79,240 output tokens (71.2%) were internal reasoning tokens** (`avg 455 reasoning tokens/call`).

### 2. What Went Wrong in v1 (Proven by Traces)
1. **Input Token Snowball (5.49× growth by Night 2)**: In `v1_s0003` (the only 2-day v1 match), input tokens grew from **617** on Call #1 to **3,385** on Night 2, burning **80,713 tokens** in a single game because `memory_v1.py` replayed every verbose speech and previous thought on every turn.
2. **33.1% Free-Text Tool Bypass (`41 / 124` calls)**: Giving the model a `THOUGHTS:`/`SAY:` fallback caused **~79% of Day Discussion turns** to skip tools completely (`finish_reason="stop"`, 0 tool calls). The `accuse` tool was called **0 times** across all 5 v1 games.
3. **Hidden `finish_reason="length"` Token Burn (`8 / 124` calls = 6.5%)**: Eight times, `qwen3.5-9b` hit `max_tokens=1024` mid-`<think>` without emitting a tool call, wasting **20,921 tokens** and **153.8 seconds (~10% of total runtime)** on empty retries.
4. **A Real Broken Tool Call (`SelfVote`) Cascading Into a 35.7s Failure (`v1_s0005`)**: On Day 1 Vote, `Villager:Tomas` spent 719 reasoning tokens and called `vote({"target": "Tomas"})` — voting to eliminate himself! Sentry flagged `error.type: SelfVote`. On retry, Tomas spent **1,002 reasoning tokens**, hit `finish_reason="length"` at 1,024 tokens, and fell back to `abstain` — burning **5,867 tokens and 35.7s** on one turn.
5. **A Harness Instrumentation Bug Caught by Sentry (Shared Batch Trace ID)**: All 5 sequential v1 batch games created 5 distinct Sentry Conversations (`game_v1_s0001`..`game_v1_s0005`), yet all 5 shared **one single Trace ID** (`18091c052de34bd091fadb715572e987`) because SDK 3.x reuses the active isolation scope's propagation context across sequential root spans in one process.
6. **Honest Negative Result**: Explicit role/thought leakage into public speech was **0%** — Qwen 3.5's native thinking channel kept `"as a vampire"` meta-thoughts out of public `SAY:` lines even in v1.

### 3. How I Fixed It in v2 — and the Surprising Trade-Off Traces Revealed

Every v2 change was tied directly to a v1 trace finding:
- **Rolling compact memory + `1,400`-token context guard (`memory_v2.py`)**: Replaced the full transcript with concise key events (dawn deaths, vote tallies), own role secrets, a sliding Day dialogue window, and a hard token budget trimmer.
- **Strict tool-only output (`tool_choice="required"`)**: Removed the `THOUGHTS:`/`SAY:` escape hatch so `private_reasoning` and `public_message` are always validated tool arguments.
- **Explicit valid-target lists + structured self-correction feedback** (`max_steps_per_turn=3`) and role-specific tactical prompts.
- **Fresh trace per game**: Wrapped `GameEngine.run_game()` in `with sentry_sdk.isolation_scope() as scope: scope.set_new_propagation_context()`.
- **Output ceiling bump (`1024 → 1536`)** + concise reasoning instructions.

Then I re-ran **v2 on the exact same seeds 1–5** (`v2_s0001`–`v2_s0005`):

| Metric (Matched Seeds 1–5) | v1 (Baseline) | v2 (Fixed) | Delta |
|---|---:|---:|---:|
| Avg input tokens / LLM call | 1,559.7 | **1,050.8** | **-32.6%** |
| Peak input tokens / LLM call | 3,385 *(Day 2)* | **1,440** *(Day 3!)* | **-57.5%** |
| Avg total tokens / game | 54,528 | **47,425** | **-13.0%** *(–30% to –42% on matched 1-day seeds)* |
| Free-text tool bypasses | 33.1% *(41/124)* | **0.0%** *(0/147)* | **-100%** |
| `accuse` tool calls | 0 | **8** | **0 → 8** |
| Tool error rate | 1.33% *(`SelfVote`)* | **0.00%** | **-100%** |
| Avg LLM latency / call | 12,320 ms | **10,662 ms** | **-13.5%** |
| p95 LLM latency / call | 18,847 ms | **28,070 ms** | **+48.9%** *(see below!)* |
| Unique Sentry Trace IDs / 5 games | 1 / 5 | **5 / 5** | **Fixed** |

**What worked dramatically**: Even in **`v2_s0004`**, a thrilling **3-day, 61-call epic** where Doctor Mara saved the village two nights in a row and the village hunted down Vampire Viktor on Day 2, input tokens never exceeded **1,421** (1,254 on Call #61). Free-text tool bypasses dropped from **33.1% to 0%**, `accuse` came alive (**0 → 8**), tool errors dropped to **0**, and average latency improved **-13.5%**.

**The surprising lesson only traces could prove**: Raising `max_tokens` from `1024` to `1536` did **not** stop `finish_reason="length"` truncations (6.5% → 6.8%), and instead **pushed p95 latency up +48.9% (18.8s → 28.1s)**! On a reasoning-tuned model (`qwen3.5-9b`, where **79.1%** of v2 output tokens were still `reasoning_tokens`), an agent caught in a tough vote spiral simply fills whatever `max_tokens` ceiling you give it with `<think>` tokens. Prompting *"keep thinking to 3 short sentences"* helped the average case, but **bounding tail latency requires a provider-level thinking budget (`reasoning_effort` or disabling thinking on simple tool turns)** rather than a higher `max_tokens` cap.

## Traces and Screenshots

### 1. Replay Viewer — Detective Mode (`v2_s0004`)
![Nightfall Replay Viewer in Detective Mode](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/01_viewer_detective_v2_s0004.png)
![Public Village Speech vs Private Vampire Mind](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/02_viewer_public_vs_private.png)

### 2. Sentry AI Agents Overview (`caner-bayrak/nightfall`)
![Sentry AI Agents Overview](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/04_sentry_agents_overview.png)

### 3. Sentry LLM Calls & Model Performance (`qwen3.5-9b`)
![Sentry LLM Calls for qwen3.5-9b](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/05_sentry_models_llm_calls.png)

### 4. Sentry Tool Calls Breakdown (All 7 Tools)
![Sentry Tool Calls Breakdown](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/06_sentry_tools_breakdown.png)

### 5. Full 3-Day Game Trace Waterfall (`v2_s0004`, 241 Spans)
![Sentry 3-Day Trace Waterfall](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/07_sentry_trace_waterfall_v2_s0004.png)

### 6. AI Spans — v1 Token Snowball (`3.3K`) vs. v2 Flat Rolling Budget (`~1.4K`)
![Sentry AI Spans v1 Token Snowball](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/08_sentry_spans_v1_snowball.png)
![Sentry AI Spans v2 Flat Budget](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/09_sentry_spans_v2_flat_budget.png)
![Input Tokens vs Turn Chart](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/charts/input_tokens_vs_turn.png)
![Tokens and Latency Comparison](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/charts/tokens_and_latency_comparison.png)
![Tool Discipline and Usage](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/charts/tool_discipline_and_usage.png)

## Bonus

- **Conversations (`Explore → Agents → Conversations`)**: Every full match replays as a single multi-agent conversation (e.g. `game_v2_s0004`, `game_v1_s42`, `game_v1_s0005`) showing agent handoffs across `Vampire`, `Seer`, `Doctor`, and `Villager`, with collapsible internal `Thinking...` separated cleanly from visible output:
  ![Sentry Conversation with Expanded Vampire Thinking](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/10_sentry_conversation_reasoning_v2_s0004.png)
- **Broken Tool Calls (`Tool Errors`)**: Caught a genuine `SelfVote` error in `v1_s0005` (`Villager:Tomas` voting for himself), traced the retry (`"Oh, I made a mistake..."`) truncating at 1,024 tokens after 35.7s total, and dropped tool errors to **0 / 137** in v2:
  ![Sentry Failed Tool Call SelfVote Span Detail](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/11_sentry_failed_tool_selfvote_v1_s0005.png)
  ![Replay Viewer SelfVote Card](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/03_viewer_selfvote_v1_s0005.png)
- **Wasted Tokens**: Uncovered two distinct forms of token waste — a **5.49× input token snowball** (cut **-57.5% peak / -32.6% avg** via rolling memory) and **71–79% reasoning-token overhead** causing `finish_reason="length"` truncations on local thinking models.
