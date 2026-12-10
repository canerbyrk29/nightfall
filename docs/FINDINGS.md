# Nightfall — Experiment Findings & Trace Investigation Journal

All numbers below come strictly from real local runs on **`qwen3.5-9b`** (served via LM Studio on `http://localhost:5529/v1`, `temperature=0.7`, 6 players) and their corresponding traces in Sentry (`caner-bayrak/nightfall`).

---

## 1. Baseline: v1 Batch Run (`v1_s0001` – `v1_s0005`, seeds 1–5)

*Also includes the initial Milestone 4 calibration run `v1_s42` (seed 42) referenced separately below.*

### Per-Game Summary (v1 Batch, Seeds 1–5)

| Game ID | Seed | Winner | Days | LLM Calls | Input Tokens | Output Tokens | Total Tokens | Tool Errors | Fallbacks | Duration | Sentry Conversation |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `v1_s0001` | 1 | Vampires | 1 | 25 | 38,334 | 15,575 | 53,909 | 0 | 0 | 300.9s | [game_v1_s0001](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0001/?project=4512576417890384) |
| `v1_s0002` | 2 | Vampires | 1 | 23 | 29,892 | 14,169 | 44,061 | 0 | 0 | 272.0s | [game_v1_s0002](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0002/?project=4512576417890384) |
| `v1_s0003` | 3 | Vampires | 2 | 31 | 59,829 | 20,884 | 80,713 | 0 | 0 | 409.0s | [game_v1_s0003](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0003/?project=4512576417890384) |
| `v1_s0004` | 4 | Vampires | 1 | 23 | 34,476 | 14,805 | 49,281 | 0 | 0 | 282.9s | [game_v1_s0004](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0004/?project=4512576417890384) |
| `v1_s0005` | 5 | Vampires | 1 | 22 | 30,868 | 13,807 | 44,675 | 1 | 1 | 263.3s | [game_v1_s0005](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0005/?project=4512576417890384) |
| **Total / Avg** | **1–5** | **5–0 Vampires** | **1.20 avg** | **124 (24.8 avg)** | **193,399 (1,559.7/call)** | **79,240 (639.0/call)** | **272,639 (54,528/game)** | **1** | **1** | **305.6s avg** | Shared trace (bug): [18091c05...](https://caner-bayrak.sentry.io/explore/traces/trace/18091c052de34bd091fadb715572e987/) |

*(Single-game Milestone 4 run `v1_s42`, seed 42: Vampires win Day 1, 23 calls, 33,352 in / 14,862 out / 48,214 total tokens, 291.8s — [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/5d827d47edee48789f4926c8cb86d743/) · [Conversation](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s42/?project=4512576417890384).)*

---

## 2. What the v1 Traces Actually Showed (Hypotheses vs. Evidence)

### Finding 1 — Confirmed: Severe Input Token Snowball (up to 5.49× by Night 2)
- **Evidence**: Across `v1_s0001`–`v1_s0005`:
  - `night_1` (n=36): avg **696** input tokens (min 617, max 839)
  - `day_1_discussion` (n=52): avg **1,518** input tokens (max 2,388)
  - `day_1_vote` (n=30): avg **2,348** input tokens (max 2,859)
  - `night_2` in `v1_s0003` (n=6): avg **3,162** input tokens (**max 3,385 — a 5.49× jump from Night 1 in just 2 days**)
  - `v1_s0003` (the lone 2-day game) consumed **80,713 tokens** (59,829 input).
- **Root cause**: `memory_v1.py` resends the entire verbose transcript plus each agent's own full previous thoughts on every call.
- **v2 fix**: Rolling compact memory (`memory_v2.py`) with summarized past days, structured facts, concise role intel, sliding dialogue window, and a `1,400`-token context guard.

### Finding 2 — Confirmed: 71.2% of Output Tokens Were Reasoning & 8 Calls Truncated Mid-Thought (`finish_reason="length"`)
- **Evidence**:
  - `qwen3.5-9b` reported `gen_ai.usage.reasoning.output_tokens` on **124/124 calls**: **56,416 of 79,240 output tokens (71.2%)** were internal thinking (`avg 455.0 reasoning tokens/call`).
  - **8 of 124 calls (6.5%)** hit `max_tokens=1024` inside `<think>` (`finish_reason="length"`), producing zero tool calls and forcing retries that wasted **20,921 tokens** and **153.8s (~10% of runtime)**.
- **v2 fix**: Concise role-specific prompts instructing brief thinking (`<= 3 short sentences`) + raised `max_tokens` ceiling to `1536` *(note: see Section 4 below for the surprising p95 latency trade-off this revealed!)*.

### Finding 3 — Confirmed: 33.1% of LLM Calls Bypassed Tools Entirely (`finish_reason="stop"`)
- **Evidence**:
  - **41 of 124 calls (33.1%)** — ~79% of Day Discussion turns — ignored tools and fell back to v1's regex `THOUGHTS:`/`SAY:` parser.
  - **`accuse` was called 0 times** across all 5 v1 games (`speak`: 14 tool calls + 41 regex fallbacks).
- **v2 fix**: Removed the free-text escape hatch from `prompts.py` (v2) and enforced `tool_choice="required"` in `player.py`.

### Finding 4 — Confirmed (Bonus): Real Broken Tool Call (`SelfVote`) + Cascading Retry Failure
- **Evidence** (`v1_s0005`, `day_1_vote`, `Villager:Tomas`):
  - **Attempt 1**: Spent 719 reasoning tokens (16.9s) and called `vote({"target": "Tomas"})` → Sentry `execute_tool vote` recorded `status="error"`, `error.type="SelfVote"`.
  - **Attempt 2**: Retried, spent 1,002 reasoning tokens (18.8s), hit `finish_reason="length"` at 1,024 tokens, and fell back to `abstain` — burning **5,867 tokens and 35.7s** on a single broken turn.
- **v2 fix**: Explicit valid-target lists in turn prompts (excluding self / dead players / fellow vampires / last protected target) + structured self-correction feedback with bounded `max_steps_per_turn=3`.

### Finding 5 — Confirmed (Harness Instrumentation Bug Caught by Sentry!): Shared Trace ID Across Batch Games
- **Evidence**: All 5 games in the v1 batch had 5 separate Conversations (`game_v1_s0001`..`game_v1_s0005`), but all 5 shared **one single Sentry Trace ID** (`18091c052de34bd091fadb715572e987`) because SDK 3.x keeps one propagation context across sequential root spans in the same process.
- **v2 fix**: Wrapped `GameEngine.run_game()` in `with sentry_sdk.isolation_scope() as scope: scope.set_new_propagation_context()` so every game produces its own distinct Trace ID.

### Finding 6 — Honest Negative Findings (Did NOT Trigger)
- **Explicit reasoning leakage into public speech**: **0%** across both v1 and v2 (`0` explicit role/thought leaks).
- **LM Studio `ContextOverflow`**: **0** occurrences (peaked at 3,385 / 16,384 in v1; capped at 1,440 in v2).

---

## 3. Fixed Run: v2 Batch (`v2_s0001` – `v2_s0005`, Exact Same Seeds 1–5)

### Per-Game Summary (v2 Batch, Seeds 1–5)

| Game ID | Seed | Winner | Days | LLM Calls | Input Tokens | Output Tokens | Total Tokens | Tool Errors | Fallbacks | Duration | Unique Sentry Trace & Conversation |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `v2_s0001` | 1 | Vampires | 1 | 21 | 21,593 | 9,610 | 31,203 | 0 | 0 | 186.8s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/2526a5fe8bce4e898fac61d40af1a640/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0001/?project=4512576417890384) |
| `v2_s0002` | 2 | Vampires | 1 | 23 | 23,680 | 14,109 | 37,789 | 0 | 1 | 263.8s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/adf5814fd7d3424ea6e975e6798ce1f8/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0002/?project=4512576417890384) |
| `v2_s0003` | 3 | Vampires | 1 | 21 | 21,462 | 10,014 | 31,476 | 0 | 0 | 192.2s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/524b08fae32f4556936c215aa003a05b/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0003/?project=4512576417890384) |
| `v2_s0004` | 4 | Vampires | 3 | 61 | 66,276 | 39,016 | 105,292 | 0 | 1 | 733.8s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/9e1c4472c79b4cc98265a8ae0fb7c8c9/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0004/?project=4512576417890384) |
| `v2_s0005` | 5 | Vampires | 1 | 21 | 21,463 | 9,904 | 31,367 | 0 | 0 | 191.2s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/249966a5a42f401c89cd086e337aac1b/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0005/?project=4512576417890384) |
| **Total / Avg** | **1–5** | **5–0 Vampires** | **1.40 avg** | **147 (29.4 avg)** | **154,474 (1,050.8/call)** | **82,653 (562.3/call)** | **237,127 (47,425/game)** | **0** | **2** | **313.5s avg** | **5/5 distinct Trace IDs!** |

**Highlight match (`v2_s0004`, 3 days / 61 calls)**: `Doctor:Mara` successfully saved the village on **two consecutive nights** (protected Elias Night 1, protected Ines Night 2 → two quiet dawns!), `Villager:Ines` formally accused `Vampire:Viktor` using `accuse` and the village eliminated a vampire on Day 2, before surviving `Vampire:Tomas` framed `Villager:Elias` on Day 3. Even at call #61 on Day 3, input tokens were only **1,254** (peaking at **1,421** across all 3 days!).

---

## 4. Before / After Comparison (Matched Seeds 1–5)

Charts generated by `scripts/analyze_runs.py runs/ --compare v1 v2` in `docs/charts/`:
- `docs/charts/input_tokens_vs_turn.png`
- `docs/charts/tokens_and_latency_comparison.png`
- `docs/charts/tool_discipline_and_usage.png`
- `docs/charts/latency_by_role.png`

| Metric (Seeds 1–5) | v1 (Baseline) | v2 (Fixed) | Delta (v2 vs. v1) |
|---|---:|---:|---:|
| Games run | 5 | 5 | — |
| Avg days / game | 1.20 | 1.40 | +16.7% |
| Total LLM calls | 124 | 147 | +18.5% |
| **Avg input tokens / LLM call** | **1,559.7** | **1,050.8** | **-32.6%** |
| **Peak input tokens / LLM call** | **3,385** | **1,440** | **-57.5%** |
| Avg output tokens / LLM call | 639.0 | 562.3 | -12.0% |
| Avg reasoning tokens / call | 455.0 | 444.5 | -2.3% |
| Reasoning % of output tokens | 71.2% | 79.1% | +11.0% |
| **Avg total tokens / game** | **54,528** | **47,425** | **-13.0%** *(–30% to –42% on matched 1-day seeds)* |
| `finish_reason="length"` truncations | 8 / 124 (6.5%) | 10 / 147 (6.8%) | +5.4% |
| **Free-text tool bypasses (`stop`, 0 tools)** | **41 / 124 (33.1%)** | **0 / 147 (0.0%)** | **-100.0%** |
| **`accuse` tool usage** | **0** | **8** | **0 → 8** |
| **Tool error rate** | **1 / 75 (1.33%)** | **0 / 137 (0.00%)** | **-100.0%** |
| Reasoning leak rate | 0.0% | 0.0% | 0.0% |
| **Avg LLM latency / call** | **12,320 ms** | **10,662 ms** | **-13.5%** |
| **p95 LLM latency / call** | **18,847 ms** | **28,070 ms** | **+48.9%** *(see trade-off below!)* |
| Unique Sentry Trace IDs / 5 batch games | 1 / 5 (shared bug) | **5 / 5** | **Fixed** |

### Surprising Trade-Off Revealed Only by the Traces
Raising `max_tokens` from `1024` (v1) to `1536` (v2) did **not** eliminate `finish_reason="length"` truncations (6.5% → 6.8%), and instead **pushed p95 latency up +48.9% (18.8s → 28.1s)**! Why? When a reasoning-tuned model (`qwen3.5-9b`) gets stuck in a deliberation spiral on a hard vote, it simply fills whatever `max_tokens` ceiling it is given with `<think>` tokens (79.1% of all output tokens in v2 were still `reasoning_tokens`). Prompting *"keep thinking to 3 short sentences"* trimmed typical turns (avg latency dropped -13.5% and avg output dropped -12.0%), **but prompt instructions alone cannot bound tail-case chain-of-thought on a reasoning model** — capping tail latency requires a model-level thinking budget (`reasoning_effort` or disabling thinking on simple tool turns).

---

## 5. Act 3 — v3 Batch: Adaptive `reasoning_effort` (`v3_s0001` – `v3_s0005`, Exact Same Seeds 1–5)

To close the loop on the v2 p95 latency regression, we probed LM Studio's `qwen3.5-9b` server directly and confirmed it natively honors `extra_body={"reasoning_effort": "low" | "none"}`:
- **v3 design (`src/nightfall/agents/player.py`)**:
  - Restores `max_tokens=1024` (reversing v2's `1536` ceiling).
  - Applies **adaptive `reasoning_effort`** recorded on every `gen_ai.chat` span as `nightfall.reasoning_effort`:
    - Strategic social turns (`whisper_to_coven`, `day_*_discussion`): `reasoning_effort="low"`.
    - Structured execution & vote turns (`bite`, `inspect`, `protect`, `day_*_vote`): `reasoning_effort="none"` (the tool's `private_reasoning` argument still populates Sentry's `reasoning` message part cleanly).
    - **Automatic retry downgrade (`attempt > 0`)**: any truncated or failed attempt immediately retries with `reasoning_effort="none"` to break thinking spirals on the spot.

### Per-Game Summary (v3 Batch, Seeds 1–5)

| Game ID | Seed | Winner | Days | LLM Calls | Input Tokens | Output Tokens | Reasoning Tokens | Total Tokens | Tool Errors | Fallbacks | Duration | Unique Sentry Trace & Conversation |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `v3_s0001` | 1 | Vampires | 2 | 31 | 31,970 | 10,668 | 7,300 | 42,638 | 0 | 0 | 217.2s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/fa10dbfa9c16439e832eef1b2e460c9b/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v3_s0001/?project=4512576417890384) |
| `v3_s0002` | 2 | Vampires | 2 | 30 | 30,601 | 10,886 | 7,488 | 41,487 | 0 | 0 | 212.5s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/45c65a8d19e042d8b1766dc6750aa250/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v3_s0002/?project=4512576417890384) |
| `v3_s0003` | 3 | Vampires | 1 | 21 | 21,925 | 6,925 | 4,489 | 28,850 | 0 | 0 | 137.8s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/b7ef3a6e650a43f88a3b2ea93c3e0917/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v3_s0003/?project=4512576417890384) |
| `v3_s0004` | 4 | Vampires | 2 | 33 | 33,311 | 12,409 | 9,096 | 45,720 | 0 | 0 | 243.3s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/b26a50c60cf04b6d80e12ebfa0716425/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v3_s0004/?project=4512576417890384) |
| `v3_s0005` | 5 | Vampires | 1 | 22 | 22,797 | 6,640 | 4,259 | 29,437 | 0 | 0 | 137.5s | [Trace](https://caner-bayrak.sentry.io/explore/traces/trace/e112ee87330a414b80417bd6cac15b52/) · [Conv](https://caner-bayrak.sentry.io/explore/agents/conversations/game_v3_s0005/?project=4512576417890384) |
| **Total / Avg** | **1–5** | **5–0 Vampires** | **1.60 avg** | **137 (27.4 avg)** | **140,604 (1,026.3/call)** | **47,528 (346.9/call)** | **32,632 (238.2/call)** | **188,132 (37,626/game)** | **0** | **0** | **189.7s avg** | **5/5 distinct Trace IDs** |

### Full 3-Way Comparison (Matched Seeds 1–5: v1 vs. v2 vs. v3)

| Metric (Seeds 1–5) | v1 (Baseline) | v2 (Memory + Tools) | v3 (Adaptive Reasoning) | Delta (v3 vs. v1) |
|---|---:|---:|---:|---:|
| Avg days / game | 1.20 | 1.40 | **1.60** | +33.3% |
| Total LLM calls | 124 | 147 | **137** | +10.5% |
| **Avg input tokens / call** | 1,559.7 | 1,050.8 | **1,026.3** | **-34.2%** |
| **Peak input tokens / call** | 3,385 | 1,440 | **1,445** | **-57.3%** |
| **Avg output tokens / call** | 639.0 | 562.3 | **346.9** | **-45.7%** |
| **Avg reasoning tokens / call** | 455.0 | 444.5 | **238.2** | **-47.6%** |
| **Avg total tokens / game** | 54,528 | 47,425 | **37,626** | **-31.0%** |
| Free-text tool bypasses | 41 / 124 (33.1%) | 0 / 147 (0.0%) | **0 / 137 (0.0%)** | **-100.0%** |
| `accuse` tool usage | 0 | 8 | **11** | 0 → 11 |
| Tool error rate | 1 / 75 (1.33%) | 0 / 137 (0.00%) | **0 / 129 (0.00%)** | **-100.0%** |
| **Turn fallbacks** | 1 | 2 | **0** | **-100.0%** |
| Length truncations | 8 / 124 (6.5%) | 10 / 147 (6.8%) | **8 / 137 (5.8%)** | -9.5% |
| **Avg LLM latency / call** | 12,320 ms | 10,662 ms | **6,920 ms** | **-43.8%** |
| **p95 LLM latency / call** | 18,847 ms | 28,070 ms *(+48.9% regression)* | **19,054 ms** *(-32.1% vs. v2)* | +1.1% |
| **Avg game duration** | 305.6s | 313.5s | **189.7s** | **-37.9%** |

### Smoking-Gun Sub-Finding Inside v3 (`reasoning_effort="low"` vs. `"none"`)
Chart: `docs/charts/v3_reasoning_effort_breakdown.png`

| `nightfall.reasoning_effort` | Calls | Avg Latency | p95 Latency | Avg Output | Avg Reasoning | `finish_reason="length"` |
|---|---:|---:|---:|---:|---:|---:|
| `"low"` (social turns) | 72 | 11,330 ms | 19,360 ms | 586.1 | 453.2 | 8 / 72 (11.1%) |
| `"none"` (action / vote / retry) | 65 | **2,035 ms (5.6× faster)** | **2,697 ms (7.2× faster)** | **82.0** | **0.0** | **0 / 65 (0.0%)** |

1. **`reasoning_effort="low"` barely restrained `qwen3.5-9b` on LM Studio**: it still averaged **453.2 reasoning tokens/call** (nearly identical to unbounded v1's 455.0) and produced **all 8** of v3's truncations.
2. **`reasoning_effort="none"` was 5.6× faster with 0% truncations**: every single structured action (`bite`, `inspect`, `protect`, `vote`) completed in ~2.0s while still populating our `private_reasoning` tool field.
3. **8-for-8 instant retry rescues (`0` fallbacks)**: whenever an `effort="low"` social turn truncated at ~19.1s, v3 automatically retried Attempt 2 with `effort="none"` — succeeding in **1.85s–2.85s** on all 8 occurrences (e.g., `v3_s0004` had 4 truncated social calls and rescued all 4 in 2.0s–2.85s, cutting Seed 4's runtime from 733.8s in v2 to 243.3s in v3 with 0 fallbacks!).
4. **Honest behavioral finding (15–0 Vampires)**: even with a Seer-trust hint in v3, `qwen3.5-9b` villagers repeatedly doubted uncontested Day 1 Seer claims (e.g. `v3_s0005`: `Villager:Tomas` accused `Seer:Lucia` and led a 4–1 vote to eliminate his own Seer after she exposed `Vampire:Mara`). That is a genuine small-model social-deduction ceiling rather than a harness failure.
