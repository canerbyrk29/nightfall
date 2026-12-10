/* Nightfall Static Replay & Detective Viewer (zero dependencies, zero secrets) */

(function () {
  "use strict";

  const state = {
    manifest: [],
    currentMeta: null,
    rawEvents: [],
    displayEvents: [],
    llmCalls: [],
    players: [],
    orgUrl: "",
    traceId: "",
    gameId: "",
    profile: "v1",
    seed: null,
    gameOver: null,
    detectiveMode: false,
    visibleCount: 0,
    playTimer: null,
  };

  const els = {
    select: document.getElementById("game-select"),
    fileInput: document.getElementById("jsonl-file"),
    detectiveToggle: document.getElementById("detective-toggle"),
    sealedUnlockBtn: document.getElementById("sealed-unlock-btn"),
    metaBadge: document.getElementById("meta-badge"),
    gameTitle: document.getElementById("game-title"),
    gameHighlight: document.getElementById("game-highlight"),
    sentryLinks: document.getElementById("sentry-links"),
    kpiGrid: document.getElementById("kpi-grid"),
    sparkline: document.getElementById("token-sparkline"),
    sparklineStats: document.getElementById("sparkline-stats"),
    rosterGrid: document.getElementById("roster-grid"),
    rosterHint: document.getElementById("roster-hint"),
    timeline: document.getElementById("timeline"),
    btnReset: document.getElementById("btn-reset"),
    btnPrev: document.getElementById("btn-prev"),
    btnPlay: document.getElementById("btn-play"),
    btnNext: document.getElementById("btn-next"),
    btnAll: document.getElementById("btn-all"),
    stepCounter: document.getElementById("step-counter"),
    stepSlider: document.getElementById("step-slider"),
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function buildTraceUrl(orgUrl, traceId) {
    const clean = (orgUrl || "").trim().replace(/\/+$/, "");
    if (!clean || !traceId) return "";
    return `${clean}/explore/traces/trace/${encodeURIComponent(traceId)}/`;
  }

  function buildConversationUrl(orgUrl, gameId) {
    const clean = (orgUrl || "").trim().replace(/\/+$/, "");
    if (!clean || !gameId) return "";
    return `${clean}/explore/agents/conversations/game_${encodeURIComponent(gameId)}/`;
  }

  function setDetectiveMode(enabled) {
    state.detectiveMode = Boolean(enabled);
    document.body.classList.toggle("detective-on", state.detectiveMode);
    document.body.classList.toggle("detective-off", !state.detectiveMode);
    els.detectiveToggle.setAttribute("aria-pressed", String(state.detectiveMode));
    els.detectiveToggle.querySelector(".label").textContent = state.detectiveMode
      ? "Detective Mode: ON"
      : "Detective Mode: OFF";
    els.rosterHint.textContent = state.detectiveMode
      ? "Detective Mode active — all hidden roles & private thoughts revealed"
      : "Roles hidden until revealed (enable Detective Mode to inspect)";
    renderRoster();
    renderTimeline();
  }

  function stopPlayback() {
    if (state.playTimer) {
      clearInterval(state.playTimer);
      state.playTimer = null;
      els.btnPlay.textContent = "\u25B6 Play";
    }
  }

  function parseJsonl(text, metaOverride) {
    stopPlayback();
    const lines = text
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
    const rows = lines.map((line) => JSON.parse(line));

    const start = rows.find((r) => r.kind === "game_start") || {};
    const over = rows.find((r) => r.kind === "game_over") || null;

    state.rawEvents = rows;
    state.llmCalls = rows.filter((r) => r.kind === "llm_call");
    state.players = start.players || [];
    state.orgUrl = start.sentry_org_url || "";
    state.traceId = start.trace_id || (over && over.trace_id) || "";
    state.gameId = start.game_id || (metaOverride && metaOverride.id) || "custom";
    state.profile = start.profile || (metaOverride && metaOverride.profile) || "v1";
    state.seed = start.seed ?? (metaOverride && metaOverride.seed) ?? null;
    state.gameOver = over;
    state.currentMeta = metaOverride || {
      id: state.gameId,
      title: `Nightfall #${state.gameId} (${state.profile} · Seed ${state.seed ?? "?"})`,
      highlight: over ? `${String(over.winner || "").toUpperCase()} — ${over.win_reason || ""}` : "Loaded from local JSONL.",
    };

    // Build chronological story events, attaching preceding LLM latency/tokens where helpful
    const storyKinds = new Set([
      "phase_change",
      "whisper",
      "bite",
      "inspect",
      "protect",
      "dawn_result",
      "speak",
      "accuse",
      "vote",
      "elimination",
      "tool_error",
      "fallback",
      "game_over",
    ]);

    const display = [];
    let lastLlmByActor = {};
    for (const r of rows) {
      if (r.kind === "llm_call" && r.actor) {
        lastLlmByActor[r.actor] = r;
        continue;
      }
      if (!storyKinds.has(r.kind)) continue;
      const enriched = Object.assign({}, r);
      if (r.actor && lastLlmByActor[r.actor]) {
        enriched._llm = lastLlmByActor[r.actor];
      }
      display.push(enriched);
    }

    state.displayEvents = display;
    state.visibleCount = display.length;
    els.stepSlider.max = String(display.length);
    els.stepSlider.value = String(display.length);

    renderHeaderAndTelemetry();
    renderRoster();
    renderTimeline();
  }

  function renderHeaderAndTelemetry() {
    els.metaBadge.textContent = `${state.profile.toUpperCase()} · SEED ${state.seed ?? "?"}`;
    els.metaBadge.className = `profile-pill ${state.profile === "v1" ? "v1" : "v2"}`;
    els.gameTitle.textContent = state.currentMeta.title;
    els.gameHighlight.textContent = state.currentMeta.highlight || "";

    // Sentry links (built purely from public org URL + trace_id/game_id — zero secrets)
    const traceUrl = buildTraceUrl(state.orgUrl, state.traceId);
    const convUrl = buildConversationUrl(state.orgUrl, state.gameId);
    const linksHtml = [];
    if (traceUrl) {
      linksHtml.push(
        `<a class="sentry-link" href="${escapeHtml(traceUrl)}" target="_blank" rel="noopener" title="Points to the author's private Sentry org (requires org access)">Open Trace Waterfall in Sentry &#x2197;</a>`
      );
    }
    if (convUrl) {
      linksHtml.push(
        `<a class="sentry-link" href="${escapeHtml(convUrl)}" target="_blank" rel="noopener" title="Points to the author's private Sentry org (requires org access)">Open Conversation in Sentry &#x2197;</a>`
      );
    }
    if (state.traceId) {
      linksHtml.push(
        `<span class="mono dim" style="font-size:11px;align-self:center;">trace: ${escapeHtml(state.traceId.slice(0, 14))}&hellip;</span>`
      );
    }
    els.sentryLinks.innerHTML = linksHtml.join("");

    const over = state.gameOver || {};
    const calls = state.llmCalls;
    const peakIn = calls.length ? Math.max(...calls.map((c) => c.input_tokens || 0)) : 0;
    const toolErrs = over.total_tool_errors ?? state.rawEvents.filter((r) => r.kind === "tool_error").length;

    els.kpiGrid.innerHTML = `
      <div class="kpi"><span class="k-label">Total Tokens</span><span class="k-val">${Number(over.total_tokens || 0).toLocaleString("en-US")}</span></div>
      <div class="kpi"><span class="k-label">Peak Input / Call</span><span class="k-val ${peakIn > 2000 ? "danger" : "good"}">${peakIn.toLocaleString("en-US")}</span></div>
      <div class="kpi"><span class="k-label">LLM Calls</span><span class="k-val">${over.total_llm_calls ?? calls.length}</span></div>
      <div class="kpi"><span class="k-label">Tool Errors</span><span class="k-val ${toolErrs > 0 ? "danger" : "good"}">${toolErrs}</span></div>
    `;

    renderSparkline(calls);
  }

  function renderSparkline(calls) {
    const svg = els.sparkline;
    if (!calls.length) {
      svg.innerHTML = "";
      els.sparklineStats.textContent = "no llm calls";
      return;
    }

    const inputs = calls.map((c) => c.input_tokens || 0);
    const minVal = Math.min(...inputs);
    const maxVal = Math.max(...inputs);
    const ceiling = Math.max(maxVal, 1600);
    const w = 360;
    const h = 66;
    const padX = 6;
    const padY = 6;

    const points = inputs.map((val, idx) => {
      const x = inputs.length === 1 ? w / 2 : padX + (idx / (inputs.length - 1)) * (w - padX * 2);
      const y = h - padY - (val / ceiling) * (h - padY * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });

    const budgetY = h - padY - (1400 / ceiling) * (h - padY * 2);
    const stroke = state.profile === "v1" ? "#d9384a" : "#38c99a";
    const fill = state.profile === "v1" ? "rgba(217,56,74,0.16)" : "rgba(56,201,154,0.16)";
    const areaPoints = `${padX},${h - padY} ${points.join(" ")} ${w - padX},${h - padY}`;

    svg.innerHTML = `
      <line x1="0" y1="${budgetY.toFixed(1)}" x2="${w}" y2="${budgetY.toFixed(1)}" stroke="#e2b368" stroke-dasharray="4 3" stroke-width="1" opacity="0.7" />
      <polygon points="${areaPoints}" fill="${fill}" />
      <polyline points="${points.join(" ")}" fill="none" stroke="${stroke}" stroke-width="2.2" />
    `;
    const growth = minVal > 0 ? (maxVal / minVal).toFixed(2) : "1.00";
    els.sparklineStats.textContent = `${minVal} \u2192 ${maxVal} (${growth}x)`;
  }

  function getRosterStateAtStep(stepCount) {
    const dead = new Set();
    const revealed = new Set();
    for (let i = 0; i < stepCount; i++) {
      const ev = state.displayEvents[i];
      if (!ev) continue;
      if (ev.kind === "dawn_result" && ev.killed) {
        dead.add(ev.killed);
        revealed.add(ev.killed);
      } else if (ev.kind === "elimination" && ev.target) {
        dead.add(ev.target);
        revealed.add(ev.target);
      } else if (ev.kind === "game_over") {
        for (const p of state.players) revealed.add(p.name);
      }
    }
    return { dead, revealed };
  }

  function renderRoster() {
    const { dead, revealed } = getRosterStateAtStep(state.visibleCount);
    els.rosterGrid.innerHTML = state.players
      .map((p) => {
        const isDead = dead.has(p.name);
        const showRole = state.detectiveMode || revealed.has(p.name);
        const roleClass = showRole ? `role-${p.role}` : "role-unknown";
        const roleText = showRole ? p.role : "???";
        return `
          <div class="villager-card ${isDead ? "dead" : ""}">
            <div class="v-top">
              <span class="v-name">${escapeHtml(p.name)}</span>
              <span class="role-badge ${roleClass}">${escapeHtml(roleText)}</span>
            </div>
            <div class="v-occ">${escapeHtml(p.occupation)} ${isDead ? "&middot; Dead" : "&middot; Alive"}</div>
          </div>
        `;
      })
      .join("");
  }

  function traceAnchorHtml(ev) {
    const url = buildTraceUrl(state.orgUrl, ev.trace_id || state.traceId);
    const llm = ev._llm;
    const stats = llm
      ? `${llm.input_tokens}in/${llm.output_tokens}out &middot; ${(llm.latency_ms / 1000).toFixed(1)}s`
      : "";
    const link = url
      ? `<a class="trace-pill" href="${escapeHtml(url)}" target="_blank" rel="noopener" title="Points to the author's private Sentry org (requires org access)">Sentry &#x2197;</a>`
      : "";
    return `<span>${stats}${stats && link ? " &middot; " : ""}${link}</span>`;
  }

  function rolePillHtml(role, alwaysShow) {
    if (!role) return "";
    if (!alwaysShow && !state.detectiveMode) return "";
    return `<span class="role-badge role-${escapeHtml(role)}">${escapeHtml(role)}</span>`;
  }

  function renderEventRow(ev) {
    if (ev.kind === "phase_change") {
      const ph = String(ev.phase || "");
      const cls = ph.startsWith("night") ? "night" : ph.includes("vote") ? "vote" : "day";
      return `<div class="phase-divider ${cls}">${escapeHtml(ph.replace(/_/g, " "))}</div>`;
    }

    if (ev.kind === "game_over") {
      const winner = String(ev.winner || "draw").toUpperCase();
      return `
        <div class="event-row">
          <div class="card public-card game-over">
            <div class="card-meta">
              <span class="actor-tag">GAME OVER &mdash; ${escapeHtml(winner)} WIN</span>
              ${traceAnchorHtml(ev)}
            </div>
            <p class="card-body"><strong>${escapeHtml(ev.win_reason || "")}</strong> &mdash; ${ev.days_played} day(s), ${ev.total_llm_calls} LLM calls, ${Number(ev.total_tokens || 0).toLocaleString("en-US")} tokens, ${Number(ev.duration_seconds || 0).toFixed(1)}s.</p>
          </div>
        </div>
      `;
    }

    // Night secret events (only visible in Detective Mode)
    if (ev.kind === "whisper" || ev.kind === "bite" || ev.kind === "inspect" || ev.kind === "protect") {
      if (!state.detectiveMode) return "";
      const isCoven = ev.kind === "whisper" || ev.kind === "bite";
      let summary = "";
      if (ev.kind === "whisper") summary = `Whispered to coven: &ldquo;${escapeHtml(ev.public_text)}&rdquo;`;
      if (ev.kind === "bite") summary = `Chose night bite target: <strong>${escapeHtml(ev.target)}</strong>`;
      if (ev.kind === "inspect")
        summary = `Inspected <strong>${escapeHtml(ev.target)}</strong> &rarr; verdict: <strong>${escapeHtml(ev.verdict)}</strong>`;
      if (ev.kind === "protect") summary = `Protected <strong>${escapeHtml(ev.target)}</strong> from bites tonight`;

      return `
        <div class="event-row">
          <div class="card private-card masked">Village sleeps (hidden night action)</div>
          <div class="card private-card ${isCoven ? "coven" : ""}">
            <div class="card-meta">
              <span class="actor-tag">${rolePillHtml(ev.role, true)} ${escapeHtml(ev.actor)} &middot; ${escapeHtml(ev.kind.toUpperCase())}</span>
              ${traceAnchorHtml(ev)}
            </div>
            <p class="card-body">${summary}</p>
            ${ev.private_reasoning ? `<p class="thought-text" style="margin-top:8px;">&ldquo;${escapeHtml(ev.private_reasoning)}&rdquo;</p>` : ""}
          </div>
        </div>
      `;
    }

    if (ev.kind === "tool_error") {
      if (!state.detectiveMode) return "";
      return `
        <div class="event-row">
          <div class="card private-card masked">Hidden internal tool retry</div>
          <div class="card private-card tool-error">
            <div class="card-meta">
              <span class="actor-tag"><span class="error-chip">${escapeHtml(ev.error_type || "ToolError")}</span> ${escapeHtml(ev.agent || ev.actor)} &middot; ${escapeHtml(ev.tool_name)}</span>
              ${traceAnchorHtml(ev)}
            </div>
            <p class="card-body">${escapeHtml(ev.error_message || "")}</p>
            <p class="mono dim" style="font-size:11px;margin:6px 0 0;word-break:break-word;">args: ${escapeHtml(ev.arguments_raw || "")}</p>
          </div>
        </div>
      `;
    }

    if (ev.kind === "fallback") {
      if (!state.detectiveMode) return "";
      return `
        <div class="event-row">
          <div class="card private-card masked">Safe fallback applied</div>
          <div class="card private-card tool-error">
            <div class="card-meta">
              <span class="actor-tag"><span class="error-chip">FALLBACK</span> ${escapeHtml(ev.actor)} &middot; ${escapeHtml(ev.action)}</span>
              ${traceAnchorHtml(ev)}
            </div>
            <p class="card-body">Agent failed to produce a valid tool call within retry budget; applied safe default (${escapeHtml(ev.target || ev.public_text || "abstain")}).</p>
          </div>
        </div>
      `;
    }

    if (ev.kind === "dawn_result") {
      const cls = ev.killed ? "dawn-death" : "dawn-safe";
      return `
        <div class="event-row">
          <div class="card public-card ${cls}">
            <div class="card-meta">
              <span class="actor-tag">DAWN OF DAY ${ev.day}</span>
              ${traceAnchorHtml(ev)}
            </div>
            <p class="card-body"><strong>${escapeHtml(ev.public_text)}</strong></p>
          </div>
          <div class="card private-card masked">${ev.killed ? "Night bite succeeded" : "Doctor save or no kill"}</div>
        </div>
      `;
    }

    if (ev.kind === "elimination") {
      const tally = ev.tally || {};
      const tallyHtml = Object.entries(tally)
        .map(([k, v]) => `<span class="tally-pill">${escapeHtml(k)}: ${v}</span>`)
        .join("");
      return `
        <div class="event-row">
          <div class="card public-card ${ev.target ? "elim-death" : ""}">
            <div class="card-meta">
              <span class="actor-tag">DAY ${ev.day} VOTE RESULT</span>
              ${traceAnchorHtml(ev)}
            </div>
            <p class="card-body"><strong>${escapeHtml(ev.public_text)}</strong></p>
            ${tallyHtml ? `<div class="tally-bars">${tallyHtml}</div>` : ""}
          </div>
          <div class="card private-card masked">Role revealed publicly</div>
        </div>
      `;
    }

    // Public speech, accusation, or vote — paired side-by-side with private reasoning!
    let pubClass = "";
    let pubHeader = escapeHtml(ev.actor || "?");
    let pubBody = "";
    if (ev.kind === "speak") {
      pubHeader = `${rolePillHtml(ev.role, false)} ${escapeHtml(ev.actor)} <span class="dim">&middot; Round ${ev.round || 1}</span>`;
      pubBody = escapeHtml(ev.public_text || "");
    } else if (ev.kind === "accuse") {
      pubClass = "accuse";
      pubHeader = `${rolePillHtml(ev.role, false)} ${escapeHtml(ev.actor)} <span style="color:var(--amber)">ACCUSES ${escapeHtml(ev.target)}</span>`;
      pubBody = escapeHtml(ev.public_text || "");
    } else if (ev.kind === "vote") {
      pubHeader = `${rolePillHtml(ev.role, false)} ${escapeHtml(ev.actor)} <span class="dim">&middot; VOTE</span>`;
      pubBody =
        ev.target === "abstain"
          ? "<em>Abstained from voting.</em>"
          : `Voted to eliminate <strong>${escapeHtml(ev.target)}</strong>.`;
    }

    const privateCard = state.detectiveMode
      ? `
        <div class="card private-card ${ev.role === "vampire" ? "coven" : ""}">
          <div class="card-meta">
            <span class="actor-tag">${rolePillHtml(ev.role, true)} ${escapeHtml(ev.actor)}&rsquo;s Private Mind</span>
            ${traceAnchorHtml(ev)}
          </div>
          <p class="thought-text">${ev.private_reasoning ? `&ldquo;${escapeHtml(ev.private_reasoning)}&rdquo;` : "(no private reasoning recorded)"}</p>
        </div>
      `
      : `<div class="card private-card masked">Private reasoning hidden</div>`;

    return `
      <div class="event-row">
        <div class="card public-card ${pubClass}">
          <div class="card-meta">
            <span class="actor-tag">${pubHeader}</span>
            ${traceAnchorHtml(ev)}
          </div>
          <p class="card-body">${pubBody}</p>
        </div>
        ${privateCard}
      </div>
    `;
  }

  function renderTimeline() {
    const slice = state.displayEvents.slice(0, state.visibleCount);
    els.timeline.innerHTML = slice.map(renderEventRow).join("");
    els.stepCounter.textContent = `${state.visibleCount} / ${state.displayEvents.length}`;
    els.stepSlider.value = String(state.visibleCount);
  }

  async function loadBundledGame(entry) {
    try {
      const res = await fetch(entry.file);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = await res.text();
      parseJsonl(text, entry);
    } catch (err) {
      els.gameTitle.textContent = "Unable to fetch bundled game";
      els.gameHighlight.textContent =
        "Serve viewer/ over HTTP (e.g. `python -m http.server 8000 -d viewer`) or use 'Load JSONL' above to inspect any local game file.";
    }
  }

  async function init() {
    els.detectiveToggle.addEventListener("click", () => setDetectiveMode(!state.detectiveMode));
    els.sealedUnlockBtn.addEventListener("click", () => setDetectiveMode(true));

    els.select.addEventListener("change", () => {
      const found = state.manifest.find((g) => g.id === els.select.value);
      if (found) loadBundledGame(found);
    });

    els.fileInput.addEventListener("change", async (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const text = await file.text();
      parseJsonl(text, null);
    });

    els.btnReset.addEventListener("click", () => {
      stopPlayback();
      state.visibleCount = Math.min(1, state.displayEvents.length);
      renderRoster();
      renderTimeline();
    });

    els.btnPrev.addEventListener("click", () => {
      stopPlayback();
      state.visibleCount = Math.max(0, state.visibleCount - 1);
      renderRoster();
      renderTimeline();
    });

    els.btnNext.addEventListener("click", () => {
      stopPlayback();
      state.visibleCount = Math.min(state.displayEvents.length, state.visibleCount + 1);
      renderRoster();
      renderTimeline();
    });

    els.btnAll.addEventListener("click", () => {
      stopPlayback();
      state.visibleCount = state.displayEvents.length;
      renderRoster();
      renderTimeline();
    });

    els.btnPlay.addEventListener("click", () => {
      if (state.playTimer) {
        stopPlayback();
        return;
      }
      if (state.visibleCount >= state.displayEvents.length) {
        state.visibleCount = 0;
      }
      els.btnPlay.textContent = "\u23F8 Pause";
      state.playTimer = setInterval(() => {
        if (state.visibleCount >= state.displayEvents.length) {
          stopPlayback();
          return;
        }
        state.visibleCount += 1;
        renderRoster();
        renderTimeline();
      }, 650);
    });

    els.stepSlider.addEventListener("input", () => {
      stopPlayback();
      state.visibleCount = Number(els.stepSlider.value);
      renderRoster();
      renderTimeline();
    });

    try {
      const res = await fetch("games/manifest.json");
      const data = await res.json();
      state.manifest = data.games || [];
      els.select.innerHTML = state.manifest
        .map((g) => `<option value="${escapeHtml(g.id)}">${escapeHtml(g.title)}</option>`)
        .join("");
      if (state.manifest.length > 0) {
        await loadBundledGame(state.manifest[0]);
      }
    } catch {
      els.gameTitle.textContent = "Ready to Load a Nightfall Game";
      els.gameHighlight.textContent =
        "Open viewer/ over HTTP (`python -m http.server 8000 -d viewer`) to browse bundled matches, or click 'Load JSONL' to pick any local runs/<game_id>/game.jsonl file.";
    }
  }

  init();
})();
