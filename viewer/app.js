/* Nightfall Static Replay & Detective Viewer (zero dependencies, zero secrets) */

(function () {
  "use strict";

  const SENTRY_TOOLTIP =
    "Private Sentry org link — full span & token data is mirrored right here in Detective’s Dossier.";
  const TIP_STORAGE_KEY = "nightfall_judge_tip_dismissed_v1";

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
    detectiveMode: true,
    activeFilter: "all",
    visibleCount: 0,
    playTimer: null,
    pendingJumpMoment: null,
    toastTimer: null,
  };

  const els = {
    select: document.getElementById("game-select"),
    fileInput: document.getElementById("jsonl-file"),
    detectiveToggle: document.getElementById("detective-toggle"),
    sealedUnlockBtn: document.getElementById("sealed-unlock-btn"),
    judgeGuideBtn: document.getElementById("judge-guide-btn"),
    guideModal: document.getElementById("judge-guide-modal"),
    guideCloseBtn: document.getElementById("guide-close-btn"),
    guideDoneBtn: document.getElementById("guide-done-btn"),
    guideEnableDetectiveBtn: document.getElementById("guide-enable-detective"),
    onboardingTip: document.getElementById("onboarding-tip"),
    tipOpenGuide: document.getElementById("tip-open-guide"),
    tipDismiss: document.getElementById("tip-dismiss"),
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
    keyMomentsList: document.getElementById("key-moments-list"),
    filterPills: document.getElementById("filter-pills"),
    filterCount: document.getElementById("filter-count"),
    actCards: Array.from(document.querySelectorAll(".act-card")),
    btnReset: document.getElementById("btn-reset"),
    btnPrev: document.getElementById("btn-prev"),
    btnPlay: document.getElementById("btn-play"),
    btnNext: document.getElementById("btn-next"),
    btnAll: document.getElementById("btn-all"),
    stepCounter: document.getElementById("step-counter"),
    stepSlider: document.getElementById("step-slider"),
    toast: document.getElementById("detective-toast"),
    toastMessage: document.getElementById("toast-message"),
    toastEnableBtn: document.getElementById("toast-enable-btn"),
    toastCloseBtn: document.getElementById("toast-close-btn"),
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

  function hideToast() {
    if (state.toastTimer) {
      clearTimeout(state.toastTimer);
      state.toastTimer = null;
    }
    els.toast.classList.add("hidden");
  }

  function showDetectiveToast(message, moment) {
    state.pendingJumpMoment = moment || null;
    els.toastMessage.innerHTML = message;
    els.toast.classList.remove("hidden");
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(hideToast, 7500);
  }

  function openGuideModal() {
    els.guideModal.classList.remove("hidden");
    els.guideEnableDetectiveBtn.style.display = state.detectiveMode ? "none" : "inline-flex";
    els.guideCloseBtn.focus();
  }

  function closeGuideModal() {
    els.guideModal.classList.add("hidden");
  }

  function initOnboardingTip() {
    try {
      if (localStorage.getItem(TIP_STORAGE_KEY) === "1") {
        els.onboardingTip.classList.add("hidden");
        return;
      }
    } catch {
      // Ignore storage errors in restricted contexts
    }
    els.onboardingTip.classList.remove("hidden");
  }

  function dismissOnboardingTip() {
    els.onboardingTip.classList.add("hidden");
    try {
      localStorage.setItem(TIP_STORAGE_KEY, "1");
    } catch {
      // Ignore storage errors
    }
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
    if (state.detectiveMode) hideToast();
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
    hideToast();
    document.body.classList.remove("is-loading");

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
    state.activeFilter = "all";
    syncFilterPills();
    syncActCards();
    els.stepSlider.max = String(display.length);
    els.stepSlider.value = String(display.length);

    renderHeaderAndTelemetry();
    renderRoster();
    renderKeyMoments();
    renderTimeline();
  }

  function syncActCards() {
    els.actCards.forEach((btn) => {
      const matchProf = btn.getAttribute("data-act-profile");
      btn.classList.toggle("active", matchProf === state.profile);
    });
  }

  function syncFilterPills() {
    if (!els.filterPills) return;
    els.filterPills.querySelectorAll(".filter-pill").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-filter") === state.activeFilter);
    });
  }

  function matchesFilter(ev) {
    if (state.activeFilter === "all") return true;
    if (ev.kind === "game_over") return true;
    if (state.activeFilter === "anomalies") {
      return (
        ev.kind === "tool_error" ||
        ev.kind === "fallback" ||
        Boolean(ev._llm && ev._llm.attempt > 1)
      );
    }
    if (state.activeFilter === "votes") {
      return ev.kind === "accuse" || ev.kind === "vote" || ev.kind === "elimination";
    }
    if (state.activeFilter === "night") {
      return (
        ev.kind === "whisper" ||
        ev.kind === "bite" ||
        ev.kind === "inspect" ||
        ev.kind === "protect" ||
        ev.kind === "dawn_result"
      );
    }
    return true;
  }

  function computeKeyMoments() {
    const evs = state.displayEvents;
    const moments = [];

    if (state.gameId === "v2_s0004") {
      const n1Save = evs.findIndex((e) => e.phase === "night_1" && e.kind === "protect");
      const d1Dawn = evs.findIndex((e) => e.phase === "dawn_1" && e.kind === "dawn_result");
      const d2Fallback = evs.findIndex((e) => e.phase === "day_2_vote" && e.kind === "fallback");
      const d2Elim = evs.findIndex((e) => e.phase === "day_2_vote" && e.kind === "elimination");
      const d3Betrayal = evs.reduce(
        (acc, e, i) => (e.phase === "day_3_discussion" && e.kind === "accuse" && e.actor === "Tomas" ? i : acc),
        -1
      );

      if (n1Save >= 0) {
        moments.push({
          label: "Night 1: Doctor Save",
          detectiveIdx: n1Save,
          publicIdx: d1Dawn >= 0 ? d1Dawn : n1Save,
          tone: "safe",
          needsDetective: true,
          tip: "Doctor Mara protected Elias on Night 1. Enable Detective Mode to see her hidden night protection & reasoning.",
        });
      }
      if (d2Fallback >= 0) {
        const lat = evs[d2Fallback]._llm ? `${(evs[d2Fallback]._llm.latency_ms / 1000).toFixed(1)}s` : "28.1s";
        moments.push({
          label: `Day 2: Tool Fallback (${lat})`,
          detectiveIdx: d2Fallback,
          publicIdx: d2Fallback,
          tone: "anomaly",
          needsDetective: true,
          tip: "Mara burned 1,536 reasoning tokens across 3 retries and fell back to abstain. Enable Detective Mode to inspect the Sentry anomaly card.",
        });
      }
      if (d2Elim >= 0) {
        moments.push({
          label: "Day 2: Vampire Caught",
          detectiveIdx: d2Elim,
          publicIdx: d2Elim,
          tone: "safe",
          needsDetective: false,
          tip: "The village eliminated Vampire Viktor on Day 2.",
        });
      }
      if (d3Betrayal >= 0) {
        moments.push({
          label: "Day 3: Final Betrayal",
          detectiveIdx: d3Betrayal,
          publicIdx: d3Betrayal,
          tone: "betrayal",
          needsDetective: true,
          tip: "Vampire Tomas privately admits he bit Doctor Mara while framing Elias publicly. Enable Detective Mode to compare his Private Mind side-by-side.",
        });
      }
      return moments;
    }

    if (state.gameId === "v3_s0004") {
      const n1Save = evs.findIndex((e) => e.phase === "night_1" && e.kind === "protect");
      const d1Dawn = evs.findIndex((e) => e.phase === "dawn_1" && e.kind === "dawn_result");
      const rescueIdx = evs.findIndex((e) => e._llm && e._llm.attempt > 1);
      const accuseIdx = evs.findIndex((e) => e.kind === "accuse");
      const n2Whisper = evs.findIndex((e) => e.phase === "night_2" && e.kind === "whisper" && e._llm && e._llm.attempt > 1);

      if (n1Save >= 0) {
        moments.push({
          label: "Night 1: Doctor Save (1.9s)",
          detectiveIdx: n1Save,
          publicIdx: d1Dawn >= 0 ? d1Dawn : n1Save,
          tone: "safe",
          needsDetective: true,
          tip: "Doctor Mara protects Night 1 in under 2s with reasoning_effort='none'. Enable Detective Mode to inspect the hidden night action.",
        });
      }
      if (rescueIdx >= 0) {
        const lat = evs[rescueIdx]._llm ? `${(evs[rescueIdx]._llm.latency_ms / 1000).toFixed(1)}s` : "2.3s";
        moments.push({
          label: `Day 1: Retry Rescue (${lat})`,
          detectiveIdx: rescueIdx,
          publicIdx: rescueIdx,
          tone: "safe",
          needsDetective: true,
          tip: "Attempt 1 (effort=low) truncated at 1,024 tokens, so v3 automatically downgraded Attempt 2 to effort=none and succeeded in ~2.3s with zero fallback!",
        });
      }
      if (accuseIdx >= 0) {
        moments.push({
          label: "Day 1: Seer Accused",
          detectiveIdx: accuseIdx,
          publicIdx: accuseIdx,
          tone: "betrayal",
          needsDetective: false,
          tip: "Villager Ines formally accuses Seer Lucia using the accuse tool.",
        });
      }
      if (n2Whisper >= 0) {
        moments.push({
          label: "Night 2: Coven Rescue (2.0s)",
          detectiveIdx: n2Whisper,
          publicIdx: n2Whisper,
          tone: "betrayal",
          needsDetective: true,
          tip: "Vampire Viktor's Night 2 whisper truncated on Attempt 1 (19.4s) and auto-rescued on Attempt 2 in 2.0s (effort=none). Enable Detective Mode to see it.",
        });
      }
      return moments;
    }

    if (state.gameId === "v1_s0005") {
      const dawn1 = evs.findIndex((e) => e.kind === "dawn_result");
      const selfVote = evs.findIndex((e) => e.kind === "tool_error");
      const fb = evs.findIndex((e) => e.kind === "fallback");
      const elim = evs.findIndex((e) => e.kind === "elimination");
      if (dawn1 >= 0) {
        moments.push({ label: "Dawn 1: Seer Killed", detectiveIdx: dawn1, publicIdx: dawn1, tone: "betrayal", needsDetective: false });
      }
      if (selfVote >= 0) {
        moments.push({
          label: "Day 1: SelfVote Error",
          detectiveIdx: selfVote,
          publicIdx: selfVote,
          tone: "anomaly",
          needsDetective: true,
          tip: "Villager Tomas tried to vote for himself (Sentry error.type: SelfVote). Enable Detective Mode to inspect the error span.",
        });
      }
      if (fb >= 0) {
        moments.push({
          label: "Day 1: Retry Fallback (18.8s)",
          detectiveIdx: fb,
          publicIdx: fb,
          tone: "anomaly",
          needsDetective: true,
          tip: "Tomas's retry truncated at 1,024 tokens and fell back to abstain. Enable Detective Mode to inspect.",
        });
      }
      if (elim >= 0) {
        moments.push({ label: "Day 1: Vote Result", detectiveIdx: elim, publicIdx: elim, tone: "betrayal", needsDetective: false });
      }
      return moments;
    }

    // Generic dynamic key moments for v1_s0003, v2_s0001, and any uploaded JSONL
    const firstProtect = evs.findIndex((e) => e.kind === "protect");
    const firstDawn = evs.findIndex((e) => e.kind === "dawn_result");
    const firstAnomaly = evs.findIndex((e) => e.kind === "tool_error" || e.kind === "fallback");
    const firstAccuse = evs.findIndex((e) => e.kind === "accuse");
    const firstElim = evs.findIndex((e) => e.kind === "elimination");
    const gameOverIdx = evs.findIndex((e) => e.kind === "game_over");

    if (firstDawn >= 0) {
      const saved = !evs[firstDawn].killed;
      moments.push({
        label: saved ? "Night 1: Doctor Save" : `Dawn 1: ${evs[firstDawn].killed} Fallen`,
        detectiveIdx: saved && firstProtect >= 0 ? firstProtect : firstDawn,
        publicIdx: firstDawn,
        tone: saved ? "safe" : "betrayal",
        needsDetective: saved,
        tip: "Enable Detective Mode to reveal the hidden night actions behind Dawn 1.",
      });
    }
    if (firstAnomaly >= 0) {
      moments.push({
        label: evs[firstAnomaly].kind === "tool_error" ? `Tool Error: ${evs[firstAnomaly].error_type}` : "Tool Fallback",
        detectiveIdx: firstAnomaly,
        publicIdx: firstAnomaly,
        tone: "anomaly",
        needsDetective: true,
        tip: "Enable Detective Mode to inspect this Sentry anomaly card.",
      });
    }
    if (firstAccuse >= 0) {
      moments.push({
        label: `Day ${evs[firstAccuse].day}: ${evs[firstAccuse].actor} Accuses`,
        detectiveIdx: firstAccuse,
        publicIdx: firstAccuse,
        tone: "betrayal",
        needsDetective: true,
        tip: "Enable Detective Mode to compare the public accusation against private reasoning.",
      });
    }
    if (firstElim >= 0) {
      moments.push({
        label: `Day ${evs[firstElim].day}: Vote Result`,
        detectiveIdx: firstElim,
        publicIdx: firstElim,
        tone: "betrayal",
        needsDetective: false,
      });
    }
    if (gameOverIdx >= 0 && moments.length < 3) {
      moments.push({
        label: "Game Over",
        detectiveIdx: gameOverIdx,
        publicIdx: gameOverIdx,
        tone: "betrayal",
        needsDetective: false,
      });
    }

    return moments.slice(0, 4);
  }

  function jumpToMoment(moment) {
    stopPlayback();
    const targetIdx = state.detectiveMode ? moment.detectiveIdx : moment.publicIdx;
    if (targetIdx < 0 || targetIdx >= state.displayEvents.length) return;

    let needsRender = false;
    if (state.activeFilter !== "all") {
      state.activeFilter = "all";
      syncFilterPills();
      needsRender = true;
    }
    if (state.visibleCount <= targetIdx) {
      state.visibleCount = Math.min(state.displayEvents.length, targetIdx + 2);
      renderRoster();
      needsRender = true;
    }
    if (needsRender) {
      renderTimeline();
    }

    const rowEl = els.timeline.querySelector(`[data-event-idx="${targetIdx}"]`);
    if (rowEl) {
      rowEl.classList.remove("moment-highlight");
      void rowEl.offsetWidth; // trigger reflow for repeat animations
      rowEl.classList.add("moment-highlight");
      rowEl.scrollIntoView({ behavior: "smooth", block: "center" });
    }

    if (!state.detectiveMode && moment.needsDetective) {
      showDetectiveToast(
        `<strong>${escapeHtml(moment.label)}</strong> &mdash; ${escapeHtml(
          moment.tip || "Turn on Detective Mode to see the hidden reasoning and Sentry trace details for this moment."
        )}`,
        moment
      );
    }
  }

  function renderKeyMoments() {
    const moments = computeKeyMoments();
    els.keyMomentsList.innerHTML = "";
    for (const m of moments) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `moment-pill tone-${m.tone}`;
      btn.innerHTML = `<span class="moment-dot" aria-hidden="true"></span><span>${escapeHtml(m.label)}</span>`;
      btn.addEventListener("click", () => jumpToMoment(m));
      els.keyMomentsList.appendChild(btn);
    }
  }

  function renderHeaderAndTelemetry() {
    els.metaBadge.textContent = `${state.profile.toUpperCase()} · SEED ${state.seed ?? "?"}`;
    els.metaBadge.className = `profile-pill ${state.profile === "v1" ? "v1" : "v2"}`;
    els.gameTitle.textContent = state.currentMeta.title;
    els.gameHighlight.textContent = state.currentMeta.highlight || "";

    const traceUrl = buildTraceUrl(state.orgUrl, state.traceId);
    const convUrl = buildConversationUrl(state.orgUrl, state.gameId);
    const linksHtml = [];
    if (traceUrl) {
      linksHtml.push(
        `<a class="sentry-link has-tooltip" href="${escapeHtml(traceUrl)}" target="_blank" rel="noopener" data-tooltip="${escapeHtml(SENTRY_TOOLTIP)}">Open Trace Waterfall in Sentry &#x2197;</a>`
      );
    }
    if (convUrl) {
      linksHtml.push(
        `<a class="sentry-link has-tooltip" href="${escapeHtml(convUrl)}" target="_blank" rel="noopener" data-tooltip="${escapeHtml(SENTRY_TOOLTIP)}">Open Conversation in Sentry &#x2197;</a>`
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
    const effortTag = llm && llm.reasoning_effort ? ` &middot; effort=${escapeHtml(llm.reasoning_effort)}` : "";
    const rescueTag = llm && llm.attempt > 1 ? ` &middot; retry#${llm.attempt}` : "";
    const stats = llm
      ? `${llm.input_tokens}in/${llm.output_tokens}out &middot; ${(llm.latency_ms / 1000).toFixed(1)}s${effortTag}${rescueTag}`
      : "";
    const link = url
      ? `<a class="trace-pill has-tooltip" href="${escapeHtml(url)}" target="_blank" rel="noopener" data-tooltip="${escapeHtml(SENTRY_TOOLTIP)}">Sentry &#x2197;</a>`
      : "";
    return `<span>${stats}${stats && link ? " &middot; " : ""}${link}</span>`;
  }

  function rolePillHtml(role, alwaysShow) {
    if (!role) return "";
    if (!alwaysShow && !state.detectiveMode) return "";
    return `<span class="role-badge role-${escapeHtml(role)}">${escapeHtml(role)}</span>`;
  }

  function renderEventRow(ev, idx) {
    if (ev.kind === "phase_change") {
      const ph = String(ev.phase || "");
      const cls = ph.startsWith("night") ? "night" : ph.includes("vote") ? "vote" : "day";
      return `<div class="phase-divider ${cls}" data-event-idx="${idx}">${escapeHtml(ph.replace(/_/g, " "))}</div>`;
    }

    if (ev.kind === "game_over") {
      const winner = String(ev.winner || "draw").toUpperCase();
      return `
        <div class="event-row" data-event-idx="${idx}">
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
        <div class="event-row" data-event-idx="${idx}">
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
      if (!state.detectiveMode) {
        return `
          <div class="event-row" data-event-idx="${idx}">
            <div class="card private-card masked">Hidden internal tool retry</div>
            <div class="card private-card masked masked-anomaly">
              <span class="anomaly-pill">Sentry Anomaly Caught</span>
              <span>Enable Detective Mode (D) to inspect tool error</span>
            </div>
          </div>
        `;
      }
      return `
        <div class="event-row" data-event-idx="${idx}">
          <div class="card private-card masked">Hidden internal tool retry</div>
          <div class="card private-card tool-error anomaly-card">
            <div class="anomaly-banner">
              <span class="anomaly-pill">Sentry Anomaly Caught</span>
              <span class="mono dim" style="font-size:10px;">execute_tool status: error</span>
            </div>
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
      if (!state.detectiveMode) {
        return `
          <div class="event-row" data-event-idx="${idx}">
            <div class="card private-card masked">Safe fallback applied</div>
            <div class="card private-card masked masked-anomaly">
              <span class="anomaly-pill">Sentry Anomaly Caught</span>
              <span>Enable Detective Mode (D) to inspect fallback trace</span>
            </div>
          </div>
        `;
      }
      const llm = ev._llm;
      const reasonDetail =
        llm && llm.finish_reason === "length"
          ? `Model hit max_tokens (${llm.output_tokens} out / ${llm.reasoning_tokens ?? "?"} reasoning, ${(llm.latency_ms / 1000).toFixed(1)}s) without emitting a valid tool call.`
          : "Agent failed to produce a valid tool call within retry budget.";
      return `
        <div class="event-row" data-event-idx="${idx}">
          <div class="card private-card masked">Safe fallback applied</div>
          <div class="card private-card tool-error anomaly-card">
            <div class="anomaly-banner">
              <span class="anomaly-pill">Sentry Anomaly Caught</span>
              <span class="mono dim" style="font-size:10px;">silent retry exhaustion &rarr; safe default</span>
            </div>
            <div class="card-meta">
              <span class="actor-tag"><span class="error-chip">FALLBACK</span> ${rolePillHtml(ev.role, true)} ${escapeHtml(ev.actor)} &middot; ${escapeHtml(ev.action)}</span>
              ${traceAnchorHtml(ev)}
            </div>
            <p class="card-body">${escapeHtml(reasonDetail)} Applied safe default: <strong>${escapeHtml(ev.target || ev.public_text || "abstain")}</strong>.</p>
          </div>
        </div>
      `;
    }

    if (ev.kind === "dawn_result") {
      const cls = ev.killed ? "dawn-death" : "dawn-safe";
      return `
        <div class="event-row" data-event-idx="${idx}">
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
        <div class="event-row" data-event-idx="${idx}">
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
      <div class="event-row" data-event-idx="${idx}">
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
    const filteredPairs = [];
    for (let idx = 0; idx < slice.length; idx++) {
      if (matchesFilter(slice[idx])) {
        filteredPairs.push([slice[idx], idx]);
      }
    }

    if (filteredPairs.length === 0 && state.activeFilter !== "all") {
      els.timeline.innerHTML =
        `<div class="filter-empty">No events match this filter in <strong>${escapeHtml(state.gameId)}</strong>. Try switching to another Act above (e.g. Act 1 for SelfVote, Act 2 for Fallback, Act 3 for Retry Rescues) or click <strong>All Events</strong>.</div>`;
    } else {
      els.timeline.innerHTML = filteredPairs.map(([ev, idx]) => renderEventRow(ev, idx)).join("");
    }

    els.stepCounter.textContent = `${state.visibleCount} / ${state.displayEvents.length}`;
    els.stepSlider.value = String(state.visibleCount);
    if (els.filterCount) {
      els.filterCount.textContent =
        state.activeFilter === "all"
          ? ""
          : `Showing ${filteredPairs.length} of ${slice.length} events`;
    }
  }

  function stepBy(delta) {
    stopPlayback();
    const next = Math.max(0, Math.min(state.displayEvents.length, state.visibleCount + delta));
    if (next === state.visibleCount) return;
    state.visibleCount = next;
    renderRoster();
    renderTimeline();
  }

  async function loadBundledGame(entry) {
    try {
      const res = await fetch(entry.file);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = await res.text();
      parseJsonl(text, entry);
    } catch (err) {
      document.body.classList.remove("is-loading");
      els.gameTitle.textContent = "Unable to fetch bundled game";
      els.gameHighlight.textContent =
        "Serve viewer/ over HTTP (e.g. `python -m http.server 8000 -d viewer`) or use 'Load JSONL' above to inspect any local game file.";
    }
  }

  function bindKeyboardShortcuts() {
    document.addEventListener("keydown", (e) => {
      const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;

      const modalOpen = !els.guideModal.classList.contains("hidden");

      if (e.key === "Escape") {
        if (modalOpen) closeGuideModal();
        hideToast();
        return;
      }

      if (e.key === "?") {
        e.preventDefault();
        if (modalOpen) closeGuideModal();
        else openGuideModal();
        return;
      }

      if (modalOpen) return;

      if (e.key === "d" || e.key === "D") {
        e.preventDefault();
        setDetectiveMode(!state.detectiveMode);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        stepBy(-1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        stepBy(1);
      }
    });
  }

  async function init() {
    initOnboardingTip();
    bindKeyboardShortcuts();

    els.detectiveToggle.addEventListener("click", () => setDetectiveMode(!state.detectiveMode));
    els.sealedUnlockBtn.addEventListener("click", () => setDetectiveMode(true));

    els.judgeGuideBtn.addEventListener("click", openGuideModal);
    els.tipOpenGuide.addEventListener("click", openGuideModal);
    els.tipDismiss.addEventListener("click", dismissOnboardingTip);
    els.guideCloseBtn.addEventListener("click", closeGuideModal);
    els.guideDoneBtn.addEventListener("click", closeGuideModal);
    els.guideEnableDetectiveBtn.addEventListener("click", () => {
      setDetectiveMode(true);
      closeGuideModal();
    });
    els.guideModal.addEventListener("click", (e) => {
      if (e.target === els.guideModal) closeGuideModal();
    });

    els.toastCloseBtn.addEventListener("click", hideToast);
    els.toastEnableBtn.addEventListener("click", () => {
      const pending = state.pendingJumpMoment;
      setDetectiveMode(true);
      if (pending) jumpToMoment(pending);
    });

    els.select.addEventListener("change", () => {
      const found = state.manifest.find((g) => g.id === els.select.value);
      if (found) loadBundledGame(found);
    });

    els.actCards.forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.getAttribute("data-act-game");
        const found = state.manifest.find((g) => g.id === targetId);
        if (found) {
          els.select.value = found.id;
          loadBundledGame(found);
        }
      });
    });

    if (els.filterPills) {
      els.filterPills.addEventListener("click", (e) => {
        const btn = e.target.closest(".filter-pill");
        if (!btn) return;
        state.activeFilter = btn.getAttribute("data-filter") || "all";
        if (state.activeFilter === "night" && !state.detectiveMode) {
          setDetectiveMode(true);
        }
        syncFilterPills();
        renderTimeline();
      });
    }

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

    els.btnPrev.addEventListener("click", () => stepBy(-1));
    els.btnNext.addEventListener("click", () => stepBy(1));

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
      document.body.classList.remove("is-loading");
      els.gameTitle.textContent = "Ready to Load a Nightfall Game";
      els.gameHighlight.textContent =
        "Open viewer/ over HTTP (`python -m http.server 8000 -d viewer`) to browse bundled matches, or click 'Load JSONL' to pick any local runs/<game_id>/game.jsonl file.";
    }
  }

  init();
})();
