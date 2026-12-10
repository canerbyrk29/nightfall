# Nightfall — 60–90 Second Demo Video Shot List (`docs/DEMO_VIDEO.md`)

**Target length**: 70–85 seconds (1080p screen recording, clean browser tabs pre-opened before hitting Record).

## Pre-Recording Setup (Open These Tabs First)
1. **Terminal** (PowerShell in `c:\VampirKöylü`, zoomed to 16pt font) ready to run:
   ```powershell
   .\.venv\Scripts\nightfall.exe play --profile v2 --seed 42 --detective
   ```
2. **Tab 1**: Live Replay Viewer — https://canerbyrk29.github.io/nightfall/ (starts on `v2_s0004`, Detective Mode OFF)
3. **Tab 2**: Sentry Trace Waterfall (`v2_s0004`) — https://caner-bayrak.sentry.io/explore/traces/trace/9e1c4472c79b4cc98265a8ae0fb7c8c9/
4. **Tab 3**: Sentry Conversation (`game_v2_s0004`) — https://caner-bayrak.sentry.io/explore/agents/conversations/game_v2_s0004/?project=4512576417890384
5. **Tab 4**: Sentry Failed Tool Call (`game_v1_s0005`, `SelfVote`) — https://caner-bayrak.sentry.io/explore/agents/conversations/game_v1_s0005/?project=4512576417890384
6. **Tab 5 & 6**: Sentry AI Spans — `game_v1_s0003` (`max(gen_ai.usage.input_tokens)`) and `game_v2_s0004` (`max(gen_ai.usage.input_tokens)`), or open `docs/charts/input_tokens_vs_turn.png` side-by-side.

---

## Shot List & Narration (~80 seconds total)

### Shot 1 — Live Terminal Game (0:00 – 0:10, ~10s)
- **Visual**: Run `nightfall play --profile v2 --seed 42 --detective` in PowerShell so the Rich roster table, Night 1 Moonrise header, and first live `qwen3.5-9b` turn stream onto screen.
- **Narration**:
  > *"This is Nightfall: six local AI agents running on Qwen 3.5 9B in LM Studio, playing a vampire social-deduction game — built in plain Python with zero frameworks and traced end-to-end with Sentry Agent Tracing."*

### Shot 2 — Replay Viewer & Catching a Vampire Lie (0:10 – 0:30, ~20s)
- **Visual**: Switch to **Tab 1** (`https://canerbyrk29.github.io/nightfall/`). Briefly show Village Mode (`Roles hidden`), then click **Detective Mode: ON**. Scroll down to **Day 3 Discussion, Round 2 (`Vampire:Tomas` accuses `Elias`)** so his private thought (*"Mara died anyway from my bite"*) sits right next to his public accusation (*"The doctor's death proves vampires are hunting now... Vote Elias first"*).
- **Narration**:
  > *"In the replay viewer, toggling Detective Mode reveals what each agent was really thinking next to what it told the village. Here on Day 3, Tomas — the last surviving vampire — privately admits he bit the Doctor, and in the exact same turn uses her death to frame Elias and win the game."*

### Shot 3 — Sentry Trace Waterfall → Chat Span → Conversations (0:30 – 0:55, ~25s)
- **Visual**:
  - Switch to **Tab 2** (3-day `v2_s0004` Trace Waterfall, 241 spans): hover over `phase night_1` / `invoke_agent` / sibling `chat qwen3.5-9b` + `execute_tool`.
  - Click one `chat qwen3.5-9b` span briefly to show `gen_ai.output.messages` splitting `reasoning` vs. `text`.
  - Switch to **Tab 3** (`game_v2_s0004` in **Conversations**): click a vampire's collapsible `Thinking...` row open right above their public output.
- **Narration**:
  > *"Here is that exact three-day match in Sentry: 241 spans broken down by night, discussion, and vote phases, with every model call and tool call logged as siblings so LLM latency stays separate from tool execution. Because we map internal thoughts to reasoning parts and public speech to text parts, Sentry Conversations gives us that same detective view out of the box."*

### Shot 4 — Broken Tool Call (`SelfVote` in `v1_s0005`) (0:55 – 1:05, ~10s)
- **Visual**: Switch to **Tab 4** (`game_v1_s0005`), click the red `vote` tool-error pill so the right-hand `execute_tool vote` panel displays `error.type: SelfVote` and *"You cannot target yourself (Tomas) with 'vote'."*
- **Narration**:
  > *"Traces also caught bugs we didn't expect — like Villager Tomas trying to vote for himself in v1, triggering a `SelfVote` tool error, then burning a thousand reasoning tokens retrying until he timed out to abstain."*

### Shot 5 — v1 Token Snowball vs. v2 Flat Budget (1:05 – 1:15, ~10s)
- **Visual**: Flick between **Tab 5** (`v1_s0003` AI Spans climbing to `3.3K` input tokens) and **Tab 6** (`v2_s0004` flat at `~1.4K` across 61 calls) — or show `docs/charts/input_tokens_vs_turn.png`.
- **Narration**:
  > *"Switching from full-transcript memory to a rolling 1,400-token budget flattened our 5.5× input-token snowball, cut average input tokens by 33%, and dropped tool errors to zero."*

### Shot 6 — Closing Lesson (1:15 – 1:22, ~7s)
- **Visual**: Return to the Replay Viewer (`https://canerbyrk29.github.io/nightfall/`) or `docs/charts/tokens_and_latency_comparison.png`.
- **Narration**:
  > *"Best surprise of all: Sentry showed that raising `max_tokens` on a thinking model actually made p95 latency 49% worse. You can replay all four games live at the demo link in the post."*

---

## Where to Place the Video Link in `docs/POST_FINAL.md`

Once uploaded (YouTube, Loom, or DEV video), add one bullet directly under **`## Demo`** in `docs/POST_FINAL.md` right below the Interactive Replay Viewer bullet:

```markdown
## Demo

- **Interactive Replay Viewer (Working Static Demo)**: https://canerbyrk29.github.io/nightfall/
  - Replay 4 real matches (`v2_s0004`, `v1_s0005`, `v1_s0003`, `v2_s0001`) right in your browser, toggle **Detective Mode** to reveal each agent's private thoughts side-by-side with what they said publicly, inspect the live input-token sparkline, and step through every phase.
  - *Note: the "Open in Sentry" links in the viewer point to my private Sentry org, so they require access. The screenshots below show the same traces.*
- **Demo Video (80s Walkthrough — Terminal → Replay Viewer → Sentry)**: <YOUR_VIDEO_URL>
```
