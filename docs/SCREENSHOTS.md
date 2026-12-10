# Sentry & Replay Viewer Screenshots Checklist (`docs/SCREENSHOTS.md`)

All 8 required Sentry screenshots plus 3 Replay Viewer showcase screenshots have been captured at **1440×900** from live **`caner-bayrak/nightfall`** data and saved in `docs/screenshots/`.

---

## Sentry Screenshots (All Captured)

- [x] **1. AI Agents Dashboard → Overview (3h window — 275 Agent Runs, 275 Tool Calls, Conversations)**
  - File: `docs/screenshots/04_sentry_agents_overview.png`
  - Source: `https://caner-bayrak.sentry.io/explore/agents/?project=4512576417890384`

- [x] **2. AI Agents → LLM Calls / Models (`qwen3.5-9b` tokens, latency & estimated cost)**
  - File: `docs/screenshots/05_sentry_models_llm_calls.png`
  - Source: `https://caner-bayrak.sentry.io/explore/agents/?project=4512576417890384&table=spans`

- [x] **3. AI Tool Calls Breakdown (`speak`, `vote`, `bite`, `whisper_to_coven`, `protect`, `inspect`, `accuse`)**
  - File: `docs/screenshots/06_sentry_tools_breakdown.png`
  - Source: `Explore → Traces` filtered to `gen_ai.operation.type:tool`

- [x] **4. Full 3-Day Game Trace Waterfall (`v2_s0004`, 12.23min, 241 spans)**
  - File: `docs/screenshots/07_sentry_trace_waterfall_v2_s0004.png`
  - Source: https://caner-bayrak.sentry.io/explore/traces/trace/9e1c4472c79b4cc98265a8ae0fb7c8c9/

- [x] **5. AI Spans — v1 Token Snowball (`3.3K` peak) vs. v2 Flat Budget (`~1.4K` cap)**
  - v1 (`game_v1_s0003`): `docs/screenshots/08_sentry_spans_v1_snowball.png`
  - v2 (`game_v2_s0004`): `docs/screenshots/09_sentry_spans_v2_flat_budget.png`

- [x] **6. Chat / Conversation Detail — Vampire's Expanded `Thinking...` vs. Visible Output**
  - File: `docs/screenshots/10_sentry_conversation_reasoning_v2_s0004.png`
  - Source: https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0004/?project=4512576417890384

- [x] **7. Conversations View Replaying Full Games (Bonus)**
  - Shown in `docs/screenshots/04_sentry_agents_overview.png` and `docs/screenshots/10_sentry_conversation_reasoning_v2_s0004.png`

- [x] **8. Failed Tool Call Span with `error.type: SelfVote` (Bonus)**
  - File: `docs/screenshots/11_sentry_failed_tool_selfvote_v1_s0005.png`
  - Source: https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0005/?project=4512576417890384

## Replay Viewer Screenshots (Captured)
- [x] `docs/screenshots/01_viewer_detective_v2_s0004.png` — Hero header, KPIs, token sparkline, roster with secret roles
- [x] `docs/screenshots/02_viewer_public_vs_private.png` — Side-by-side Public Speech vs. Private Mind
- [x] `docs/screenshots/03_viewer_selfvote_v1_s0005.png` — Red `SelfVote` error card + `FALLBACK` card

## Companion Local Charts (`docs/charts/`)
- [x] `docs/charts/input_tokens_vs_turn.png`
- [x] `docs/charts/tokens_and_latency_comparison.png`
- [x] `docs/charts/tool_discipline_and_usage.png`
- [x] `docs/charts/latency_by_role.png`
