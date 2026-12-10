# Sentry Screenshots Checklist (`docs/SCREENSHOTS.md`)

Capture these 8 screenshots from **`caner-bayrak/nightfall`** in Sentry before publishing [POST_DRAFT.md](POST_DRAFT.md). Save PNGs locally or upload them directly to the DEV editor.

---

## Checklist

- [ ] **1. AI Agents Dashboard → Overview (v1 vs. v2)**
  - Navigate to: `https://caner-bayrak.sentry.io/explore/agents/?project=4512576417890384`
  - Capture Overview showing total agent runs, LLM calls, tokens, and tool calls.
  - *Tip*: Filter by `agent.profile:v1` and `agent.profile:v2` (or capture the combined view + filtered breakdown) to illustrate the before/after drop in input tokens per call.

- [ ] **2. AI Agents → Models**
  - Navigate to: `https://caner-bayrak.sentry.io/explore/agents/models/?project=4512576417890384`
  - Shows `qwen3.5-9b` total tokens, input/output/reasoning split, and avg/p95 latency (zero API cost — latency is the real bill!).

- [ ] **3. AI Agents → Tools (Calls per Tool + Tool Errors Widget)**
  - Navigate to: `https://caner-bayrak.sentry.io/explore/agents/tools/?project=4512576417890384`
  - Highlights tool distribution (`speak`, `vote`, `whisper_to_coven`, `bite`, `inspect`, `protect`, plus `accuse` appearing in v2) AND the **Tool Errors** widget populated by `vote` (`SelfVote`).

- [ ] **4. Full Game Trace Waterfall (`v2_s0004` — 3-Day Epic)**
  - Direct URL: https://caner-bayrak.sentry.io/explore/traces/trace/9e1c4472c79b4cc98265a8ae0fb7c8c9/
  - Shows clean nested phases: `game Nightfall #v2_s0004` → `phase night_1` → `phase day_1_discussion` → `phase day_1_vote` → `night_2` → `day_2` → `night_3` → `day_3`, with sibling `chat qwen3.5-9b` and `execute_tool` spans under each `invoke_agent {Role}:{Name}`.

- [ ] **5. AI Spans View — v1 Token Snowball vs. v2 Flat Budget**
  - Navigate to: `https://caner-bayrak.sentry.io/explore/traces/?dataset=spans&project=4512576417890384`
  - **v1 snowball shot**: filter `gen_ai.conversation.id:game_v1_s0003 gen_ai.operation.name:chat` showing `gen_ai.usage.input_tokens` climbing from **617 → 3,385** across 2 days.
  - **v2 flat budget shot**: filter `gen_ai.conversation.id:game_v2_s0004 gen_ai.operation.name:chat` showing `gen_ai.usage.input_tokens` staying capped under **1,421** even across 61 calls / 3 full days!

- [ ] **6. Chat Span Detail — Vampire's Private `reasoning` vs. Public `text`**
  - Open any vampire `chat qwen3.5-9b` span inside `game_v1_s42` (`Vampire:Elias` or `Vampire:Lucia`) or `game_v2_s0004` (`Vampire:Tomas`).
  - Direct conversation jump: https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0004/?project=4512576417890384
  - Expand the collapsible **Reasoning** row right above the public village speech to show the exact moment a vampire decides how to deceive the village.

- [ ] **7. Conversations View Replaying a Full Game (Bonus)**
  - Direct URL (3-day v2 showcase): https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0004/?project=4512576417890384
  - Also great for v1: https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s42/?project=4512576417890384
  - Shows multi-agent flow (`Vampire`, `Seer`, `Doctor`, `Villager`), turn-by-turn collapsible reasoning, tool calls, and token totals.

- [ ] **8. Failed Tool Call Span with `error.type: SelfVote` (Bonus)**
  - Direct conversation containing the error: https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0005/?project=4512576417890384
  - Open `Villager:Tomas`'s `execute_tool vote` error span during `day_1_vote`, showing `status: error`, `error.type: SelfVote`, `sentry.status.message: "You cannot target yourself (Tomas) with 'vote'."`, and the immediately following 18.8s / 1,024-token truncated retry!

---

## Companion Local Charts (Already Generated in `docs/charts/`)
- `docs/charts/input_tokens_vs_turn.png` — v1 snowball curve vs. v2 flat rolling memory
- `docs/charts/tokens_and_latency_comparison.png` — token breakdown & avg/p95 latency
- `docs/charts/tool_discipline_and_usage.png` — free-text bypasses, truncations, errors & tool distribution
- `docs/charts/latency_by_role.png` — avg latency per role (v1 vs. v2)
