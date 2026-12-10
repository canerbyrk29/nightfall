# Post Polish Summary & Data Verification Audit (`docs/POST_CHANGES.md`)

All metrics below were re-verified directly against the local run logs (`runs/v1_s0001..v1_s0005/game.jsonl` and `runs/v2_s0001..v2_s0005/game.jsonl`) on 2026-12-10.

---

## 1. Number Verification Table (Local JSONL Logs vs. Post)

| Claim | Value in Original Post | Value from Local Data | Status |
|---|---|---|---|
| v1 LLM calls (seeds 1–5) | `124` | `124` | **OK** |
| v1 total tokens (seeds 1–5) | `272,639` | `272,639` (`193,399` in + `79,240` out) | **OK** |
| v1 avg total tokens / game | `54,528` | `54,527.8` | **OK** |
| v1 avg / p95 latency per LLM call | `12.3s` / `18.8s` (`12,320 ms` / `18,847 ms`) | `12,320.2 ms` / `18,847.3 ms` | **OK** |
| v1 avg game duration | `305.6s` | `305.61s` (`1,528.04s` total) | **OK** |
| v1 reasoning tokens / output tokens | `56,416` of `79,240` (`71.2%`) | `56,416` of `79,240` (`71.20%`) | **OK** |
| v1 avg reasoning tokens / call | `455` | `455.0` | **OK** |
| `v1_s0003` input token snowball | `617 → 3,385` (`5.49×`), `80,713` total tokens | `617 → 3,385` (`5.49×`), `80,713` total tokens (`31` calls) | **OK** |
| v1 free-text tool bypasses overall | `41 / 124` (`33.1%`) | `41 / 124` (`33.06%`) | **OK** |
| v1 Day Discussion tool bypass share | `~79%` *(had divided 41 total bypasses by 52 discussion calls)* | **`38 / 52` (`73.1%`)** *(other 3 `stop` 0-tool calls occurred outside discussion)* | **FIXED** |
| v1 `accuse` tool calls | `0` | `0` | **OK** |
| v1 `finish_reason="length"` truncations | `8 / 124` (`6.5%`), `20,921` tokens, `153.8s` (`~10%`) | `8 / 124` (`6.45%`), `20,921` tokens, `153.85s` (`10.07%` of batch wall time) | **OK** |
| `v1_s0005` `Villager:Tomas` `SelfVote` | `719` then `1,002` reasoning tokens, `5,867` tokens, `35.7s` | Attempt 1: `719` rt / `2,767` tok / `16.89s`; Attempt 2: `1,002` rt / `3,100` tok / `18.85s` → `5,867` tok / `35.74s` | **OK** |
| v2 LLM calls (seeds 1–5) | `147` | `147` | **OK** |
| v2 avg input tokens / call & delta | `1,050.8` (`-32.6%`) | `1,050.8` (`-32.63%`) | **OK** |
| v2 peak input tokens / call & delta | `1,440` (`-57.5%`) | `1,440` (`-57.46%`) | **OK** |
| v2 avg total tokens / game & delta | `47,425` (`-13.0%`) | `47,425.4` (`-13.03%`) | **OK** |
| Matched 1-day seeds token delta | `–30% to –42%` *(omitted seed 2)* | **`–14.2% to –42.1%`** *(seed 1: `-42.1%`, seed 2: `-14.2%`, seed 5: `-29.8%`)* | **FIXED** |
| v2 free-text tool bypasses | `0.0%` (`0 / 147`) | `0.00%` (`0 / 147` LLM calls) | **OK** (denominator clarified) |
| v2 `accuse` tool calls | `8` | `8` | **OK** |
| v1 vs v2 tool error rate | `1.33%` (`1 / 75`) → `0.00%` (`0 / 137`) | `1 / 75` (`1.33%`) → `0 / 137` (`0.00%` of tool calls) | **OK** (denominator clarified) |
| v2 avg / p95 latency per LLM call | `10,662 ms` (`-13.5%`) / `28,070 ms` (`+48.9%`) | `10,661.7 ms` (`-13.46%`) / `28,069.7 ms` (`+48.93%`) | **OK** |
| `v2_s0004` stats | `61` calls, `3` days, peak `1,421`, Call #61 `1,254` | `61` calls, `3` days, min `630`, max `1,421`, last `1,254`, `105,292` total tokens | **OK** |
| v2 reasoning token share | `79.1%` | `65,338 / 82,653` = `79.05%` | **OK** |
| v2 `finish_reason="length"` truncations | `6.8%` | `10 / 147` (`6.80%`, `25,858` tokens, `281.6s`) | **OK** |
| `v2_s0004` span count in Sentry waterfall heading | `241 Spans` | Confirmed visually in `docs/screenshots/07_sentry_trace_waterfall_v2_s0004.png` | **NEEDS MANUAL CHECK IN SENTRY** *(confirm if you re-inspect the live waterfall)* |
| `v1_s0005` retry quote (`"Oh, I made a mistake..."`) | Quoted from Sentry `game_v1_s0005` screenshot | Not stored in local `game.jsonl` (only native model `<think>` in Sentry `gen_ai.output.messages`), visible in `docs/screenshots/11_sentry_failed_tool_selfvote_v1_s0005.png` | **NEEDS MANUAL CHECK IN SENTRY** *(visible directly in screenshot #11)* |

---

## 2. Summary of Edits Made in `docs/POST_FINAL.md`

1. **Added TL;DR** right below the challenge attribution line (3 crisp sentences, all verified numbers).
2. **Added concrete "Catching a Vampire Lie in the Traces" subsection** at the top of *What the Traces Showed* using a verbatim turn from `runs/v2_s0004/game.jsonl` (`day_3_discussion`, Round 2, `Vampire:Tomas` accusing `Villager:Elias` right after admitting in private *"Mara died anyway from my bite"*), plus where it appears in Sentry (`gen_ai.chat` `reasoning` vs. `text` parts and Conversations `Thinking...`).
3. **Fixed two minor numerical inaccuracies** caught during verification:
   - Day Discussion tool-bypass share corrected from `~79%` to **`38 / 52 (73.1%)`**.
   - Matched 1-day seeds token reduction range corrected from `–30% to –42%` to **`–14.2% to –42.1%`** so seed 2 (`-14.2%`) is honestly included alongside seed 1 (`-42.1%`) and seed 5 (`-29.8%`).
4. **Refined Honest Negative Result** to note that automated keyword checks found `0%` explicit `THOUGHTS:` / `"as a vampire"` role leaks, while manual log reading caught one subtle slip in `v2_s0003` (`Vampire:Mara` saying *"the two of us struck together last night"*).
5. **Softened Sentry SDK trace-ID wording** to pure observation (`"In my harness, all 5 sequential v1 batch games ended up under a single trace ID..."`) without making an uncited claim about SDK internals.
6. **Added private Sentry org note** under **Demo** (*"Note: the 'Open in Sentry' links in the viewer point to my private Sentry org, so they require access. The screenshots below show the same traces."*) AND added matching tooltips + footer text in `viewer/index.html` and `viewer/app.js`.
7. **Fixed small inconsistencies**:
   - Labeled `game_v1_s42` clearly in **Bonus** as `(early calibration run, seed 42)` distinct from the seeds 1–5 benchmark.
   - Clarified LM Studio URL as configured via `LMSTUDIO_BASE_URL` in `.env` / `config/default.yaml` (`http://localhost:5529/v1` in local setup).
   - Explicitly labeled denominators in prose and table (`LLM calls` for `41/124` and `0/147`; `tool calls` for `1/75` and `0/137`).
   - Replaced `**\$0**` with `**$0**` for clean DEV.to rendering.
8. **Preserved all 14 existing image links verbatim** (none removed or broken).

---

## 3. Repository & Viewer Security Check Results

- **`git grep -n "ingest.sentry.io"`**:
  - `README.md:93`: generic documentation placeholder `https://<key>@<org>.ingest.sentry.io/<project>`
  - `tests/test_telemetry.py:109, 247`: dummy unit-test DSN `https://public@example.ingest.sentry.io/123456` (with `transport=lambda envelope: None`)
  - **0 real DSNs found.**
- **`git grep -n "ingest.de.sentry.io"`**: **0 matches.**
- **`git log --all -p -S "ingest.de.sentry.io"`**: **0 commits** — your real Sentry DSN was **never committed anywhere in git history**. No key rotation is needed.
- **`.env` tracking (`git ls-files | grep -i env`)**: Only `.env.example` is tracked. `.env` is listed in `.gitignore` and untracked.
- **`viewer/` & bundled `viewer/games/*.jsonl` scan**:
  - **0 DSNs**, **0 auth tokens** (`sntry_`, `ghp_`, `sk-`), **0 Windows/local filesystem paths** (`C:\`, `Users\`).
  - Only expected public Sentry org URL (`https://caner-bayrak.sentry.io`) appears in `sentry_org_url` (which now carries a clear private-org tooltip & footer note).
