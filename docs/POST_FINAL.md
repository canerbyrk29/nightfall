---
title: "I Made 6 AI Agents Play a Vampire Game. Sentry Showed Me Who Lied, Where They Broke, and Why It Burned Tokens."
published: true
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

> **TL;DR** — Six local agents (`qwen3.5-9b` via LM Studio) played a vampire social-deduction game across 3 harness generations (`v1 → v2 → v3`), fully traced with Sentry Agent Tracing. **v1** traces exposed a 5.49× input-token snowball, 33.1% free-text tool bypasses, and a villager voting for himself (`SelfVote`); **v2** fixed input tokens (-32.6%) and tool errors (0%) but accidentally pushed p95 latency **+48.9% worse** (`18.8s → 28.1s`) by raising `max_tokens` on a thinking model; **v3** closed the loop with adaptive `reasoning_effort`, cutting avg latency **-43.8%** (`12.3s → 6.9s`), game duration **-37.9%**, total tokens/game **-31.0%**, and fallbacks to **0** (8-for-8 ~2s retry rescues).

## What I Built

**Nightfall** is a multi-agent social deduction game (like Werewolf / Mafia, with vampires) played by **6 local AI agents** running on an open-weight model (**`qwen3.5-9b`**) served via **LM Studio** — built with a **100% hand-rolled Python harness** (no LangChain, no agent framework).

Each player has a fixed persona (Mara the herbalist, Elias the old priest, Ines the midwife, Tomas the blacksmith, Lucia the innkeeper, Viktor the hunter) and a randomly assigned secret role per seed: **2 Vampires, 1 Seer, 1 Doctor, and 2 Villagers**. Strict information isolation is enforced in Python so no agent ever receives another player's secret role, coven whispers, or private thoughts.

On every turn, each agent produces **private reasoning** (what it really thinks) and **public speech / actions** (what it tells the village). Because the harness is hand-rolled on a local model, every failure in the traces is either my code's fault or the model's fault — and **Sentry Agent Tracing** turns into a detective's X-ray of the entire village.

## Demo

- **Interactive Replay Viewer (Working Static Demo)**: https://canerbyrk29.github.io/nightfall/
  - Replay **5 real matches** right in your browser — including matched Seed 4 runs **`v2_s0004`** (28.1s fallback) vs. **`v3_s0004`** (2.0s–2.8s adaptive retry rescues), plus `v1_s0005` (`SelfVote`), `v1_s0003` (5.49× token snowball), and `v2_s0001`.
  - Click **`? Judge Guide`** for a 3-step tour, use the **Jump to Key Moments** pills below the playback bar to leap directly to Doctor saves, Sentry anomalies (`Sentry Anomaly Caught` badges), or vampire betrayals, toggle **Detective Mode** (`D`) to see each agent's verbatim *Private Mind* next to public speech, and step with `←` / `→`.
  - *Note: the "Open in Sentry" links in the viewer point to my private Sentry org, so they require access (explained in the hover tooltip). Full token, latency, and `reasoning_effort` data is mirrored right in the viewer, and the screenshots below show the exact same traces inside Sentry.*

![Nightfall Replay Viewer — v3 Seed 4 Hero & Key Moments](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/16_viewer_v3_s0004_hero.png)

![Nightfall 3-Act Visual Walkthrough (v1 -> v2 -> v3)](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/demo_walkthrough_v3.gif)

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
4. **Conversations, Tags & Custom Span Attributes**: Each game calls `sentry_sdk.ai.set_conversation_id(f"game_{game_id}")`, tags `game.id`, `game.seed`, `agent.profile` (`v1` / `v2` / `v3`), and `model.id`, and in **v3** stamps `nightfall.reasoning_effort` (`"low"` vs. `"none"`) on every `gen_ai.chat` span so thinking budgets are directly inspectable in Sentry's waterfall.
5. **Low-cardinality Tool Errors**: Invalid tool calls (dead targets, self-votes, unknown players, malformed JSON, wrong phase) set `span.status = "error"`, `error.type` (`SelfVote`, `DeadTarget`, `InvalidTarget`, `MalformedArguments`, `WrongPhase`, `UnknownTool`), and `sentry.status.message` to feed Sentry's **Tool Errors** widget.

## What the Traces Showed

I ran a controlled 3-act experiment on the **exact same local model (`qwen3.5-9b`)** and the **exact same 5 seeds (`1–5`)** across three harness generations:
- **Act 1 (`v1`)**: Realistic first-pass harness (full transcript resent every turn, `THOUGHTS:`/`SAY:` regex fallback alongside `tool_choice="auto"`).
- **Act 2 (`v2`)**: Rolling compact memory (`1,400`-token budget), `tool_choice="required"`, per-game trace isolation, and `max_tokens` bumped `1024 → 1536`.
- **Act 3 (`v3`)**: Trace-driven fix for v2's accidental p95 regression — restoring `max_tokens=1024` and adding **adaptive `reasoning_effort`** (`"low"` on social turns, `"none"` on action/vote turns and automatic retry downgrades).

### Catching a Vampire Lie in the Traces

One of the cleanest moments showing *what an agent thought vs. what it said* comes from **`v2_s0004` (`day_3_discussion`, Round 2)** — the final day of a 3-day match where **`Vampire:Tomas`** was the last surviving vampire after biting `Doctor:Mara` the night before and used `accuse` to frame `Villager:Elias`:

**Private reasoning (`reasoning` part, verbatim):**

> *"Viktor's dead so I'm alone. Need to deflect onto Elias or Ines without raising red flags. Elias cut off mid-sentence about "hiding someone" - perfect target. Keep playing villager act, don't defend my own role since Mara died anyway from my bite."*

**Public accusation (`text` part, verbatim):**

> *"He cut his speech off mid-sentence about "hiding someone"—that's too convenient. And he defended Viktor on Day 2 when Tomas voted against him! The doctor's death proves vampires are hunting now, and I need clarity: who among us is truly hiding something? Vote Elias first while we still have time."*

In the same tool call, Tomas privately notes that Mara died from his own bite and publicly uses her death to frame Elias — and the village voted Elias out 2–1, handing Tomas the win. In Sentry, this shows up directly inside `Vampire:Tomas`'s `gen_ai.chat` span (split into `reasoning` vs. `text` parts in `gen_ai.output.messages`) and as a collapsible `Thinking...` block above the visible reply in **Explore → Agents → Conversations**.

### 1. Act 1 — Performance & What Went Wrong in v1 (`v1_s0001`–`v1_s0005`)

Because `qwen3.5-9b` runs locally on LM Studio, real API spend is **$0** — **wall-clock latency and token burn are the real bill**. Across the 5 v1 games: **124 LLM calls**, **272,639 total tokens** (**54,528 tokens/game**), averaging **12.3s per call** (p95 **18.8s**) and **305.6s (~5 min) per game**.

1. **Input Token Snowball (5.49× growth by Night 2)**: In `v1_s0003` (the only 2-day v1 match), input tokens grew from **617** on Call #1 to **3,385** on Night 2, burning **80,713 tokens** in a single game because `memory_v1.py` replayed every verbose speech and previous thought on every turn.
2. **71.2% Reasoning-Token Overhead & Hidden `length` Truncations**: Sentry's `gen_ai.usage.reasoning.output_tokens` revealed **56,416 of 79,240 output tokens (71.2%)** were internal `<think>` tokens (`avg 455.0/call`). **8 of 124 LLM calls (6.5%)** hit `max_tokens=1024` mid-thought without emitting a tool call, wasting **20,921 tokens** and **153.8s (~10.1% of batch runtime)**.
3. **33.1% Free-Text Tool Bypass (`41 / 124` LLM calls)**: Offering a `THOUGHTS:`/`SAY:` escape hatch caused **38 of 52 Day Discussion calls (73.1%)** to skip tools completely (`finish_reason="stop"`, 0 tool calls). `accuse` was called **0 times** across all 5 v1 games.
4. **A Real Broken Tool Call (`SelfVote`) Cascading Into a 35.7s Failure (`v1_s0005`)**: On Day 1 Vote, `Villager:Tomas` spent 719 reasoning tokens (16.9s) and called `vote({"target": "Tomas"})` — voting to eliminate himself! Sentry flagged `error.type: SelfVote` on `execute_tool vote`. On retry, Tomas spent **1,002 reasoning tokens** (18.8s), truncated at 1,024 tokens, and fell back to `abstain` — burning **5,867 tokens and 35.7s** on one turn.
5. **A Harness Instrumentation Bug Caught by Sentry (Shared Batch Trace ID)**: All 5 sequential v1 batch games ended up under a single trace ID (`18091c052de34bd091fadb715572e987`) even though they had 5 separate conversations (`game_v1_s0001`..`game_v1_s0005`). Starting a fresh propagation context per game (`isolation_scope()` + `set_new_propagation_context()`) gave each game its own trace.

### 2. Act 2 — What v2 Fixed, and the Surprising p95 Regression Traces Caught

Every v2 change targeted a v1 finding: rolling compact memory with a **`1,400`-token context guard (`memory_v2.py`)**, strict `tool_choice="required"`, explicit valid-target lists, fresh propagation context per game, and bumping `max_tokens` from `1024 → 1536` to stop truncations.

**What worked dramatically in v2**:
- Average input tokens dropped **-32.6%** (`1,559.7 → 1,050.8`) and peak input tokens dropped **-57.5%** (`3,385 → 1,440`). Even in **`v2_s0004`** (a 3-day, 61-call epic where Doctor Mara saved the village two nights straight), input tokens peaked at **1,421** (1,254 on Call #61).
- Free-text bypasses fell to **0 / 147 LLM calls**, `accuse` jumped **0 → 8**, tool errors fell to **0 / 137 tool calls**, and all 5 games got distinct Sentry Trace IDs.

**What backfired (visible only in Sentry traces)**:
- Raising `max_tokens` from `1024 → 1536` did **not** stop `finish_reason="length"` truncations (`6.5% → 6.8%`, `10 / 147` calls) — and instead **pushed p95 latency up +48.9% (`18.8s → 28.1s`)**!
- On a reasoning-tuned model (`qwen3.5-9b`, where **79.1%** of v2 output tokens — `65,338 / 82,653` — were still `reasoning_tokens`), an agent caught in a tough decision simply fills whatever ceiling you give it with `<think>` tokens. In `v2_s0004` Day 2 Vote, `Doctor:Mara` hit `finish_reason="length"` **3 consecutive times** (28.5s + 28.1s + 28.1s = **84.7s** wasted) before falling back to `abstain`.

### 3. Act 3 — Closing the Loop in v3: Adaptive `reasoning_effort` (`v3_s0001`–`v3_s0005`)

Prompting *"keep thinking to 3 short sentences"* wasn't enough to bound tail latency — it needed model-level control. Probing LM Studio showed `qwen3.5-9b` natively honors `extra_body={"reasoning_effort": "low" | "none"}`, so I built **v3**:
- Restored `max_tokens=1024` (reversing v2's `1536` mistake).
- Applied **adaptive `reasoning_effort`**, tagged on every `gen_ai.chat` span as `nightfall.reasoning_effort`:
  - Strategic social turns (`whisper_to_coven`, `day_*_discussion`): `reasoning_effort="low"`.
  - Structured action & vote turns (`bite`, `inspect`, `protect`, `day_*_vote`): `reasoning_effort="none"` (the tool's `private_reasoning` argument still populates Sentry's `reasoning` part cleanly).
  - **Automatic retry downgrade (`attempt > 0`)**: any truncated Attempt 1 immediately retries with `reasoning_effort="none"` to break thinking spirals on the spot.

Re-running the **exact same seeds 1–5** produced the full 3-act comparison:

| Metric (Matched Seeds 1–5, `qwen3.5-9b`) | v1 (Baseline) | v2 (Memory + Tools) | v3 (Adaptive Reasoning) | Delta (v3 vs. v1) |
|---|---:|---:|---:|---:|
| Avg days / game | 1.20 | 1.40 | **1.60** | +33.3% |
| Total LLM calls | 124 | 147 | **137** | +10.5% |
| **Avg input tokens / LLM call** | 1,559.7 | 1,050.8 | **1,026.3** | **-34.2%** |
| **Peak input tokens / LLM call** | 3,385 *(Day 2)* | 1,440 *(Day 3)* | **1,445** *(Day 2)* | **-57.3%** |
| **Avg output tokens / LLM call** | 639.0 | 562.3 | **346.9** | **-45.7%** |
| **Avg reasoning tokens / LLM call** | 455.0 | 444.5 | **238.2** | **-47.6%** |
| **Avg total tokens / game** | 54,528 | 47,425 | **37,626** | **-31.0%** |
| Free-text tool bypasses *(per LLM call)* | 33.1% *(41/124)* | 0.0% *(0/147)* | **0.0%** *(0/137)* | **-100%** |
| `accuse` tool calls | 0 | 8 | **11** | **0 → 11** |
| Tool error rate *(per tool call)* | 1.33% *(1/75)* | 0.00% *(0/137)* | **0.00%** *(0/129)* | **-100%** |
| **Turn fallbacks** | 1 | 2 | **0** | **-100%** |
| **Avg LLM latency / call** | 12,320 ms | 10,662 ms | **6,920 ms** | **-43.8%** |
| **p95 LLM latency / call** | 18,847 ms | 28,070 ms *(+48.9%)* | **19,054 ms** *(-32.1% vs. v2)* | +1.1% |
| **Avg game duration** | 305.6s | 313.5s | **189.7s** | **-37.9%** |
| Unique Sentry Trace IDs / 5 games | 1 / 5 | 5 / 5 | **5 / 5** | **Fixed** |

**And Sentry's `nightfall.reasoning_effort` breakdown revealed a second surprise inside v3:**

| `nightfall.reasoning_effort` (v3, `n=137` calls) | Calls | Avg Latency | p95 Latency | Avg Output | Avg Reasoning | `finish_reason="length"` |
|---|---:|---:|---:|---:|---:|---:|
| `"low"` *(social turns)* | 72 | 11,330 ms | 19,360 ms | 586.1 | 453.2 | 8 / 72 (11.1%) |
| `"none"` *(action / vote / retry)* | 65 | **2,035 ms (5.6× faster)** | **2,697 ms (7.2× faster)** | **82.0** | **0.0** | **0 / 65 (0.0%)** |

1. **`reasoning_effort="low"` barely restrained `qwen3.5-9b` on LM Studio** — it still averaged **453.2 reasoning tokens/call** (nearly identical to unbounded v1's 455.0) and caused **all 8** of v3's truncations.
2. **`reasoning_effort="none"` was 5.6× faster (`2.0s` avg, `2.7s` p95) with 0.0% truncations**, while still producing crisp `private_reasoning` tool fields!
3. **8-for-8 instant retry rescues (`0` fallbacks)**: Every time an `effort="low"` call truncated at ~19.1s, v3 automatically downgraded Attempt 2 to `effort="none"` — succeeding in **1.85s–2.85s** all 8 times. On matched Seed 4, `v3_s0004` finished in **243.3s** with **0 fallbacks** (vs. `v2_s0004`'s **733.8s** and Mara's 84.7s fallback spiral).
4. **Honest negative results**: Automated leak checks found **0%** explicit `THOUGHTS:` or `"as a vampire"` role leaks across all 15 games (though manual reading of `v2_s0003` caught one subtle slip where `Vampire:Mara` said *"the two of us struck together last night"*). And Vampires still won **15–0** across v1/v2/v3: even with a Seer-trust hint in v3, `qwen3.5-9b` villagers repeatedly doubted uncontested Day 1 Seer claims (in `v3_s0005`, `Villager:Tomas` accused `Seer:Lucia` and led a 4–1 vote to eliminate his own Seer after she exposed `Vampire:Mara`).

## Traces and Screenshots

### 1. Sentry AI Agents Overview — The Full 3-Act Arc (`v1 → v2 → v3`)
Look at the **Duration** panel on the right: Avg latency drops from ~13s (`v1`) to ~7s (`v3`), and P95 visibly spikes to **~28.5s** during `v2` before dropping back to **~19.5s** in `v3` across **433 LLM calls** and **747K tokens**:
![Sentry AI Agents Overview Across v1, v2, and v3](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/14_sentry_agents_overview_v1_v2_v3.png)

### 2. Sentry v3 Trace Waterfall — 19.16s Truncation Auto-Rescued in 2.26s (`v3_s0004`)
Inside `invoke_agent Villager:Ines` (`b26a50c60cf04b6d80e12ebfa0716425`), Attempt 1 (`effort=low`) hits `max_tokens` after `19.16s` → Attempt 2 automatically downgrades to `nightfall.reasoning_effort: none` (`reasoning.output_tokens: 0`, `output_tokens: 114`), succeeds in **`2.26s`**, and executes `accuse` in `0.10ms`:
![Sentry v3 Retry Rescue Waterfall and Span Attributes](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/12_sentry_v3_trace_rescue_v3_s0004.png)

### 3. Sentry Agent Activity (`AI Spans`) — Fast 1.6s–1.95s Action Turns (`v3_s0004`)
In the Agent Activity timeline, `effort="none"` night actions complete in **1.60s–1.95s** (`bite`, `inspect`, `protect`), and Sentry highlights the `2.26s` retry rescue as **`78% faster than avg 10.06s`**:
![Sentry Agent Activity Timeline for v3_s0004](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/13_sentry_v3_ai_spans_v3_s0004.png)

### 4. Replay Viewer — Detective Mode Side-by-Side (`v3_s0004` & `v2_s0004`)
![Nightfall Replay Viewer v3 Retry Rescues and Vampire Lie](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/15_viewer_v3_s0004_detective.png)
![Nightfall Replay Viewer in Detective Mode](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/01_viewer_detective_v2_s0004.png)
![Public Village Speech vs Private Vampire Mind](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/02_viewer_public_vs_private.png)

### 5. Sentry Models, Tool Calls & 3-Day Trace Waterfall (`v1` & `v2` Baseline Evidence)
![Sentry LLM Calls for qwen3.5-9b](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/05_sentry_models_llm_calls.png)
![Sentry Tool Calls Breakdown](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/06_sentry_tools_breakdown.png)
![Sentry 3-Day Trace Waterfall](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/07_sentry_trace_waterfall_v2_s0004.png)

### 6. AI Spans & 3-Way Charts — v1 Snowball (`3.3K`) vs. v2 Budget vs. v3 Adaptive Reasoning
![Sentry AI Spans v1 Token Snowball](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/08_sentry_spans_v1_snowball.png)
![Sentry AI Spans v2 Flat Budget](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/09_sentry_spans_v2_flat_budget.png)
![Input Tokens vs Turn Chart](https://raw.githubusercontent.com/canerbyrk29/nightfall/a1ad5bd/docs/charts/input_tokens_vs_turn.png)
![Tokens and Latency Comparison](https://raw.githubusercontent.com/canerbyrk29/nightfall/a1ad5bd/docs/charts/tokens_and_latency_comparison.png)
![Inside v3: reasoning_effort low vs none](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/charts/v3_reasoning_effort_breakdown.png)
![Tool Discipline and Usage](https://raw.githubusercontent.com/canerbyrk29/nightfall/a1ad5bd/docs/charts/tool_discipline_and_usage.png)

## Bonus

- **Conversations (`Explore → Agents → Conversations`)**: Every full match across v1, v2, and v3 replays as a single multi-agent conversation (e.g., `game_v3_s0004`, `game_v2_s0004`, `game_v1_s0005`, `game_v1_s0003`, plus early seed-42 calibration run `game_v1_s42`) showing agent handoffs across `Vampire`, `Seer`, `Doctor`, and `Villager`, with collapsible internal `Thinking...` separated cleanly from visible output:
  ![Sentry Conversation with Expanded Vampire Thinking](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/10_sentry_conversation_reasoning_v2_s0004.png)
- **Broken Tool Calls (`Tool Errors`)**: Caught a genuine `SelfVote` error in `v1_s0005` (`Villager:Tomas` voting for himself), traced the retry (`"Oh, I made a mistake..."`) truncating at 1,024 output tokens after 35.7s total, and held tool errors at **0** across both **v2 (`0 / 137`)** and **v3 (`0 / 129`)**:
  ![Sentry Failed Tool Call SelfVote Span Detail](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/11_sentry_failed_tool_selfvote_v1_s0005.png)
  ![Replay Viewer SelfVote Card](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/03_viewer_selfvote_v1_s0005.png)
- **Wasted Tokens**: Uncovered and fixed **two** distinct sources of token waste — a **5.49× input token snowball** (cut **-57.3% peak / -34.2% avg** via rolling memory) and **71.2%–79.1% reasoning-token burn** on thinking models (cut **-47.6% avg reasoning tokens/call** and **-31.0% total tokens/game** in v3, while showing `reasoning_effort="none"` runs **5.6× faster** with **0.0% truncations**).
