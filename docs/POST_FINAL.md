---
title: "I Made 6 AI Agents Play a Vampire Game. Sentry Showed Me Who Lied, Where They Broke, and Why It Burned Tokens."
published: true
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

> **TL;DR** — Six local agents (`qwen3.5-9b` via LM Studio) played a vampire social-deduction game, fully traced with Sentry Agent Tracing. The traces exposed a 5.49× input-token snowball, a third of LLM calls silently skipping tools, and a villager voting for himself. Fixing them cut average input tokens by 32.6% and tool errors to zero — and showed me that raising `max_tokens` on a thinking model made p95 latency worse (+48.9%).

## What I Built

**Nightfall** is a multi-agent social deduction game (like Werewolf / Mafia, with vampires) played by **6 local AI agents** running on an open-weight model (**`qwen3.5-9b`**) served via **LM Studio** — built with a **100% hand-rolled Python harness** (no LangChain, no agent framework).

Each player has a fixed persona (Mara the herbalist, Elias the old priest, Ines the midwife, Tomas the blacksmith, Lucia the innkeeper, Viktor the hunter) and a randomly assigned secret role per seed: **2 Vampires, 1 Seer, 1 Doctor, and 2 Villagers**. Strict information isolation is enforced in Python so no agent ever receives another player's secret role, coven whispers, or private thoughts.

On every turn, each agent produces **private reasoning** (what it really thinks) and **public speech / actions** (what it tells the village). Because the harness is hand-rolled on a local model, every failure in the traces is either my code's fault or the model's fault — and **Sentry Agent Tracing** turns into a detective's X-ray of the entire village.

## Demo

- **Interactive Replay Viewer (Working Static Demo)**: https://canerbyrk29.github.io/nightfall/
  - Replay 4 real matches (`v2_s0004`, `v1_s0005`, `v1_s0003`, `v2_s0001`) right in your browser, toggle **Detective Mode** to reveal each agent's private thoughts side-by-side with what they said publicly, inspect the live input-token sparkline, and step through every phase.
  - *Note: the "Open in Sentry" links in the viewer point to my private Sentry org, so they require access. The screenshots below show the same traces.*

![Nightfall 30-Second Visual Walkthrough](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/demo_walkthrough.gif)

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
1. **No duplicate LLM spans**: Because I use the `openai` Python client pointed at LM Studio's OpenAI-compatible local server (configured via `LMSTUDIO_BASE_URL` in `.env` / `config/default.yaml` — `http://localhost:5529/v1` in my local setup), I explicitly passed `disabled_integrations=[OpenAIIntegration]` so each completion creates exactly one manual `gen_ai.chat` span.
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

### Catching a Vampire Lie in the Traces

One of the cleanest moments showing *what an agent thought vs. what it said* comes from **`v2_s0004` (`day_3_discussion`, Round 2)** — the final day of a 3-day match where **`Vampire:Tomas`** was the last surviving vampire after biting `Doctor:Mara` the night before and used `accuse` to frame `Villager:Elias`:

**Private reasoning (`reasoning` part, verbatim):**

> *"Viktor's dead so I'm alone. Need to deflect onto Elias or Ines without raising red flags. Elias cut off mid-sentence about "hiding someone" - perfect target. Keep playing villager act, don't defend my own role since Mara died anyway from my bite."*

**Public accusation (`text` part, verbatim):**

> *"He cut his speech off mid-sentence about "hiding someone"—that's too convenient. And he defended Viktor on Day 2 when Tomas voted against him! The doctor's death proves vampires are hunting now, and I need clarity: who among us is truly hiding something? Vote Elias first while we still have time."*

In the same tool call, Tomas privately notes that Mara died from his own bite and publicly uses her death to frame Elias — and the village voted Elias out 2–1, handing Tomas the win. In Sentry, this shows up directly inside `Vampire:Tomas`'s `gen_ai.chat` span (split into `reasoning` vs. `text` parts in `gen_ai.output.messages`) and as a collapsible `Thinking...` block above the visible reply in **Explore → Agents → Conversations**.

### 1. Performance (Latency, Tokens, Cost)
Because `qwen3.5-9b` runs locally on LM Studio, API spend is **$0** — **wall-clock latency and token burn are the real bill**.
- Across the 5 v1 games: **124 LLM calls**, **272,639 total tokens** (**54,528 tokens/game**), averaging **12.3s per LLM call** (p95 **18.8s**) and **305.6s (~5 min) per game**.
- Sentry's `gen_ai.usage.reasoning.output_tokens` revealed something I hadn't expected: **56,416 of 79,240 output tokens (71.2%) were internal reasoning tokens** (`avg 455.0 reasoning tokens/call`).

### 2. What Went Wrong in v1 (Proven by Traces)
1. **Input Token Snowball (5.49× growth by Night 2)**: In `v1_s0003` (the only 2-day v1 match), input tokens grew from **617** on Call #1 to **3,385** on Night 2, burning **80,713 tokens** in a single game because `memory_v1.py` replayed every verbose speech and previous thought on every turn.
2. **33.1% Free-Text Tool Bypass (`41 / 124` LLM calls)**: Giving the model a `THOUGHTS:`/`SAY:` fallback caused **38 of 52 Day Discussion LLM calls (73.1%)** — and 41 of 124 LLM calls overall — to skip tools completely (`finish_reason="stop"`, 0 tool calls). The `accuse` tool was called **0 times** across all 5 v1 games.
3. **Hidden `finish_reason="length"` Token Burn (`8 / 124` LLM calls = 6.5%)**: Eight times, `qwen3.5-9b` hit `max_tokens=1024` mid-`<think>` without emitting a tool call, wasting **20,921 tokens** and **153.8 seconds (~10.1% of total batch wall-clock time)** on empty retries.
4. **A Real Broken Tool Call (`SelfVote`) Cascading Into a 35.7s Failure (`v1_s0005`)**: On Day 1 Vote, `Villager:Tomas` spent 719 reasoning tokens (16.9s) and called `vote({"target": "Tomas"})` — voting to eliminate himself! Sentry flagged `error.type: SelfVote` on the `execute_tool vote` span. On retry, Tomas spent **1,002 reasoning tokens** (18.8s), hit `finish_reason="length"` at 1,024 output tokens, and fell back to `abstain` — burning **5,867 tokens and 35.7s** on one turn.
5. **A Harness Instrumentation Bug Caught by Sentry (Shared Batch Trace ID)**: In my harness, all 5 sequential v1 batch games ended up under a single trace ID (`18091c052de34bd091fadb715572e987`) even though they had 5 separate conversations (`game_v1_s0001`..`game_v1_s0005`). Starting a fresh propagation context per game (`isolation_scope()` + `set_new_propagation_context()`) gave each game its own trace.
6. **Honest Negative Result**: Automated keyword leak checks found **0%** explicit `THOUGHTS:` or `"as a vampire"` role leaks into public speech across both v1 and v2 (though manual reading of `v2_s0003` did catch one subtle in-character slip where `Vampire:Mara` accidentally said *"the two of us struck together last night"*).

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
| Avg total tokens / game | 54,528 | **47,425** | **-13.0%** *(–14.2% to –42.1% on matched 1-day seeds 1, 2, 5)* |
| Free-text tool bypasses *(per LLM call)* | 33.1% *(41 / 124 LLM calls)* | **0.0%** *(0 / 147 LLM calls)* | **-100%** |
| `accuse` tool calls | 0 | **8** | **0 → 8** |
| Tool error rate *(per tool call)* | 1.33% *(1 / 75 tool calls — `SelfVote`)* | **0.00%** *(0 / 137 tool calls)* | **-100%** |
| Avg LLM latency / call | 12,320 ms | **10,662 ms** | **-13.5%** |
| p95 LLM latency / call | 18,847 ms | **28,070 ms** | **+48.9%** *(see below!)* |
| Unique Sentry Trace IDs / 5 games | 1 / 5 | **5 / 5** | **Fixed** |

**What worked dramatically**: Even in **`v2_s0004`**, a thrilling **3-day, 61-call epic** where Doctor Mara saved the village two nights in a row and the village hunted down Vampire Viktor on Day 2, input tokens never exceeded **1,421** (1,254 on Call #61). Free-text tool bypasses dropped from **33.1% to 0%**, `accuse` came alive (**0 → 8**), tool errors dropped to **0 / 137 tool calls**, and average latency improved **-13.5%**.

**The surprising lesson only traces could prove**: Raising `max_tokens` from `1024` to `1536` did **not** stop `finish_reason="length"` truncations (`8 / 124 = 6.5%` → `10 / 147 = 6.8%`), and instead **pushed p95 latency up +48.9% (18.8s → 28.1s)**! On a reasoning-tuned model (`qwen3.5-9b`, where **79.1%** of v2 output tokens — `65,338 / 82,653` — were still `reasoning_tokens`), an agent caught in a tough vote spiral simply fills whatever `max_tokens` ceiling you give it with `<think>` tokens. Prompting *"keep thinking to 3 short sentences"* helped the average case, but **bounding tail latency requires a provider-level thinking budget (`reasoning_effort` or disabling thinking on simple tool turns)** rather than a higher `max_tokens` cap.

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

- **Conversations (`Explore → Agents → Conversations`)**: Every full match replays as a single multi-agent conversation (e.g., `game_v2_s0004`, `game_v1_s0005`, `game_v1_s0003`, plus early seed-42 calibration run `game_v1_s42`) showing agent handoffs across `Vampire`, `Seer`, `Doctor`, and `Villager`, with collapsible internal `Thinking...` separated cleanly from visible output:
  ![Sentry Conversation with Expanded Vampire Thinking](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/10_sentry_conversation_reasoning_v2_s0004.png)
- **Broken Tool Calls (`Tool Errors`)**: Caught a genuine `SelfVote` error in `v1_s0005` (`Villager:Tomas` voting for himself), traced the retry (`"Oh, I made a mistake..."`) truncating at 1,024 output tokens after 35.7s total, and dropped tool errors to **0 / 137 tool calls** in v2:
  ![Sentry Failed Tool Call SelfVote Span Detail](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/11_sentry_failed_tool_selfvote_v1_s0005.png)
  ![Replay Viewer SelfVote Card](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/03_viewer_selfvote_v1_s0005.png)
- **Wasted Tokens**: Uncovered two distinct forms of token waste — a **5.49× input token snowball** (cut **-57.5% peak / -32.6% avg** via rolling memory) and **71.2%–79.1% reasoning-token overhead** causing `finish_reason="length"` truncations on local thinking models.
