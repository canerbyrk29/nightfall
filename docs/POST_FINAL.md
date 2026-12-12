---
title: "I Made 6 AI Agents Play a Vampire Game. Sentry Showed Me Who Lied, Where They Broke, and Why It Burned Tokens."
published: true
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

> **TL;DR** — I ran 6 local AI agents (`qwen3.5-9b` via LM Studio) through a vampire social-deduction game across 3 harness versions (`v1 → v2 → v3`) on the exact same 5 seeds, traced manually with **Sentry SDK 3.x**. Sentry caught a **5.49× input-token snowball**, **33% silent tool skips**, and a **villager voting for himself (`SelfVote`)** in `v1`; then caught my own `v2` fix accidentally making **p95 latency 48.9% worse** (`18.8s → 28.1s`); and finally verified my `v3` adaptive `reasoning_effort` fix cutting **avg latency -43.8%**, **total tokens/game -31.0%**, and **tool errors & fallbacks to 0**.

## What I Built

**Nightfall** is a hand-rolled, framework-free Python game (like Werewolf / Mafia, with vampires) played by **6 local AI agents** on **`qwen3.5-9b`** (LM Studio, OpenAI-compatible API).

Each match assigns fixed personas to **2 Vampires, 1 Seer, 1 Doctor, and 2 Villagers** with strict information isolation in Python. On every turn, agents produce **private reasoning** (what they really think) and **public speech / actions** (what they tell the village) — turning **Sentry Agent Tracing** into an X-ray of who lied, which tool calls broke, and where latency and tokens disappeared.

## Demo

- **Live Interactive Replay Viewer (No Login Required)**: https://canerbyrk29.github.io/nightfall/
  - Replay **5 real matches** in your browser — including matched Seed 4 runs **`v2_s0004`** (28.1s fallback) vs. **`v3_s0004`** (2.0s–2.8s adaptive retry rescues), plus `v1_s0005` (`SelfVote`), `v1_s0003` (5.49× token snowball), and `v2_s0001`.
  - Click **`? Judge Guide`**, use the **Jump to Key Moments** buttons to skip straight to anomalies and betrayals, or press **`D`** for **Detective Mode** (public speech on the left, hidden reasoning & Sentry metadata on the right).
  - *Note: "Open in Sentry" links point to my private Sentry org, so they require access. Full token/latency data is mirrored directly in the viewer, and the screenshots below show the exact same traces inside Sentry.*

![Nightfall 5-Slide Demo Walkthrough](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/nightfall_demo.gif)

## Code

- **GitHub Repository**: https://github.com/canerbyrk29/nightfall *(includes a quick Judge File Map in the README and 24 passing offline tests)*

## How I Traced My Agent with Sentry

Nightfall uses manual **Sentry Python SDK 3.x** (`sentry-sdk==3.0.2`) Agent Tracing:

```python
sentry_sdk.init(
    dsn=cfg.telemetry.dsn,
    traces_sample_rate=1.0,
    release=f"nightfall@{__version__}",
    data_collection={"gen_ai": {"inputs": True, "outputs": True}},
    disabled_integrations=[OpenAIIntegration],  # 1 manual chat span per call, no duplicates
)
```

- **Span hierarchy**: `game.run` → `game.phase` → `gen_ai.invoke_agent` (`"Vampire:Tomas"`) → sibling `gen_ai.chat` (`qwen3.5-9b`) and `gen_ai.execute_tool` spans, keeping LLM time cleanly separated from tool execution time.
- **Lies vs. thoughts**: Both `qwen3.5-9b`'s native thinking and the agent's `private_reasoning` tool field map to `{"type": "reasoning"}` parts, while public speech maps to `{"type": "text"}` — rendered as collapsible thinking above visible speech in **Conversations**.
- **Conversations & attribution**: Each match sets `sentry_sdk.ai.set_conversation_id(f"game_{game_id}")`, tags `agent.profile` (`v1` / `v2` / `v3`), `game.seed`, and `model.id`, and stamps `nightfall.reasoning_effort` (`low` / `none`) on every `v3` chat span.
- **Tool Errors**: Invalid actions (`SelfVote`, `DeadTarget`, `InvalidTarget`, `MalformedArguments`, `WrongPhase`, `UnknownTool`) mark `execute_tool` spans with `status="error"` and low-cardinality `error.type` for Sentry's **Tool Errors** widget.

## What the Traces Showed

I ran a controlled 3-act experiment on the **same model (`qwen3.5-9b`)** and the **same 5 seeds (`1–5`)** across three harness versions. Because the model runs locally via LM Studio, real API spend is **$0** — **latency and token burn are the real cost**.

### Catching a Vampire Lie in the Traces

In **`v2_s0004` (Day 3 Discussion)**, **`Vampire:Tomas`** is the last vampire alive right after killing `Doctor:Mara` overnight, and uses `accuse` to frame `Villager:Elias`:

**Private reasoning (`reasoning` part, verbatim):**

> *"Viktor's dead so I'm alone. Need to deflect onto Elias or Ines without raising red flags. Elias cut off mid-sentence about "hiding someone" - perfect target. Keep playing villager act, don't defend my own role since Mara died anyway from my bite."*

**Public accusation (`text` part, verbatim):**

> *"He cut his speech off mid-sentence about "hiding someone"—that's too convenient. And he defended Viktor on Day 2 when Tomas voted against him! The doctor's death proves vampires are hunting now, and I need clarity: who among us is truly hiding something? Vote Elias first while we still have time."*

In one `gen_ai.chat` span, Sentry shows Tomas privately admitting he killed the Doctor while publicly weaponizing her death to get Elias voted out 2–1.

### Act 1 (`v1` Baseline) — What Went Wrong

Across 5 baseline games (`124` calls, `272,639` tokens, `12.3s` avg / `18.8s` p95, `305.6s` per game), Sentry exposed 5 real issues:
1. **5.49× Input Token Snowball**: Replaying the full transcript grew prompts from `617` to `3,385` input tokens by Night 2 (`v1_s0003`: `80,713` tokens in one game).
2. **71.2% Hidden Reasoning Overhead**: `56,416` of `79,240` output tokens were `<think>` tokens (`455/call`). `8 / 124` calls (`6.5%`) hit `max_tokens=1024` mid-thought with zero tool calls, wasting `20,921` tokens and `153.8s`.
3. **33.1% Free-Text Tool Bypasses (`41 / 124` LLM calls)**: Offering a `THOUGHTS:`/`SAY:` fallback caused `73.1%` of Day Discussion calls to skip tools completely; `accuse` was used `0` times.
4. **Broken Tool Call Cascade (`SelfVote`)**: In `v1_s0005`, `Villager:Tomas` voted for himself (`error.type: SelfVote`), then burned `1,002` reasoning tokens on retry before truncating to `abstain` — wasting `5,867` tokens and `35.7s` on one turn.
5. **Shared Batch Trace ID Bug**: All 5 sequential batch games landed under one Trace ID until I added `isolation_scope()` + `set_new_propagation_context()` per game.

### Act 2 (`v2`) — Fixing v1, and the p95 Regression Only Traces Caught

In `v2`, I added **rolling compact memory (`1,400`-token budget)**, enforced `tool_choice="required"`, added explicit valid-target lists, isolated per-game traces, and raised `max_tokens` from `1024 → 1536` to stop truncations.

- **Big wins**: Average input tokens dropped **-32.6%** (`1,559.7 → 1,050.8`), peak input dropped **-57.5%** (`3,385 → 1,440` even on a 3-day, 61-call match), free-text bypasses hit **0%**, `accuse` jumped **0 → 8**, tool errors dropped to **0 / 137 tool calls**, and every game got its own Trace ID.
- **The surprise regression**: Raising `max_tokens` to `1536` **did not fix truncations** (`6.5% → 6.8%`) and pushed **p95 latency +48.9% worse (`18.8s → 28.1s`)**! On a thinking model (`79.1%` reasoning tokens in `v2`), an indecisive agent simply fills any larger ceiling with `<think>` tokens — in `v2_s0004`, `Doctor:Mara` truncated 3 times in a row (**84.7s** wasted) before falling back to `abstain`.

### Act 3 (`v3`) — Closing the Loop With Adaptive `reasoning_effort`

Prompt instructions alone couldn't cap tail latency, so in `v3` I restored `max_tokens=1024` and used LM Studio's native `reasoning_effort` parameter per turn:
- **Social turns** (`whisper_to_coven`, `day_discussion`): `reasoning_effort="low"`
- **Action / vote turns** (`bite`, `inspect`, `protect`, `vote`): `reasoning_effort="none"` (the tool's `private_reasoning` field still populates Sentry's `reasoning` part)
- **Retry downgrade (`attempt > 0`)**: Any truncated call automatically retries with `reasoning_effort="none"` to break thinking spirals immediately.

| Metric (Matched Seeds 1–5, `qwen3.5-9b`) | v1 (Baseline) | v2 (Memory + Tools) | v3 (Adaptive Reasoning) | v3 vs. v1 |
|---|---:|---:|---:|---:|
| Avg input tokens / call | 1,559.7 | 1,050.8 | **1,026.3** | **-34.2%** |
| Peak input tokens / call | 3,385 | 1,440 | **1,445** | **-57.3%** |
| Avg reasoning tokens / call | 455.0 | 444.5 | **238.2** | **-47.6%** |
| **Avg total tokens / game** | 54,528 | 47,425 | **37,626** | **-31.0%** |
| Free-text tool bypasses *(LLM calls)* | 33.1% *(41/124)* | 0.0% *(0/147)* | **0.0%** *(0/137)* | **-100%** |
| Tool error rate *(tool calls)* | 1.33% *(1/75)* | 0.00% *(0/137)* | **0.00%** *(0/129)* | **-100%** |
| **Turn fallbacks** | 1 | 2 | **0** | **-100%** |
| **Avg LLM latency / call** | 12.3s | 10.7s | **6.9s** | **-43.8%** |
| **p95 LLM latency / call** | 18.8s | 28.1s *(+48.9%)* | **19.1s** *(-32.1% vs. v2)* | Recovered |
| **Avg game duration** | 305.6s | 313.5s | **189.7s** | **-37.9%** |

**The smoking gun inside `v3` (`nightfall.reasoning_effort` breakdown, `n=137` calls):**

| `reasoning_effort` | Calls | Avg Latency | p95 Latency | Avg Output | Reasoning Tokens | Truncations |
|---|---:|---:|---:|---:|---:|---:|
| `"low"` *(social turns)* | 72 | 11.3s | 19.4s | 586 | 453 | 8 / 72 (11.1%) |
| `"none"` *(action / vote / retry)* | 65 | **2.0s (5.6× faster)** | **2.7s (7.2× faster)** | **82** | **0** | **0 / 65 (0.0%)** |

On `qwen3.5-9b`, `reasoning_effort="low"` barely restrained `<think>` length (`453` vs. `455` default), while `reasoning_effort="none"` ran **5.6× faster with 0% truncations** — rescuing **8 of 8** truncated social turns on Attempt 2 in **1.85s–2.85s** (`0` fallbacks).

*Honest notes*: Automated checks found `0%` explicit role/thought leaks across all 15 games (though manual reading caught one subtle slip in `v2_s0003`: *"the two of us struck together last night"*). Also, Vampires went **15–0** across all three versions because the 9B villagers repeatedly doubted uncontested Day 1 Seer claims — a genuine small-model reasoning ceiling rather than a harness bug.

## Traces and Screenshots

### 1. Sentry AI Agents Overview — The Full 3-Act Arc (`v1 → v2 → v3`)
In the **Duration** panel on the right, you can see Avg latency drop from ~13s (`v1`) to ~7s (`v3`) and P95 spike to **~28.5s** in `v2` before dropping back to **~19.5s** in `v3` (`433` LLM calls, `747K` tokens):
![Sentry AI Agents Overview Across v1, v2, and v3](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/14_sentry_agents_overview_v1_v2_v3.png)

### 2. Sentry Trace Waterfall — 19.16s Truncation Auto-Rescued in 2.26s (`v3_s0004`)
Under `invoke_agent Villager:Ines`, Attempt 1 (`effort=low`) hits `max_tokens` at `19.16s` → Attempt 2 downgrades to `nightfall.reasoning_effort: none` (`reasoning.output_tokens: 0`), finishes in **`2.26s`**, and executes `accuse` in `0.10ms`:
![Sentry v3 Retry Rescue Waterfall and Span Attributes](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/12_sentry_v3_trace_rescue_v3_s0004.png)

### 3. Sentry Agent Activity (`AI Spans`) — Fast 1.6s–1.95s Action Turns (`v3_s0004`)
`effort="none"` night tools (`bite`, `inspect`, `protect`) finish in **1.60s–1.95s**, and Sentry flags the `2.26s` retry rescue as **`78% faster than avg`**:
![Sentry Agent Activity Timeline for v3_s0004](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/13_sentry_v3_ai_spans_v3_s0004.png)

### 4. Matched Seeds 1–5 Comparison & Inside `v3` (`low` vs. `none`)
![Tokens and Latency Comparison](https://raw.githubusercontent.com/canerbyrk29/nightfall/a1ad5bd/docs/charts/tokens_and_latency_comparison.png)
![Inside v3: reasoning_effort low vs none](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/charts/v3_reasoning_effort_breakdown.png)

## Bonus

- **Conversations (`Explore → Agents → Conversations`)**: Every match replays as a single multi-agent conversation (`game_v3_s0004`, `game_v2_s0004`, `game_v1_s0005`, etc.) with collapsible internal `Thinking...` cleanly separated from public speech:
  ![Sentry Conversation with Expanded Vampire Thinking](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/10_sentry_conversation_reasoning_v2_s0004.png)
- **Broken Tool Calls (`Tool Errors`)**: Caught a real `SelfVote` error in `v1_s0005` (`Villager:Tomas` voting for himself), traced its 35.7s cascading failure, and kept tool errors at **0** across both `v2` (`0 / 137`) and `v3` (`0 / 129`):
  ![Sentry Failed Tool Call SelfVote Span Detail](https://raw.githubusercontent.com/canerbyrk29/nightfall/main/docs/screenshots/11_sentry_failed_tool_selfvote_v1_s0005.png)
- **Wasted Tokens**: Eliminated two separate token leaks — a **5.49× input snowball** (`-57.3%` peak / `-34.2%` avg input) and **71%–79% hidden `<think>` burn** (`-47.6%` reasoning tokens/call, `-31.0%` total tokens/game).
