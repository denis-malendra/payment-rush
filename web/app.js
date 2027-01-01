"use strict";

const byId = id => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";

const onlinePanel = byId("online-panel");
const terminalPanel = byId("terminal-panel");
const consoleEl = byId("console");
const asciiWrapper = byId("ascii-wrapper");
const screenEl = byId("screen");
const outputEl = byId("output");
const actionsEl = byId("actions");
const statusEl = byId("status");
const retryBtn = byId("load-retry");
const loadingRetryBtn = byId("loading-retry-btn");
const loadingTerminalLink = byId("loading-terminal-link");
const loadingSpinner = byId("loading-spinner");
const loadingTextEl = byId("loading-text");
const loadingDetailEl = byId("loading-detail");
const loadingErrorActions = byId("loading-error-actions");
const saveToggleBtn = byId("save-toggle");
const saveRetryBtn = document.createElement("button");
saveRetryBtn.type = "button";
saveRetryBtn.textContent = "Retry storage";
saveRetryBtn.hidden = true;
saveToggleBtn.after(saveRetryBtn);
const clearHistoryBtn = byId("clear-history-btn");
const soundToggleBtn = byId("sound-toggle");
const musicToggleBtn = byId("music-toggle");
const viewToggleBtn = byId("view-toggle");
const toastsEl = byId("toasts");
const fxLayerEl = byId("fx-layer");
const srAnnouncer = byId("sr-announcements");

const STORAGE_PROFILE_KEY = "payment_rush.profile.v1";
const STORAGE_PREF_KEY = "payment_rush.save_enabled.v1";

const browserStorage = {
  isSaveEnabled() {
    try {
      const val = window.localStorage.getItem(STORAGE_PREF_KEY);
      return val === null ? true : val === "1";
    } catch {
      return null;
    }
  },
  setSaveEnabled(enabled) {
    try {
      window.localStorage.setItem(STORAGE_PREF_KEY, enabled ? "1" : "0");
      return true;
    } catch {
      return false;
    }
  },
  loadProfile() {
    try {
      return window.localStorage.getItem(STORAGE_PROFILE_KEY);
    } catch {
      return undefined;
    }
  },
  saveProfile(jsonStr) {
    try {
      window.localStorage.setItem(STORAGE_PROFILE_KEY, jsonStr);
      return true;
    } catch {
      return false;
    }
  },
  clearProfile() {
    try {
      window.localStorage.removeItem(STORAGE_PROFILE_KEY);
      return true;
    } catch {
      return false;
    }
  },
};

const runtime = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const gameURL = new URL("payment-rush.pyz", window.location.href).href;
const reducedMotionQuery = window.matchMedia
  ? window.matchMedia("(prefers-reduced-motion: reduce)")
  : { matches: false };

const VIEWS = {
  loading: byId("view-loading"),
  menu: byId("view-menu"),
  tutorial: byId("view-tutorial"),
  ops_practice: byId("view-ops-practice"),
  training: byId("view-training"),
  game: byId("view-game"),
  shop: byId("view-shop"),
  audit: byId("view-audit"),
  results: byId("view-results"),
  debrief: byId("view-debrief"),
  demo_report: byId("view-demo-report"),
  demo_error: byId("view-demo-error"),
  help: byId("view-help"),
  achievements: byId("view-achievements"),
  records: byId("view-records"),
};

const ANSI_COLORS = {
  32: "#339b60", 33: "#d2a645", 37: "#a8b8cd", 90: "#879b9d", 91: "#f87171",
  92: "#34d399", 93: "#fbbf24", 94: "#8dafff", 95: "#c084fc", 96: "#22d3ee", 97: "#e2e8f0",
};

let pyodideInstance = null;
let session = null;
let loading = false;
let active = false;
let rafId = null;
let loopToken = 0;
let lastEngineAt = 0;
let lastSyncAt = 0;
let requestedPanel = null;
let asciiMode = false;
let asciiColsSent = 78;
let asciiRowsSent = 25;
let asciiMeasureRaf = null;
let asciiResizeObserver = null;
let latestFrame = null;
let previousAsciiActions = "";

let currentRunId = -1;
let lastTrackedRunId = 0;
let lastScoreShown = null;
let lastComboShown = null;
let prevComboValue = 0;
let comboMilestoneTimer = null;
let lastIntegrityKey = "";
let lastIncidentSig = "";
let lastObjectivesSig = "";
let incidentExpanded = false;
let latestIncidentView = null;
let lastEventFeedback = { text: "Select a payment; press 1–4 to send it.", kind: "info" };
let seenEventKeys = new Set();

let saveEnabled = null;
let pendingSavePreference = false;
let profileLoaded = false;
let lastSavedRevision = null;
let hasSavedProfile = false;
let storageFailure = "";
let storageRetryIndex = 0;
let storageRetryAt = 0;
const STORAGE_RETRY_DELAYS = [1000, 3000];
let clearFailed = false;
let clearConfirmTimer = null;

let userNetworkPref = null; // null = auto by viewport height/width
let moreDrawerOpen = false;
let overlayOpener = null;
let lastDetailOpenedId = null;
let lastOpenedOriginId = null;
let savedQueueScrollTop = 0;
let savedQueueOffset = null;

function alignTouchDetails() {
  const column = document.querySelector(".console:not(.demo-watching) .detail-open .ops-main-col");
  if (column && window.matchMedia("(max-width: 999px) and (min-height: 360px)").matches) {
    column.scrollIntoView({ block: "start", behavior: "instant" });
  }
}
let lastDetailStateAnnounced = "";
let lastDetailEventsSig = "";
let lastAuditPaymentsSig = "";
let lastQueueRuleset = "";
let enterHeld = false;
let lastDemoCaptionAnnounced = "";
let lastDemoTargetSig = "";
let currentDemoHighlightEl = null;
let currentDemoHighlightSvg = null;

// Screen-reader announcement batching for bursts (never deadline ticks)
let srPending = [];
let srFlushTimer = null;

// Stable DOM maps keyed strictly by payment.id
const queueRowMap = new Map();
const flightDotMap = new Map();
const inboundPackets = [];
const endpointGlowTimers = new Map();

const SVG_PATHS = {};

/* ================= Synthesized Web Audio (Single Shared Context) ================= */

class RetroAudio {
  constructor() {
    this.ctx = null;
    this.sfxEnabled = true;
    this.musicEnabled = false;
    this.musicTimer = null;
    this.stepIdx = 0;
  }

  ensureContext() {
    if (!this.sfxEnabled && !this.musicEnabled) return null;
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      this.ctx = new AC();
    }
    if (this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  tone(freq, duration, type = "triangle", gainPeak = 0.055, delay = 0) {
    if (!this.sfxEnabled || document.hidden) return;
    const ctx = this.ensureContext();
    if (!ctx) return;
    const now = ctx.currentTime + delay;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(gainPeak, now + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + duration + 0.02);
  }

  play(kind, combo = 1) {
    if (!this.sfxEnabled) return;
    if (kind === "arrival") {
      this.tone(420, 0.05, "sine", 0.022);
    } else if (kind === "dispatched") {
      this.tone(520, 0.06, "triangle", 0.032);
    } else if (kind === "settled") {
      const lift = Math.min(180, combo * 8);
      this.tone(540 + lift, 0.08, "triangle", 0.05, 0);
      this.tone(720 + lift, 0.12, "triangle", 0.05, 0.06);
    } else if (kind === "reviewed" || kind === "rejected") {
      this.tone(600, 0.08, "sine", 0.04, 0);
      this.tone(680, 0.1, "sine", 0.038, 0.055);
    } else if (kind === "penalty") {
      this.tone(170, 0.16, "sawtooth", 0.048, 0);
      this.tone(130, 0.18, "sawtooth", 0.042, 0.09);
    } else if (kind === "incident") {
      this.tone(760, 0.09, "square", 0.032, 0);
      this.tone(560, 0.11, "square", 0.032, 0.1);
    } else if (kind === "powerup") {
      this.tone(420, 0.07, "triangle", 0.048, 0);
      this.tone(620, 0.11, "triangle", 0.048, 0.06);
    } else if (kind === "achievement" || kind === "milestone") {
      [523, 659, 784].forEach((f, i) => this.tone(f, 0.12, "triangle", 0.052, i * 0.07));
    } else if (kind === "warn") {
      this.tone(460, 0.08, "square", 0.028, 0);
    }
  }

  startPulse() {
    this.stopPulse();
    if (!this.musicEnabled || document.hidden) return;
    const notes = [146.8, 174.6, 220.0, 174.6, 164.8, 196.0, 220.0, 196.0];
    this.musicTimer = window.setInterval(() => {
      if (!this.musicEnabled || !active || document.hidden || !latestFrame || latestFrame.state !== "game" || latestFrame.paused) return;
      const ctx = this.ensureContext();
      if (!ctx) return;
      const f = notes[this.stepIdx % notes.length];
      this.stepIdx += 1;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(f, now);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(0.016, now + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.24);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.26);
    }, 340);
  }

  stopPulse() {
    if (this.musicTimer !== null) {
      clearInterval(this.musicTimer);
      this.musicTimer = null;
    }
  }

  suspend() {
    this.stopPulse();
    if (this.ctx && this.ctx.state === "running") {
      this.ctx.suspend().catch(() => {});
    }
  }
}

const audio = new RetroAudio();

/* ================= Helpers, Announcements & Visual FX ================= */

function announce(text, immediate = false) {
  if (!srAnnouncer || !text) return;
  if (immediate) {
    if (srFlushTimer !== null) {
      clearTimeout(srFlushTimer);
      srFlushTimer = null;
    }
    srPending = [];
    srAnnouncer.textContent = "";
    window.setTimeout(() => { srAnnouncer.textContent = text; }, 10);
    return;
  }
  srPending.push(text);
  if (srPending.length > 4) srPending = srPending.slice(-4);
  if (srFlushTimer !== null) return;
  srFlushTimer = window.setTimeout(() => {
    srFlushTimer = null;
    if (!srPending.length) return;
    const msg = srPending.length === 1
      ? srPending[0]
      : srPending.slice(0, 2).join(" ") + (srPending.length > 2 ? ` (+${srPending.length - 2} updates)` : "");
    srPending = [];
    srAnnouncer.textContent = msg;
  }, 180);
}

function cacheSvgPaths() {
  ["MOB", "WEB", "ATM", "API"].forEach(src => {
    SVG_PATHS["src:" + src] = byId("path-src-" + src);
  });
  ["INSTANT", "STANDARD", "REVIEW"].forEach(lane => {
    SVG_PATHS["lane:" + lane] = byId("path-lane-" + lane);
    SVG_PATHS["backup:" + lane] = byId("path-backup-" + lane);
  });
}

function formatClock(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return String(m).padStart(2, "0") + ":" + String(rem).padStart(2, "0");
}

function formatCredits(cents) {
  return (cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(title, body, kind = "good") {
  const el = document.createElement("div");
  el.className = "toast" + (kind === "warn" ? " warn" : kind === "milestone" ? " milestone" : "");
  const h = document.createElement("div");
  h.className = "toast-title";
  h.textContent = title;
  const p = document.createElement("div");
  p.className = "toast-body";
  p.textContent = body;
  el.append(h, p);
  toastsEl.append(el);
  while (toastsEl.children.length > 2) {
    toastsEl.firstElementChild.remove();
  }
  window.setTimeout(() => { el.remove(); }, 3400);
}

function triggerEndpointGlow(lane) {
  if (reducedMotionQuery.matches || asciiMode) return;
  const node = byId("node-lane-" + lane);
  if (!node) return;
  const existing = endpointGlowTimers.get(lane);
  if (existing) clearTimeout(existing);
  node.classList.add("endpoint-glow");
  const timer = window.setTimeout(() => {
    node.classList.remove("endpoint-glow");
    endpointGlowTimers.delete(lane);
  }, 180);
  endpointGlowTimers.set(lane, timer);
}

function triggerComboMilestone(milestone) {
  audio.play("milestone");
  announce(`Combo ${milestone} reached.`);
  if (reducedMotionQuery.matches || asciiMode) return;
  const card = byId("kpi-combo-card");
  if (!card) return;
  if (comboMilestoneTimer !== null) clearTimeout(comboMilestoneTimer);
  card.classList.add("combo-milestone");
  comboMilestoneTimer = window.setTimeout(() => {
    card.classList.remove("combo-milestone");
    comboMilestoneTimer = null;
  }, 1000);
}

function pulseSourceNode(source) {
  if (reducedMotionQuery.matches) return;
  const node = byId("node-src-" + source);
  if (!node) return;
  node.classList.add("pulse");
  window.setTimeout(() => node.classList.remove("pulse"), 280);
}

function clearTransientFx() {
  fxLayerEl.replaceChildren();
  inboundPackets.forEach(item => item.el.remove());
  inboundPackets.length = 0;
  for (const source of ["MOB", "WEB", "ATM", "API"]) {
    byId("node-src-" + source).classList.remove("pulse");
  }
  for (const [lane, timer] of endpointGlowTimers.entries()) {
    clearTimeout(timer);
    const node = byId("node-lane-" + lane);
    if (node) node.classList.remove("endpoint-glow");
  }
  endpointGlowTimers.clear();
  if (comboMilestoneTimer !== null) {
    clearTimeout(comboMilestoneTimer);
    comboMilestoneTimer = null;
    const card = byId("kpi-combo-card");
    if (card) card.classList.remove("combo-milestone");
  }
}

function clearDemoHighlight() {
  if (currentDemoHighlightEl) {
    currentDemoHighlightEl.classList.remove("demo-highlight");
    currentDemoHighlightEl = null;
  }
  if (currentDemoHighlightSvg) {
    currentDemoHighlightSvg.classList.remove("demo-highlight-svg");
    currentDemoHighlightSvg = null;
  }
  lastDemoTargetSig = "";
}

function clearGameDomCaches() {
  clearDemoHighlight();
  lastDemoCaptionAnnounced = "";
  const demoSr = byId("demo-sr-caption");
  if (demoSr) demoSr.textContent = "";
  queueRowMap.forEach(entry => entry.el.remove());
  queueRowMap.clear();
  flightDotMap.forEach(dot => dot.remove());
  flightDotMap.clear();
  clearTransientFx();
  lastScoreShown = null;
  lastComboShown = null;
  prevComboValue = 0;
  lastIntegrityKey = "";
  lastIncidentSig = "";
  lastObjectivesSig = "";
  incidentExpanded = false;
  latestIncidentView = null;
  lastEventFeedback = { text: "Select a payment; press 1–4 to send it.", kind: "info" };
  seenEventKeys.clear();
  lastDetailOpenedId = null;
  lastOpenedOriginId = null;
  savedQueueScrollTop = 0;
  lastDetailStateAnnounced = "";
  lastDetailEventsSig = "";
  lastAuditPaymentsSig = "";
  lastQueueRuleset = "";
  const ws = byId("ops-workspace");
  if (ws) ws.classList.remove("detail-open");
  const detPanel = byId("payment-detail-panel");
  if (detPanel) detPanel.hidden = true;
  closeMoreDrawer(false);
}

/* ================= Network & Responsive Collapsibles ================= */

function isNetworkAutoCollapsed() {
  return window.innerHeight < 800 || window.innerWidth < 768;
}

function applyNetworkCollapseState() {
  const wrap = byId("topology-svg-wrap");
  const btn = byId("network-toggle-btn");
  if (!wrap || !btn) return;
  const collapsed = userNetworkPref !== null ? userNetworkPref : isNetworkAutoCollapsed();
  wrap.hidden = collapsed;
  btn.setAttribute("aria-expanded", String(!collapsed));
  btn.textContent = collapsed ? "Show network" : "Hide network";
}

function openMoreDrawer() {
  const drawer = byId("ops-more-drawer");
  const btn = byId("btn-more");
  if (!drawer || !btn) return;
  moreDrawerOpen = true;
  drawer.classList.add("open");
  btn.setAttribute("aria-expanded", "true");
  const firstBtn = drawer.querySelector("button");
  if (firstBtn) firstBtn.focus();
}

function closeMoreDrawer(restoreFocus = true) {
  const drawer = byId("ops-more-drawer");
  const btn = byId("btn-more");
  if (!drawer || !btn) return;
  const wasOpen = moreDrawerOpen;
  moreDrawerOpen = false;
  drawer.classList.remove("open");
  btn.setAttribute("aria-expanded", "false");
  if (restoreFocus && wasOpen) btn.focus();
}

/* ================= Confirmed Engine Event Processor (Run-Scoped Deduplication) ================= */

function handleEngineEvents(runId, events, view, isDemo) {
  if (!Array.isArray(events) || !events.length) return;
  const packetLayer = byId("packet-layer");
  const now = performance.now();
  const resolved = [];
  let auditAward = "";
  let resolutionMessage = "";

  for (const ev of events) {
    // The adapter drains each numeric event once during a regular shift.
    // Demo can switch event sources, and session notices can reuse string IDs.
    if (isDemo || typeof ev.seq !== "number") {
      const evKey = `${runId}:${ev.seq}:${ev.kind}`;
      if (seenEventKeys.has(evKey)) continue;
      seenEventKeys.add(evKey);
    }

    switch (ev.kind) {
      case "arrival":
        pulseSourceNode(ev.source);
        audio.play("arrival");
        if (!reducedMotionQuery.matches && !asciiMode && SVG_PATHS["src:" + ev.source]) {
          const dot = document.createElementNS(SVG_NS, "circle");
          dot.setAttribute("r", "5.5");
          dot.setAttribute("class", "packet-dot inbound");
          packetLayer.appendChild(dot);
          inboundPackets.push({ el: dot, path: SVG_PATHS["src:" + ev.source], start: now, duration: 400 });
          if (inboundPackets.length > 10) {
            const old = inboundPackets.shift();
            old.el.remove();
          }
        }
        break;

      case "dispatched":
        audio.play("dispatched");
        // Never say "Settled" before confirmation!
        lastEventFeedback = {
          text: `#${ev.reference} sent → ${ev.lane}${ev.via_backup ? " (Backup)" : ""}`,
          kind: "info",
        };
        break;

      case "settled":
      case "reviewed":
      case "rejected": {
        audio.play(ev.kind, ev.combo || 1);
        triggerEndpointGlow(ev.lane);
        const pts = typeof ev.points === "number" ? ` (+${ev.points} pts)` : "";
        const verb = ev.kind === "settled" ? "settled via" : ev.kind === "reviewed" ? "sent to" : "rejected via";
        const msg = ev.kind === "rejected"
          ? `#${ev.reference} rejected${pts}`
          : `#${ev.reference} ${verb} ${ev.lane}${pts}`;
        lastEventFeedback = { text: msg, kind: "good" };
        announce(msg);
        break;
      }

      case "unknown":
      case "mismatch": {
        audio.play("warn");
        const isOps = view?.ruleset === "operations";
        const payment = isOps
          ? (view.queue?.find(tx => tx.id === ev.payment_id)?.display_id || "Payment")
          : `#${ev.reference}`;
        const instruction = isOps ? "open the payment and press C" : "select the payment and press C";
        const status = ev.kind === "unknown" ? "status UNKNOWN" : "ledger MISMATCH";
        const action = ev.kind === "unknown" ? "check" : "reconcile";
        const msg = `${payment} ${status} — ${instruction} to ${action} before retrying.`;
        lastEventFeedback = { text: msg, kind: "warn" };
        announce(msg);
        break;
      }

      case "check_started":
        audio.play("dispatched");
        lastEventFeedback = {
          text: ev.reconcile ? `Reconciling #${ev.reference}…` : `Checking status for #${ev.reference}…`,
          kind: "info",
        };
        break;

      case "retry_ready": {
        audio.play("powerup");
        const msg = `#${ev.reference} confirmed unsettled — press R to retry.`;
        lastEventFeedback = { text: msg, kind: "good" };
        announce(msg);
        break;
      }

      case "penalty": {
        audio.play("penalty");
        const msg = `${ev.reason || "Penalty"} (-35 pts)`;
        lastEventFeedback = { text: msg, kind: "bad" };
        announce(msg);
        break;
      }

      case "incident_started":
      case "incident_cascaded": {
        audio.play("incident");
        const lanePrefix = ev.down_lane ? `${ev.down_lane} ` : "";
        const incMsg = ev.cause === "boss_wave"
          ? `Boss wave: ${lanePrefix}${ev.event} active.`
          : `Incident: ${lanePrefix}${ev.event} active.`;
        announce(incMsg, true);
        break;
      }

      case "incident_resolved":
        if (ev.clean_audit && ev.points > 0) {
          auditAward = `Clean audit! +${ev.points} pts, +${ev.credits} CR.`;
        } else {
          resolved.push(ev.label);
        }
        resolutionMessage = [auditAward, resolved.length ? `Resolved: ${resolved.join(", ")}.` : ""]
          .filter(Boolean).join(" ");
        lastEventFeedback = { text: resolutionMessage, kind: "good" };
        break;

      case "failover_activated":
        audio.play("powerup");
        lastEventFeedback = { text: `Backup activated on ${ev.lane} (${ev.cost === 0 ? "Free" : `${ev.cost} CR`}).`, kind: "good" };
        announce(lastEventFeedback.text);
        break;

      case "breaker_tripped":
        audio.play("powerup");
        lastEventFeedback = { text: `Circuit breaker opened on ${ev.lane}; queued SLAs held.`, kind: "good" };
        announce(lastEventFeedback.text);
        break;

      case "breaker_reset":
        lastEventFeedback = { text: `Breaker closed on ${ev.lane}; buffered deadlines resumed.`, kind: "info" };
        break;

      case "liquidity_rebalanced":
        audio.play("powerup");
        lastEventFeedback = { text: `Liquidity rebalanced to 100% (-${ev.cost} CR).`, kind: "good" };
        announce(lastEventFeedback.text);
        break;

      case "dlq_recovered":
        audio.play("powerup");
        lastEventFeedback = { text: `Recovered #${ev.reference} from DLQ.`, kind: "good" };
        announce(lastEventFeedback.text);
        break;

      case "upgrade_purchased":
        audio.play("powerup");
        lastEventFeedback = { text: `${ev.name} upgraded to tier ${ev.tier} (-${ev.cost} CR).`, kind: "good" };
        break;

      case "selection_changed":
        audio.play("warn");
        lastEventFeedback = { text: ev.message || "Selection changed. Choose a payment.", kind: "warn" };
        announce(lastEventFeedback.text, true);
        break;

      case "payment_changed":
        audio.play("warn");
        lastEventFeedback = { text: ev.message || "Payment changed. Check its current status.", kind: "warn" };
        announce(lastEventFeedback.text, true);
        break;

      case "action_blocked":
        audio.play("warn");
        lastEventFeedback = { text: ev.message || "Action unavailable.", kind: "warn" };
        announce(lastEventFeedback.text, true);
        break;

      case "achievement_unlocked":
        audio.play("achievement");
        showToast("Achievement Unlocked", `${ev.title} — ${ev.desc}`, "good");
        break;

      case "mission_unlocked":
        audio.play("achievement");
        showToast("Mission Unlocked", `Stage ${ev.stage}/8: ${ev.title}`, "good");
        break;
    }
  }
  if (resolutionMessage) announce(resolutionMessage);
}

/* ================= Classic ASCII Renderer (Independent Web Toggle) ================= */

function renderAnsiLine(line) {
  const frag = document.createDocumentFragment();
  const regex = /\x1b\[([0-9;]*)m/g;
  let color = null, reverse = false, index = 0, match;
  const append = value => {
    if (!value) return;
    if (!color && !reverse) {
      frag.append(document.createTextNode(value));
    } else {
      const span = document.createElement("span");
      if (reverse) {
        span.style.background = color || "#22d3ee";
        span.style.color = "#080f1a";
        span.style.fontWeight = "700";
      } else if (color) {
        span.style.color = color;
      }
      span.textContent = value;
      frag.append(span);
    }
  };
  while ((match = regex.exec(line))) {
    append(line.slice(index, match.index));
    const codes = match[1].split(";");
    if (codes.includes("0") || match[1] === "") {
      color = null;
      reverse = false;
    } else {
      for (const c of codes) {
        if (c === "7") reverse = true;
        else if (ANSI_COLORS[c]) color = ANSI_COLORS[c];
      }
    }
    index = regex.lastIndex;
  }
  append(line.slice(index));
  return frag;
}

function measureAsciiCells() {
  if (!asciiMode || !screenEl || !outputEl) return null;
  if (onlinePanel.hidden || asciiWrapper.hidden) return null;
  const rect = screenEl.getBoundingClientRect();
  if (!rect || rect.width <= 0 || rect.height <= 0) return null;

  const screenStyle = window.getComputedStyle(screenEl);
  const padX = (parseFloat(screenStyle.paddingLeft) || 0) + (parseFloat(screenStyle.paddingRight) || 0);
  const padY = (parseFloat(screenStyle.paddingTop) || 0) + (parseFloat(screenStyle.paddingBottom) || 0);
  const borderX = (parseFloat(screenStyle.borderLeftWidth) || 0) + (parseFloat(screenStyle.borderRightWidth) || 0);
  const borderY = (parseFloat(screenStyle.borderTopWidth) || 0) + (parseFloat(screenStyle.borderBottomWidth) || 0);

  const availW = Math.max(0, rect.width - borderX - padX);
  const availH = Math.max(0, rect.height - borderY - padY);
  if (availW <= 0 || availH <= 0) return null;

  const outStyle = window.getComputedStyle(outputEl);
  const fontSize = parseFloat(outStyle.fontSize) || 12;
  let lineH = parseFloat(outStyle.lineHeight);
  if (!Number.isFinite(lineH) || lineH <= 0) {
    lineH = fontSize * 1.25;
  }

  let charW = 0;
  const probe = document.createElement("span");
  probe.textContent = "M".repeat(80);
  probe.style.position = "absolute";
  probe.style.visibility = "hidden";
  probe.style.pointerEvents = "none";
  probe.style.whiteSpace = "pre";
  probe.style.font = outStyle.font;
  probe.style.fontFamily = outStyle.fontFamily;
  probe.style.fontSize = outStyle.fontSize;
  probe.style.fontWeight = outStyle.fontWeight;
  probe.style.letterSpacing = outStyle.letterSpacing;
  outputEl.appendChild(probe);
  const probeW = probe.getBoundingClientRect().width;
  probe.remove();
  charW = probeW > 0 ? probeW / 80 : fontSize * 0.6;

  if (!Number.isFinite(charW) || charW <= 0 || !Number.isFinite(lineH) || lineH <= 0) return null;

  const rawCols = Math.floor(availW / charW);
  const rawRows = Math.floor(availH / lineH);
  // Clamp smaller browser viewports to a scrollable 78x25 grid; never pause simulation.
  return {
    cols: Math.max(78, rawCols),
    rows: Math.max(25, rawRows),
  };
}

function syncAsciiViewportNow(forceRender = false) {
  if (asciiMeasureRaf !== null) {
    cancelAnimationFrame(asciiMeasureRaf);
    asciiMeasureRaf = null;
  }
  if (!asciiMode || !session || typeof session.set_ascii_viewport !== "function") return;
  const measured = measureAsciiCells();
  if (!measured) return;
  if (measured.cols !== asciiColsSent || measured.rows !== asciiRowsSent) {
    asciiColsSent = measured.cols;
    asciiRowsSent = measured.rows;
    session.set_ascii_viewport(measured.cols, measured.rows);
    if (active) renderSnapshot();
  } else if (forceRender && active) {
    renderSnapshot();
  }
}

function scheduleAsciiViewportSync() {
  if (!asciiMode || asciiMeasureRaf !== null) return;
  asciiMeasureRaf = requestAnimationFrame(() => {
    asciiMeasureRaf = null;
    syncAsciiViewportNow(false);
  });
}

function isAsciiDetailOpen() {
  if (!asciiMode || !latestFrame || !latestFrame.view) return false;
  if (latestFrame.state === "game") {
    return Boolean(latestFrame.view.detail || latestFrame.view.opened_id !== null);
  }
  if (latestFrame.state === "audit") {
    return Boolean(latestFrame.view.audit_detail);
  }
  return false;
}

function renderAscii(frame, previous) {
  const reviewing = frame.state === "debrief";
  const performancePage = frame.state === "records" ? frame.view.performance_page : null;
  const performanceChanged = performancePage != null &&
    (previous?.state !== "records" || previous.view.performance_page !== performancePage);
  outputEl.classList.toggle("debrief-output", reviewing);
  const frag = document.createDocumentFragment();
  frame.lines.forEach((line, i) => {
    if (i) frag.append(document.createTextNode("\n"));
    frag.append(renderAnsiLine(line));
  });
  outputEl.replaceChildren(frag);
  if (reviewing && (previous?.state !== "debrief" || previous.view.page !== frame.view.page)) {
    screenEl.scrollTop = 0;
  }
  const signature = JSON.stringify(frame.actions);
  if (signature !== previousAsciiActions) {
    previousAsciiActions = signature;
    const focusedKey = actionsEl.contains(document.activeElement) ? document.activeElement.dataset.asciiKey : null;
    actionsEl.classList.toggle("debrief-actions", reviewing);
    actionsEl.replaceChildren();
    frame.actions.forEach(([key, label, selected]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.asciiKey = key;
      btn.textContent = label;
      if ((frame.state === "menu" && /^[1-4]$/.test(key)) || key === ".") {
        btn.setAttribute("aria-pressed", String(selected));
      }
      btn.addEventListener("click", () => {
        if (btn.getAttribute("aria-disabled") === "true") return;
        if (latestFrame && latestFrame.state === "menu" && key === "4") {
          startDemoNow();
          return;
        }
        if (latestFrame && latestFrame.state === "game" && latestFrame.view && latestFrame.view.detail &&
            ["1", "2", "3", "4", "c", "r"].includes(key)) {
          const d = latestFrame.view.detail;
          sendPaymentAction(key, d.id, d.shift, d.revision);
        } else {
          sendKey(key);
        }
      });
      actionsEl.append(btn);
    });
    const key = previous?.state === "debrief" && frame.state === "results" ? "d" : focusedKey;
    if (key !== null) {
      const replacement = Array.from(actionsEl.children).find(btn => btn.dataset.asciiKey === key);
      (replacement || screenEl).focus();
    }
  }
  if (reviewing) {
    actionsEl.querySelector('[data-ascii-key="up"]').setAttribute("aria-disabled", String(frame.view.page === 1));
    actionsEl.querySelector('[data-ascii-key="down"]').setAttribute("aria-disabled", String(frame.view.page === frame.view.pages));
  }
  if (performanceChanged) {
    screenEl.scrollTop = 0;
    screenEl.scrollLeft = 0;
  }
}

/* ================= Structured 2.1 View Renderers ================= */

function showView(name) {
  Object.entries(VIEWS).forEach(([k, el]) => {
    el.hidden = k !== name;
  });
}

function applyTheme(theme) {
  consoleEl.className = `console theme-${theme || "classic"}`;
}

function renderMenuView(view) {
  showView("menu");
  byId("menu-ach-badge").textContent = `Achievements: ${view.achievements_unlocked}/${view.achievements_total}`;
  const achCountEl = byId("menu-ach-count");
  if (achCountEl) achCountEl.textContent = `${view.achievements_unlocked}/${view.achievements_total}`;

  const tutBtn = byId("menu-tutorial-btn");
  tutBtn.innerHTML = view.tutorial_v1_seen
    ? '<kbd>G</kbd> Replay tutorial'
    : '<kbd>G</kbd> Learn to play';

  const grid = byId("menu-modes");
  if (grid.childElementCount !== view.modes.length) {
    grid.replaceChildren();
    view.modes.forEach(m => {
      const slot = document.createElement("div");
      slot.className = "mode-card-slot";
      slot.dataset.modeId = m.id;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.id = `mode-card-${m.id}`;
      btn.className = "mode-card" + (m.kind === "watch" ? " watch-card" : "");
      btn.dataset.modeKey = m.key;
      btn.dataset.modeId = m.id;

      const head = document.createElement("div");
      head.className = "mode-card-head";
      const titleWrap = document.createElement("span");
      titleWrap.className = "mode-card-title-wrap";
      const title = document.createElement("strong");
      title.textContent = m.label || m.name;
      const selTag = document.createElement("span");
      selTag.className = "mode-selected-tag";
      selTag.textContent = "Selected";
      selTag.hidden = !m.selected;
      titleWrap.append(title, selTag);
      const kbd = document.createElement("kbd");
      kbd.textContent = m.key;
      head.append(titleWrap, kbd);

      const desc = document.createElement("small");
      desc.textContent = m.description || m.desc;

      const ctx = document.createElement("span");
      ctx.className = "mode-card-context";
      ctx.textContent = m.context || "";

      btn.append(head, desc, ctx);
      btn.addEventListener("click", () => {
        if (m.kind === "watch") startDemoNow();
        else sendKey(m.key);
      });
      slot.append(btn);

      if (m.id === "career") {
        const nav = document.createElement("div");
        nav.className = "career-card-nav";
        nav.setAttribute("role", "group");
        nav.setAttribute("aria-label", "Select unlocked Career mission");

        const prevBtn = document.createElement("button");
        prevBtn.type = "button";
        prevBtn.id = "menu-stage-prev";
        prevBtn.className = "icon-btn";
        prevBtn.setAttribute("aria-label", "Previous mission (K)");
        prevBtn.textContent = "◀";
        prevBtn.addEventListener("click", e => {
          e.stopPropagation();
          selectCareerMission(-1);
        });

        const info = document.createElement("div");
        info.className = "career-nav-info";
        const lbl = document.createElement("span");
        lbl.id = "menu-stage-label";
        lbl.className = "career-title";
        const meta = document.createElement("small");
        meta.id = "menu-stage-desc";
        meta.className = "career-nav-meta";
        info.append(lbl, meta);

        const nextBtn = document.createElement("button");
        nextBtn.type = "button";
        nextBtn.id = "menu-stage-next";
        nextBtn.className = "icon-btn";
        nextBtn.setAttribute("aria-label", "Next mission (J)");
        nextBtn.textContent = "▶";
        nextBtn.addEventListener("click", e => {
          e.stopPropagation();
          selectCareerMission(1);
        });

        nav.append(prevBtn, info, nextBtn);
        slot.append(nav);
      }

      grid.append(slot);
    });
  }

  Array.from(grid.children).forEach((slot, i) => {
    const m = view.modes[i];
    const btn = slot.querySelector(".mode-card");
    if (!btn || !m) return;
    btn.setAttribute("aria-pressed", String(Boolean(m.selected)));
    const selTag = btn.querySelector(".mode-selected-tag");
    if (selTag) selTag.hidden = !m.selected;
    const ctx = btn.querySelector(".mode-card-context");
    if (ctx) ctx.textContent = m.context || "";
  });

  const isDemoSelected = Boolean(view.is_demo_selected);
  byId("menu-diff-block").hidden = isDemoSelected;
  byId("menu-ruleset-box").hidden = isDemoSelected;
  byId("menu-demo-note").hidden = !isDemoSelected;

  const diffBtn = byId("menu-diff-btn");
  diffBtn.textContent = view.difficulty.toUpperCase();
  diffBtn.disabled = isDemoSelected;

  const btnStd = byId("btn-ruleset-standard");
  const btnOps = byId("btn-ruleset-operations");
  const opsAvail = Boolean(view.operations_available);
  btnStd.setAttribute("aria-pressed", String(view.ruleset !== "operations"));
  btnOps.setAttribute("aria-pressed", String(view.ruleset === "operations"));
  btnOps.disabled = !opsAvail;
  btnOps.title = opsAvail ? "Play Arcade with investigation rules" : "Operations is available for Arcade shifts";

  const opsOffer = byId("menu-ops-offer");
  opsOffer.hidden = !(opsAvail && view.ruleset === "operations" && !view.operations_practice_seen);
  const opsPracticeBtn = byId("menu-ops-practice-btn");
  opsPracticeBtn.hidden = !opsAvail;
  opsPracticeBtn.innerHTML = view.operations_practice_seen
    ? '<kbd>I</kbd> Replay Ops practice'
    : '<kbd>I</kbd> Operations practice';

  const startBtn = byId("menu-start-btn");
  startBtn.innerHTML = isDemoSelected
    ? '<kbd>ENTER</kbd> ▶ Watch Demo'
    : '<kbd>ENTER</kbd> ▶ Start shift';

  byId("menu-theme-btn").textContent = view.theme.toUpperCase();

  const mission = view.missions[view.stage - 1] || view.missions[0];
  const stageLbl = byId("menu-stage-label");
  const stageDesc = byId("menu-stage-desc");
  const prevStageBtn = byId("menu-stage-prev");
  const nextStageBtn = byId("menu-stage-next");
  if (stageLbl) {
    const statusWord = mission.completed ? "Completed" : "Selected";
    stageLbl.textContent = `Career: ${mission.stage}/8 ${mission.name}`;
    stageLbl.setAttribute(
      "aria-label",
      `Career mission ${mission.stage} of 8: ${mission.name}, ${statusWord}. ${view.career_unlocked} of 8 unlocked, ${8 - view.career_unlocked} locked.`
    );
  }
  if (stageDesc) {
    const compTag = mission.completed ? "Completed" : "Unlocked";
    const lockTag = view.career_unlocked < 8 ? ` · ${8 - view.career_unlocked} locked` : " · All unlocked";
    stageDesc.textContent = `[J/K] Select unlocked mission · ${compTag}${lockTag}`;
  }
  if (prevStageBtn) prevStageBtn.disabled = view.stage <= 1;
  if (nextStageBtn) nextStageBtn.disabled = view.stage >= view.career_unlocked;
}

function renderOpsPracticeView(v) {
  showView("ops_practice");
  byId("opsp-header").textContent = v.header;
  byId("opsp-active-body").hidden = v.finished;
  byId("opsp-finish-body").hidden = !v.finished;
  if (v.finished) return;

  byId("opsp-instruction").textContent = v.instruction;
  const tx = v.payment;
  const stEl = byId("opsp-status-pill");
  stEl.textContent = tx.status;
  stEl.className = `state-pill state-${tx.state}`;

  byId("opsp-id").textContent = tx.display_id;
  byId("opsp-ref").textContent = `Ref ${tx.reference}`;
  byId("opsp-src").textContent = tx.source_name;
  byId("opsp-purpose").textContent = tx.purpose;
  byId("opsp-amt").textContent = tx.amount_display;
  byId("opsp-priority").textContent = tx.priority;
  byId("opsp-prior").textContent = tx.prior_match || "None";
  byId("opsp-screening").textContent = tx.screening;

  byId("opsp-sender-name").textContent = tx.parties.sender_name;
  byId("opsp-sender-bank").textContent = `${tx.parties.sender_account_masked} · ${tx.parties.sender_bank}`;
  byId("opsp-benef-name").textContent = tx.parties.beneficiary_name;
  byId("opsp-benef-bank").textContent = `${tx.parties.beneficiary_account_masked} · ${tx.parties.beneficiary_bank}`;

  const evUl = byId("opsp-events");
  evUl.replaceChildren();
  (tx.events || []).forEach(ev => {
    const li = document.createElement("li");
    const t = document.createElement("span");
    t.className = "detail-event-time";
    t.textContent = ev.time;
    const lbl = document.createElement("span");
    lbl.textContent = ev.label;
    li.append(t, lbl);
    evUl.append(li);
  });

  const fbEl = byId("opsp-feedback");
  fbEl.textContent = v.feedback || "Review the evidence above and choose an action.";
  fbEl.className = `game-message ${v.feedback_kind || "info"}`;

  byId("opsp-actions").hidden = v.step_complete;
  byId("opsp-next-row").hidden = !v.step_complete;
}

function renderTrainingView(view) {
  showView("training");
  const title = byId("training-title");
  if (title.textContent !== view.title) title.textContent = view.title;
  const objective = byId("training-objective");
  if (objective.textContent !== view.objective) objective.textContent = view.objective;

  const status = byId("training-status");
  view.status.forEach((line, index) => {
    let item = status.children[index];
    if (!item) item = status.appendChild(document.createElement("li"));
    if (item.textContent !== line) item.textContent = line;
  });
  while (status.children.length > view.status.length) status.lastElementChild.remove();
  status.hidden = view.status.length === 0;
  const prompt = byId("training-prompt");
  if (prompt.textContent !== view.prompt) prompt.textContent = view.prompt;
  prompt.hidden = !view.prompt;
  const feedback = byId("training-feedback");
  feedback.className = view.feedback ? `game-message ${view.feedback_kind}` : "";
  if (feedback.textContent !== view.feedback) feedback.textContent = view.feedback;

  const actions = byId("training-actions");
  const signature = JSON.stringify(view.actions);
  if (signature === actions.dataset.actions) return;
  actions.dataset.actions = signature;
  actions.replaceChildren(...view.actions.filter(([key]) => key !== "escape").map(([key, label]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.key = key;
    const shortcut = document.createElement("kbd");
    shortcut.textContent = key.toUpperCase();
    button.append(shortcut, " " + label);
    return button;
  }));
}

function renderTutorialView(v) {
  showView("tutorial");
  byId("tut-header").textContent = v.header;
  byId("tut-active-body").hidden = v.finished;
  byId("tut-finish-body").hidden = !v.finished;
  if (v.finished) return;

  byId("tut-instruction").textContent = v.instruction;
  byId("tut-expected").textContent = v.step_complete
    ? "Step complete · Press Next"
    : `Expected: ${v.expected_label}`;

  const tx = v.payment;
  byId("tut-ref").textContent = `#${tx.reference}`;
  byId("tut-src").textContent = tx.source;
  byId("tut-amt").textContent = `${formatCredits(tx.cents)} CR`;
  const stEl = byId("tut-state");
  stEl.textContent = tx.state;
  stEl.className = `state-pill state-${tx.state}`;

  const flagsEl = byId("tut-flags");
  flagsEl.replaceChildren();
  const addFlag = (label, cls) => {
    const span = document.createElement("span");
    span.className = `flag-badge ${cls}`;
    span.textContent = label;
    flagsEl.append(span);
  };
  if (tx.duplicate) addFlag("REPEAT", "repeat");
  if (tx.risk) addFlag("RISK", "risk");
  if (tx.urgent) addFlag("URGENT", "urgent");
  if (!tx.duplicate && !tx.risk && !tx.urgent) addFlag("REGULAR", "regular");

  const lanesBox = byId("tut-lanes-box");
  lanesBox.hidden = !v.requires_backup;
  if (v.requires_backup) {
    const stdChip = byId("tut-lane-std");
    stdChip.textContent = `STANDARD: ${v.lanes.STANDARD}`;
    stdChip.className = "lane-chip " + (v.lanes.STANDARD === "DOWN" ? "down" : "backup");
    byId("tut-credits").textContent = v.backup_active
      ? `Practice credits: ${v.budget} CR remaining · Backup active`
      : `Practice credits: ${v.budget} CR · Backup cost: ${v.failover_cost} CR (no upgrades)`;
  }

  const fbEl = byId("tut-feedback");
  fbEl.textContent = v.feedback || "Press the highlighted key or click the highlighted control.";
  fbEl.className = `game-message ${v.feedback_kind || "info"}`;

  byId("tut-extra-actions").hidden = !v.requires_backup;
  byId("tut-next-row").hidden = !v.step_complete;
  byId("tut-actions").hidden = v.step_complete;

  const tutButtons = VIEWS.tutorial.querySelectorAll("button[data-tut-key]");
  tutButtons.forEach(btn => {
    const isExpected = !v.step_complete && btn.dataset.tutKey === v.expected_key;
    btn.classList.toggle("tut-highlight", isExpected);
  });
}

function buildFlagsDom(container, tx, isOps) {
  container.replaceChildren();
  const push = (text, cls) => {
    const b = document.createElement("span");
    b.className = `flag-badge ${cls}`;
    b.textContent = text;
    container.append(b);
  };
  if (isOps) {
    if (tx.attention) {
      const cls = tx.attention_label === "Deadline" ? "attention critical" : "attention";
      push("! Attention", cls);
    } else {
      push("—", "regular");
    }
    return;
  }
  if (tx.duplicate) push("REPEAT", "repeat");
  if (tx.risk) push("RISK", "risk");
  if (tx.urgent) push("URGENT", "urgent");
  if (!tx.duplicate && !tx.risk && !tx.urgent) push("REGULAR", "regular");
  if (tx.from_dlq) push("DLQ", "dlq");
}

function renderPaymentDetailPanel(v) {
  const ws = byId("ops-workspace");
  const panel = byId("payment-detail-panel");
  const queueCard = byId("queue-card");
  const detail = v.detail || null;
  const targetBanner = byId("detail-action-target");
  const selSummaryBox = byId("selected-summary");

  if (!detail) {
    const wasOpen = lastDetailOpenedId !== null;
    lastDetailOpenedId = null;
    lastDetailStateAnnounced = "";
    lastDetailEventsSig = "";
    panel.hidden = true;
    ws.classList.remove("detail-open");
    targetBanner.hidden = true;
    selSummaryBox.hidden = false;

    if (wasOpen) {
      if (queueCard) queueCard.scrollTop = savedQueueScrollTop;
      const originEntry = lastOpenedOriginId !== null ? queueRowMap.get(lastOpenedOriginId) : null;
      const selectedEntry = v.selected_id !== null ? queueRowMap.get(v.selected_id) : null;
      const focusTarget = (originEntry && originEntry.el) || (selectedEntry && selectedEntry.el) || byId("queue-heading");
      if (focusTarget && document.contains(focusTarget) && !focusTarget.closest("[hidden]")) {
        window.setTimeout(() => {
          if (document.contains(focusTarget) && !focusTarget.closest("[hidden]")) {
            if (lastDetailOpenedId !== null) return;
            if (savedQueueOffset !== null && window.innerWidth < 1000 && originEntry && queueCard) {
              window.scrollBy({top: queueCard.getBoundingClientRect().top - savedQueueOffset, behavior: "instant"});
              focusTarget.focus({preventScroll: true});
              queueCard.scrollTop = savedQueueScrollTop;
              const box = focusTarget.getBoundingClientRect();
              const bounds = queueCard.getBoundingClientRect();
              if (box.bottom <= Math.max(0, bounds.top) || box.top >= Math.min(innerHeight, bounds.bottom)) {
                focusTarget.scrollIntoView({block: "center"});
              }
            } else {
              focusTarget.focus();
            }
          }
        }, 0);
      }
    }
    return;
  }

  if (lastDetailOpenedId === null && queueCard) {
    savedQueueScrollTop = queueCard.scrollTop;
    savedQueueOffset = window.innerWidth < 1000 ? queueCard.getBoundingClientRect().top : null;
    byId("action-dock").scrollTop = 0;
    requestAnimationFrame(alignTouchDetails);
  }
  const changedPayment = lastDetailOpenedId !== detail.id;
  if (changedPayment) {
    lastOpenedOriginId = detail.id;
    lastDetailOpenedId = detail.id;
    lastDetailEventsSig = "";
  }

  ws.classList.add("detail-open");
  panel.hidden = false;
  const scrollBody = byId("detail-scroll-body");
  if (changedPayment) {
    if (scrollBody.contains(document.activeElement)) byId("detail-back-btn").focus({preventScroll: true});
    scrollBody.scrollTop = 0;
  }
  const eventList = byId("detail-event-list");
  const evSig = `${detail.id}:${detail.revision}:${detail.events.length}:${detail.omitted_events}`;
  const eventsChanged = evSig !== lastDetailEventsSig;
  let historyAnchor;
  let historyOffset;
  if (!changedPayment && eventsChanged) {
    const {top, bottom} = scrollBody.getBoundingClientRect();
    for (const row of eventList.children) {
      const bounds = row.getBoundingClientRect();
      if (bounds.top >= bottom) break;
      if (bounds.bottom > top) {
        historyAnchor = row;
        historyOffset = bounds.top - top;
        break;
      }
    }
  }
  targetBanner.hidden = false;
  selSummaryBox.hidden = true;

  byId("detail-id").textContent = detail.display_id;
  const stEl = byId("detail-status");
  stEl.textContent = detail.status;
  stEl.className = `state-pill state-${detail.state}`;

  const slaEl = byId("detail-sla");
  if (detail.remaining_seconds !== null && detail.remaining_seconds !== undefined) {
    if (detail.held) {
      slaEl.textContent = `HELD ${detail.remaining_seconds}s`;
      slaEl.className = "detail-sla-chip mono-strong held";
    } else if (detail.sla_urgency === "bad") {
      slaEl.textContent = `! ${detail.remaining_seconds}s`;
      slaEl.className = "detail-sla-chip mono-strong bad";
    } else if (detail.sla_urgency === "warn") {
      slaEl.textContent = `${detail.remaining_seconds}s`;
      slaEl.className = "detail-sla-chip mono-strong warn";
    } else {
      slaEl.textContent = `${detail.remaining_seconds}s`;
      slaEl.className = "detail-sla-chip mono-strong";
    }
  } else {
    slaEl.textContent = "Closed";
    slaEl.className = "detail-sla-chip mono-strong closed";
  }

  // Mobile sheet pinned context pills
  byId("detail-ctx-queue").textContent = `Queue ${v.metrics.queue_len}/${v.metrics.queue_limit}`;
  byId("detail-ctx-other-sla").textContent = v.shortest_other_sla !== null && v.shortest_other_sla !== undefined
    ? `Next SLA: ${v.shortest_other_sla_held ? "HELD " : ""}${v.shortest_other_sla}s`
    : "No other queued";
  const ctxInc = byId("detail-ctx-incident");
  if (v.incidents && v.incidents.length) {
    ctxInc.hidden = false;
    ctxInc.textContent = v.incidents.map(inc => inc.short_label).join(" · ");
  } else {
    ctxInc.hidden = true;
  }

  // Action target banner
  byId("detail-action-id").textContent = `${detail.display_id} · ${detail.status}`;
  byId("detail-action-hint").textContent = detail.read_only
    ? "Read-only · Press Esc or click another row"
    : detail.actions.includes("c")
      ? detail.state === "MISMATCH" ? "C Reconcile before retrying" : "C Check status before retrying"
      : detail.actions.length
      ? `Actions: ${detail.actions.map(a => a.toUpperCase()).join(", ")}`
      : "Awaiting engine result";

  // Instruction & evidence
  byId("detail-ref").textContent = `Ref ${detail.reference}`;
  byId("detail-source").textContent = detail.source_name;
  byId("detail-purpose").textContent = detail.purpose;
  byId("detail-amount").textContent = detail.amount_display;
  byId("detail-priority").textContent = detail.priority;
  byId("detail-processing").textContent = `Lane: ${detail.lane || "None"} · Dispatches: ${detail.attempts}${detail.held ? " · HELD" : ""}`;

  const priorEl = byId("detail-prior");
  const priorContext = byId("detail-prior-context");
  const prior = detail.prior_match;
  priorEl.textContent = prior ? prior.relationship : "No previous submission";
  priorContext.hidden = !prior;
  priorContext.textContent = prior
    ? `Ref ${prior.reference} · Earlier ${prior.original_amount} · This request ${prior.request_amount} · ${prior.prior_status}`
    : "";
  byId("detail-screening").textContent = detail.screening;

  const outBanner = byId("detail-outcome-banner");
  if (detail.wrong_choice) {
    outBanner.hidden = false;
    outBanner.className = "detail-outcome-banner bad";
    outBanner.textContent = `Incorrect disposition: chose ${detail.wrong_choice.chosen}, expected ${detail.wrong_choice.expected}. ${detail.wrong_choice.explanation || ""}`;
  } else if (detail.closed_reason) {
    outBanner.hidden = false;
    outBanner.className = "detail-outcome-banner";
    outBanner.textContent = detail.closed_reason;
  } else if (["settled", "reviewed", "rejected"].includes(detail.state)) {
    outBanner.hidden = false;
    outBanner.className = "detail-outcome-banner good";
    outBanner.textContent = detail.last_result || detail.status;
  } else {
    outBanner.hidden = true;
  }

  const recBanner = byId("detail-recovery-banner");
  if (detail.recovery) {
    recBanner.hidden = false;
    recBanner.textContent = `${detail.recovery.reason || "Recovery queue"}: ${detail.recovery.note}`;
  } else {
    recBanner.hidden = true;
  }

  // Parties
  const parties = detail.parties;
  byId("detail-sender-name").textContent = parties.sender_name;
  byId("detail-sender-meta").textContent = `${parties.sender_account_masked} · ${parties.sender_bank}`;
  byId("detail-benef-name").textContent = parties.beneficiary_name;
  byId("detail-benef-meta").textContent = `${parties.beneficiary_account_masked} · ${parties.beneficiary_bank}`;

  // History timeline (update only when event list changes)
  byId("detail-created-time").textContent = `Received ${detail.created_time}`;
  const omittedEl = byId("detail-omitted-note");
  if (detail.omitted_events > 0) {
    omittedEl.hidden = false;
    omittedEl.textContent = `${detail.omitted_events} earlier event(s) omitted`;
  } else {
    omittedEl.hidden = true;
  }
  if (eventsChanged) {
    lastDetailEventsSig = evSig;
    if (changedPayment) eventList.replaceChildren();
    const existingRows = new Map(Array.from(eventList.children, row => [row.dataset.eventKey, row]));
    [...detail.events].reverse().forEach((ev, index) => {
      const key = `${ev.tick}:${ev.seq}`;
      const existing = existingRows.get(key);
      const next = eventList.children[index] || null;
      if (existing) {
        if (existing !== next) eventList.insertBefore(existing, next);
        return;
      }
      const li = document.createElement("li");
      li.dataset.eventKey = key;
      const tm = document.createElement("span");
      tm.className = "detail-event-time";
      tm.textContent = ev.time;
      const txt = document.createElement("span");
      txt.textContent = ev.label;
      li.append(tm, txt);
      eventList.insertBefore(li, next);
    });
    while (eventList.childElementCount > detail.events.length) eventList.lastElementChild.remove();
    if (historyAnchor?.isConnected) {
      scrollBody.scrollTop += historyAnchor.getBoundingClientRect().top
        - scrollBody.getBoundingClientRect().top - historyOffset;
    }
  }

  // Announce state transitions once, never timer ticks
  const stateSig = `${detail.id}:${detail.state}:${detail.status}`;
  if (stateSig !== lastDetailStateAnnounced) {
    lastDetailStateAnnounced = stateSig;
    announce(`${detail.display_id}: ${detail.status}`);
  }
}

function recoveryPrice(option) {
  const price = option.cost ? `${option.cost} CR` : "Free";
  if (option.status === "low CR") return `${price} · low CR`;
  return option.status || price;
}

function renderIncidentBanner(v) {
  latestIncidentView = v;
  const banner = byId("incident-banner");
  const actions = byId("incident-lead-actions");
  const expanded = byId("incident-expanded");
  const options = Object.values(v.recovery_options);
  const active = v.incidents.length > 0;
  const show = active || options.some(option => option.show);
  const sig = JSON.stringify([
    v.boss_active, v.incidents.map(({ remaining_ticks, ...inc }) => inc),
    options, v.paused, incidentExpanded,
  ]);
  if (sig === lastIncidentSig) return;
  lastIncidentSig = sig;

  const focused = document.activeElement;
  const focusWasInBanner = actions.contains(focused);
  banner.hidden = !show;
  byId("incident-calm").hidden = show;
  if (!active) incidentExpanded = false;
  if (!show) {
    if (focusWasInBanner) byId("btn-hud-pause").focus();
    return;
  }

  const outage = v.incidents.some(inc => inc.unmitigated_outage);
  banner.className = "incident-banner" + (outage ? "" : " warn-kind");
  const summary = byId("incident-lead-text");
  summary.replaceChildren();
  const addChip = (text, className) => {
    const chip = document.createElement("span");
    chip.className = className;
    chip.textContent = text;
    summary.append(chip);
  };
  if (v.boss_active) addChip("Boss wave", "incident-heading");
  for (const inc of v.incidents) {
    addChip(`${inc.short_label} ${inc.remaining_seconds}s`, "incident-chip");
  }

  // Keep the same buttons mounted as countdowns, credits and incidents change.
  if (!actions.childElementCount) {
    for (const option of options) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "incident-cta";
      button.dataset.recoveryKey = option.key;
      button.addEventListener("click", () => sendKey(option.key.toLowerCase()));
      actions.append(button);
    }
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "compact-toggle";
    toggle.setAttribute("aria-controls", expanded.id);
    toggle.addEventListener("click", () => {
      incidentExpanded = !incidentExpanded;
      renderIncidentBanner(latestIncidentView);
    });
    actions.append(toggle);
  }
  for (const option of options) {
    const button = actions.querySelector(`[data-recovery-key="${option.key}"]`);
    button.hidden = !option.show;
    button.disabled = v.paused || !option.enabled;
    button.textContent = `${option.key} ${option.label} · ${recoveryPrice(option)}`;
    button.title = option.reason;
  }
  const toggle = actions.lastElementChild;
  toggle.hidden = !active;
  toggle.setAttribute("aria-expanded", String(incidentExpanded));
  toggle.textContent = incidentExpanded ? "Hide details" : "Incident details";

  if (focusWasInBanner && (focused.hidden || focused.disabled)) {
    const nextFocus = active ? toggle : actions.querySelector("button:not([hidden]):not(:disabled)");
    (nextFocus || byId("btn-hud-pause")).focus();
  }

  expanded.hidden = !active || !incidentExpanded;
  expanded.replaceChildren();
  if (!expanded.hidden) {
    for (const inc of v.incidents) {
      const row = document.createElement("div");
      row.className = "incident-sub-item";
      row.textContent = `${inc.label} · ${inc.message}`;
      expanded.append(row);
    }
  }
}

function renderGameView(v, isDemo = false) {
  showView("game");
  const m = v.metrics;
  const isOps = v.ruleset === "operations";

  byId("view-game").classList.toggle("ruleset-operations", isOps);
  byId("hud-mode").textContent = isDemo ? "WATCH DEMO" : v.mode_name.toUpperCase();
  const rulesetBadge = byId("hud-ruleset");
  if (rulesetBadge) {
    rulesetBadge.hidden = !isOps;
    rulesetBadge.textContent = (v.ruleset_label || "OPERATIONS").toUpperCase();
  }
  byId("hud-stage").hidden = isDemo;
  byId("hud-stage").textContent = `Stage ${v.level}/8`;
  byId("hud-boss").hidden = !v.boss_active;
  byId("hud-paused").hidden = isDemo || !v.paused;
  byId("kpi-time-card").hidden = isDemo;
  byId("kpi-integrity-card").hidden = isDemo;
  byId("mobile-clock-chip").hidden = isDemo;
  byId("mobile-integrity-chip").hidden = isDemo;
  byId("btn-hud-pause").hidden = isDemo;

  if (lastQueueRuleset !== v.ruleset) {
    lastQueueRuleset = v.ruleset;
    const colsHead = byId("queue-columns-head");
    if (colsHead) {
      colsHead.innerHTML = isOps
        ? '<span>ID</span><span>Source</span><span class="num-col">Amount</span><span>Attention</span><span>SLA</span>'
        : '<span>Reference</span><span>Source</span><span class="num-col">Amount</span><span>Flags</span><span>State</span><span>SLA</span>';
    }
  }

  // Clock (NEVER in aria-live)
  const clockText = v.remaining_seconds === null ? formatClock(v.elapsed_seconds) : formatClock(v.remaining_seconds);
  const clockUrgent = v.remaining_seconds !== null && v.remaining_seconds <= 10;
  byId("kpi-time-label").textContent = v.remaining_seconds === null ? "Elapsed" : "Time Left";
  const clockEl = byId("hud-clock");
  const displayClock = clockUrgent ? `! ${clockText}` : clockText;
  if (clockEl.textContent !== displayClock) clockEl.textContent = displayClock;
  clockEl.classList.toggle("urgent", clockUrgent);

  const mobileClock = byId("mobile-clock-chip");
  if (mobileClock.textContent !== displayClock) mobileClock.textContent = displayClock;
  mobileClock.classList.toggle("urgent", clockUrgent);

  // Score KPI
  if (lastScoreShown !== m.score) {
    lastScoreShown = m.score;
    byId("kpi-score").textContent = m.score.toLocaleString();
  }

  // Combo KPI + upward-crossing milestones at 10, 25, 50
  if (lastComboShown !== m.combo) {
    const prev = prevComboValue;
    prevComboValue = m.combo;
    lastComboShown = m.combo;
    byId("kpi-combo").textContent = `×${m.combo}`;
    for (const milestone of [10, 25, 50]) {
      if (prev < milestone && m.combo >= milestone) {
        triggerComboMilestone(milestone);
      }
    }
  }

  // Integrity KPI
  const intKey = `${v.mode}:${m.health}:${m.max_health}`;
  if (lastIntegrityKey !== intKey) {
    lastIntegrityKey = intKey;
    const intCard = byId("kpi-integrity-card");
    const pipsEl = byId("kpi-integrity-pips");
    const mobileInt = byId("mobile-integrity-chip");
    if (v.mode === "sandbox") {
      byId("kpi-integrity-text").textContent = "SAFE";
      mobileInt.textContent = "Safe";
      mobileInt.classList.remove("urgent");
      intCard.classList.remove("danger");
      pipsEl.replaceChildren();
    } else {
      byId("kpi-integrity-text").textContent = `${m.health}/${m.max_health}`;
      mobileInt.textContent = `Integrity ${m.health}/${m.max_health}`;
      const low = m.health <= 2;
      mobileInt.classList.toggle("urgent", low);
      intCard.classList.toggle("danger", low);
      pipsEl.replaceChildren();
      for (let i = 0; i < m.max_health; i++) {
        const pip = document.createElement("span");
        pip.className = "pip" + (i >= m.health ? " empty" : low ? " low" : "");
        pipsEl.append(pip);
      }
    }
  }

  // Secondary telemetry strip
  byId("kpi-credits").textContent = `${m.budget.toLocaleString()} CR`;
  byId("tele-accuracy").textContent = `${m.accuracy.toFixed(1)}%`;
  byId("tele-availability").textContent = `${m.availability.toFixed(1)}%`;
  byId("tele-latency").textContent = `${m.avg_latency.toFixed(1)}s`;
  byId("tele-active").textContent = `${m.queue_len}/${m.queue_limit} · ${m.in_transit} flight`;

  const brokerEl = byId("tele-broker");
  brokerEl.textContent = `${v.broker.status} · ${v.broker.utilization}%` + (v.broker.consumer_lag > 0 ? ` (+${v.broker.consumer_lag}s)` : "");
  brokerEl.className = "tele-pill " + (v.broker.status === "CONGESTED" ? "bad" : v.broker.status === "BACKLOG" ? "warn" : "ok");

  const liqEl = byId("tele-liquidity");
  liqEl.textContent = `${v.liquidity.value}%` + (v.liquidity.status !== "HEALTHY" ? ` ${v.liquidity.status}` : "");
  liqEl.className = "tele-pill " + (v.liquidity.status === "CRITICAL" ? "bad" : v.liquidity.status === "STRAINED" ? "warn" : "ok");

  const dlqEl = byId("tele-dlq");
  dlqEl.textContent = String(v.broker.dlq_count);
  dlqEl.className = "tele-pill " + (v.broker.dlq_count > 0 ? "warn" : "");

  // Hub & Lane Network Nodes + Compact Summary Chips + Route Button Lane Status Tags
  const hubNode = byId("node-hub");
  hubNode.classList.toggle("congested", v.broker.status === "CONGESTED");
  byId("hub-broker-label").textContent = `BROKER · ${m.queue_len}/${m.queue_limit}`;
  const brokerW = Math.max(4, Math.round((v.broker.utilization / 100) * 136));
  const brokerBar = byId("hub-broker-bar");
  brokerBar.setAttribute("width", String(brokerW));
  brokerBar.setAttribute("class", "gauge-fill " + (v.broker.status === "CONGESTED" ? "bad" : v.broker.status === "BACKLOG" ? "warn" : ""));

  byId("hub-liq-label").textContent = `LIQUIDITY · ${v.liquidity.value}%`;
  const liqW = Math.max(4, Math.round((v.liquidity.value / Math.max(1, v.liquidity.max)) * 136));
  const liqBar = byId("hub-liq-bar");
  liqBar.setAttribute("width", String(liqW));
  liqBar.setAttribute("class", "gauge-fill " + (v.liquidity.status === "CRITICAL" ? "bad" : v.liquidity.status === "STRAINED" ? "warn" : ""));

  ["INSTANT", "STANDARD", "REVIEW"].forEach(lane => {
    const info = v.lanes[lane];
    const node = byId("node-lane-" + lane);
    const statusText = byId("status-lane-" + lane);
    const pathEl = SVG_PATHS["lane:" + lane];
    const backupEl = SVG_PATHS["backup:" + lane];
    const backupLbl = byId("label-backup-" + lane);
    const sumChip = byId("sum-lane-" + lane);
    const routeTag = byId("tag-lane-" + lane);

    const hasGlow = node.classList.contains("endpoint-glow");
    node.setAttribute("class", `net-node lane-node state-${info.state}` + (hasGlow ? " endpoint-glow" : ""));
    const labelMap = {
      OPEN: "ONLINE",
      BUSY: "PROCESSING",
      SLOW: "SLOW",
      DOWN: "DOWN",
      BACKUP: "BACKUP",
      ISOLATED: `HELD ${info.breaker_remaining_seconds}s`,
    };
    const stateLabel = labelMap[info.state] || info.state;
    statusText.textContent = stateLabel;

    pathEl.classList.toggle("down", info.state === "DOWN");
    pathEl.classList.toggle("isolated", info.state === "ISOLATED");
    pathEl.classList.toggle("slow", info.state === "SLOW");
    pathEl.classList.toggle("active", info.state === "OPEN" || info.state === "BUSY");
    backupEl.classList.toggle("engaged", info.via_backup);
    if (backupLbl) backupLbl.classList.toggle("engaged", info.via_backup);

    if (sumChip) {
      const pretty = lane.charAt(0) + lane.slice(1).toLowerCase();
      sumChip.textContent = `${pretty}: ${stateLabel}`;
      sumChip.className = `lane-chip ${info.state.toLowerCase()}`;
    }

    if (routeTag) {
      if (info.state === "DOWN") {
        routeTag.hidden = false;
        routeTag.textContent = "DOWN";
        routeTag.className = "route-lane-tag down";
      } else if (info.state === "BACKUP") {
        routeTag.hidden = false;
        routeTag.textContent = "BACKUP";
        routeTag.className = "route-lane-tag backup";
      } else if (info.state === "ISOLATED") {
        routeTag.hidden = false;
        routeTag.textContent = `HELD ${info.breaker_remaining_seconds}s`;
        routeTag.className = "route-lane-tag warn";
      } else if (info.state === "SLOW") {
        routeTag.hidden = false;
        routeTag.textContent = "SLOW";
        routeTag.className = "route-lane-tag warn";
      } else {
        routeTag.hidden = true;
      }
    }
  });

  // Sync in-flight packet SVG dots by stable payment_id
  const activeFlightIds = new Set();
  const packetLayer = byId("packet-layer");
  for (const f of v.flights) {
    activeFlightIds.add(f.payment_id);
    let dot = flightDotMap.get(f.payment_id);
    if (!dot) {
      dot = document.createElementNS(SVG_NS, "circle");
      dot.setAttribute("r", "6.5");
      const cls = f.via_backup ? "packet-dot backup" : f.lane === "REVIEW" ? "packet-dot review" : "packet-dot";
      dot.setAttribute("class", cls);
      packetLayer.appendChild(dot);
      flightDotMap.set(f.payment_id, dot);
    }
  }
  for (const [id, dot] of flightDotMap.entries()) {
    if (!activeFlightIds.has(id)) {
      dot.remove();
      flightDotMap.delete(id);
    }
  }

  // Incident Banner directly above Queue
  renderIncidentBanner(v);
  for (const button of byId("incident-lead-actions").querySelectorAll("button")) {
    button.tabIndex = isDemo ? -1 : 0;
  }

  // Policy strip
  const policyEl = byId("policy-strip");
  if (v.policy_strip && policyEl.textContent !== v.policy_strip) {
    policyEl.textContent = v.policy_strip;
  }

  // Reconcile single accessible Queue list strictly keyed by tx.id (never ref or index!)
  byId("queue-count").textContent = `${m.queue_len}/${m.queue_limit}`;
  const listEl = byId("queue-list");
  byId("queue-empty").hidden = v.queue.length > 0;
  const activeIds = new Set();

  v.queue.forEach((tx, index) => {
    activeIds.add(tx.id);
    let entry = queueRowMap.get(tx.id);
    if (!entry) {
      const el = document.createElement("div");
      el.className = "queue-item queue-row";
      el.setAttribute("role", "option");
      el.dataset.paymentId = String(tx.id);

      const refSpan = document.createElement("span");
      refSpan.className = "q-ref";
      const marker = document.createElement("span");
      marker.className = "q-marker";
      marker.setAttribute("aria-hidden", "true");
      const refNum = document.createElement("span");
      refSpan.append(marker, refNum);

      const srcSpan = document.createElement("span");
      srcSpan.className = "q-src";

      const amtSpan = document.createElement("span");
      amtSpan.className = "q-amt";

      const flagsSpan = document.createElement("span");
      flagsSpan.className = "q-flags";

      const stateWrap = document.createElement("span");
      stateWrap.className = "q-state-wrap";
      const statePill = document.createElement("span");
      statePill.className = "state-pill";
      const hintSpan = document.createElement("span");
      hintSpan.className = "q-hint";
      stateWrap.append(statePill, hintSpan);

      const slaSpan = document.createElement("span");
      slaSpan.className = "q-sla";
      const slaTrack = document.createElement("span");
      slaTrack.className = "sla-track";
      const slaFill = document.createElement("span");
      slaFill.className = "sla-fill";
      slaTrack.append(slaFill);
      const slaSec = document.createElement("span");
      slaSec.className = "sla-sec";
      slaSpan.append(slaTrack, slaSec);

      el.append(refSpan, srcSpan, amtSpan, flagsSpan, stateWrap, slaSpan);

      // Clicking or tapping a row selects and opens that ID in one action (never routes; disabled in Demo)
      // Tap focus can move the queue before the synthesized click arrives.
      let touchScroll = null;
      el.addEventListener("pointerdown", e => {
        touchScroll = e.pointerType === "touch" ? byId("queue-card").scrollTop : null;
      });
      el.addEventListener("pointercancel", () => { touchScroll = null; });
      el.addEventListener("click", e => {
        if (latestFrame && latestFrame.state === "demo") return;
        if (e.detail && touchScroll !== null) byId("queue-card").scrollTop = touchScroll;
        touchScroll = null;
        openPaymentById(tx.id);
      });
      el.addEventListener("keydown", e => {
        if (latestFrame && latestFrame.state === "demo") return;
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          e.stopPropagation();
          if (!e.repeat) openPaymentById(tx.id);
        }
      });

      entry = {
        el, marker, refNum, srcSpan, amtSpan, flagsSpan, statePill, hintSpan, slaFill, slaSec,
        flagSig: "", stateSig: "", totalSla: tx.total_sla_ticks, remainingTicks: tx.remaining_ticks,
        deadlineHeld: tx.deadline_held,
      };
      queueRowMap.set(tx.id, entry);
      listEl.append(el);
    }

    // Preserve exact engine arrival order; never sort by urgency
    if (listEl.children[index] !== entry.el) {
      listEl.insertBefore(entry.el, listEl.children[index] || null);
    }

    const isHighlighted = v.detail ? tx.opened : tx.selected;
    entry.el.tabIndex = !isDemo && isHighlighted ? 0 : -1;
    entry.el.classList.toggle("selected", Boolean(isHighlighted));
    entry.el.classList.toggle("urgent-sla", tx.sla_urgency === "bad" && !tx.deadline_held);
    entry.el.setAttribute("aria-selected", String(Boolean(isHighlighted)));
    entry.marker.textContent = isHighlighted ? ">" : "";

    const refLabel = isOps ? tx.display_id : ("#" + tx.reference);
    if (entry.refNum.textContent !== refLabel) entry.refNum.textContent = refLabel;
    if (entry.srcSpan.textContent !== tx.source) entry.srcSpan.textContent = tx.source;
    const amtLabel = formatCredits(tx.cents) + " CR";
    if (entry.amtSpan.textContent !== amtLabel) entry.amtSpan.textContent = amtLabel;

    const flagSig = isOps
      ? `ops:${tx.attention}:${tx.attention_label || ""}`
      : `std:${tx.duplicate}:${tx.risk}:${tx.urgent}:${tx.from_dlq}`;
    if (entry.flagSig !== flagSig) {
      entry.flagSig = flagSig;
      buildFlagsDom(entry.flagsSpan, tx, isOps);
    }

    const stSig = isOps ? `ops:${tx.state}` : `std:${tx.state}`;
    if (entry.stateSig !== stSig) {
      entry.stateSig = stSig;
      entry.statePill.textContent = isOps ? "" : tx.state;
      entry.statePill.className = `state-pill state-${tx.state}`;
      entry.hintSpan.textContent = isOps ? "" : (tx.hint || "");
    }

    entry.totalSla = tx.total_sla_ticks;
    entry.remainingTicks = tx.remaining_ticks;
    entry.deadlineHeld = Boolean(tx.deadline_held);

    const secText = tx.deadline_held
      ? `HELD ${tx.remaining_seconds}s`
      : tx.sla_urgency === "bad"
        ? `! ${tx.remaining_seconds}s`
        : `${tx.remaining_seconds}s`;
    if (entry.slaSec.textContent !== secText) entry.slaSec.textContent = secText;

    const slaCls = tx.deadline_held ? "held" : tx.sla_urgency === "bad" ? "bad" : tx.sla_urgency === "warn" ? "warn" : "";
    entry.slaSec.className = "sla-sec" + (slaCls ? " " + slaCls : "");
    entry.slaFill.className = "sla-fill" + (slaCls ? " " + slaCls : "");
  });

  for (const [id, entry] of queueRowMap.entries()) {
    if (!activeIds.has(id)) {
      entry.el.remove();
      queueRowMap.delete(id);
    }
  }

  // Render Payment Detail Panel (Desktop 40/60 split or Mobile sheet)
  renderPaymentDetailPanel(v);

  // 1. Selected Summary (strictly bound to queue.find(q => q.selected); suppresses hints in Operations)
  const selectedTx = v.queue.find(q => q.selected) || null;
  const selSummaryBox = byId("selected-summary");
  const selMain = byId("sel-summary-main");
  const selHintEl = byId("sel-summary-hint");
  const cardSelBody = byId("status-selected-body");
  const cardSelMeta = byId("status-selected-meta");

  if (selectedTx) {
    const dlTxt = selectedTx.deadline_held
      ? `HELD ${selectedTx.remaining_seconds}s`
      : selectedTx.sla_urgency === "bad"
        ? `! ${selectedTx.remaining_seconds}s`
        : `${selectedTx.remaining_seconds}s`;
    selSummaryBox.classList.remove("empty");
    if (isOps) {
      selMain.textContent = `Selected ${selectedTx.display_id} · ${selectedTx.source} · ${formatCredits(selectedTx.cents)} CR · ${dlTxt}`;
      selHintEl.textContent = "Tap a row or press Enter to inspect";
      cardSelBody.textContent = `${selectedTx.display_id} · ${selectedTx.source} · ${formatCredits(selectedTx.cents)} CR · ${dlTxt}`;
      cardSelMeta.textContent = "Open payment with Enter to inspect evidence before routing.";
    } else {
      const flagWords = [];
      if (selectedTx.duplicate) flagWords.push("REPEAT");
      if (selectedTx.risk) flagWords.push("RISK");
      if (selectedTx.urgent) flagWords.push("URGENT");
      if (!flagWords.length) flagWords.push("REGULAR");
      if (selectedTx.from_dlq) flagWords.push("From DLQ");

      selMain.textContent = `Selected #${selectedTx.reference} · ${selectedTx.source} · ${formatCredits(selectedTx.cents)} CR · ${selectedTx.state} · ${dlTxt}`;
      selHintEl.textContent = `${selectedTx.hint} (${selectedTx.permitted_action})`;
      cardSelBody.textContent = `#${selectedTx.reference} · ${selectedTx.source} · ${formatCredits(selectedTx.cents)} CR · ${selectedTx.state} · ${dlTxt}`;
      cardSelMeta.textContent = `${flagWords.join(" · ")} — ${selectedTx.hint} (${selectedTx.permitted_action})`;
    }
  } else {
    selSummaryBox.classList.add("empty");
    selMain.textContent = "Waiting for payments";
    selHintEl.textContent = "";
    cardSelBody.textContent = "Waiting for payments";
    cardSelMeta.textContent = "";
  }

  // 2. In Transit (strictly separate from selection)
  const transitEl = byId("status-transit-body");
  if (v.flights.length) {
    transitEl.className = "status-card-body info";
    transitEl.textContent = v.flights
      .slice(-3)
      .map(f => `#${f.reference} → ${f.lane}${f.via_backup ? " (Backup)" : ""}`)
      .join(" · ");
  } else {
    transitEl.className = "status-card-body muted-text";
    transitEl.textContent = "No payments in transit";
  }

  // 3. Last Event (strictly separate from selection and in-transit)
  const msgEl = byId("game-message");
  msgEl.textContent = lastEventFeedback.text;
  msgEl.className = `status-card-body ${lastEventFeedback.kind || "info"}`;

  // Mission Objectives
  const objSig = JSON.stringify(v.objectives);
  if (objSig !== lastObjectivesSig) {
    lastObjectivesSig = objSig;
    const strip = byId("objectives-strip");
    strip.replaceChildren();
    v.objectives.forEach(o => {
      const span = document.createElement("span");
      span.className = "obj-pill " + (o.met ? "met" : "miss");
      span.textContent = `${o.met ? "✓" : "!"} ${o.label}: ${o.actual} (${o.target})`;
      strip.append(span);
    });
  }

  // Controls state, availability & legible reasons (never highlight correct route for NEW!)
  const c = v.controls;
  const r = v.control_reasons || {};
  [1, 2, 3, 4].forEach(num => {
    const btn = byId(`btn-route-${num}`);
    btn.setAttribute("aria-disabled", String(!c.can_route));
    btn.title = r.route || "";
  });

  const checkBtn = byId("btn-check");
  const activeState = v.detail ? v.detail.state : (selectedTx ? selectedTx.state : null);
  const checkLabel = activeState === "MISMATCH"
    ? '<kbd>C</kbd> Reconcile'
    : '<kbd>C</kbd> Check';
  if (checkBtn.innerHTML !== checkLabel) checkBtn.innerHTML = checkLabel;
  checkBtn.classList.toggle("highlight", c.can_check);
  checkBtn.setAttribute("aria-disabled", String(!c.can_check));
  checkBtn.title = r.check || "";

  const openSelBtn = byId("btn-open-selected");
  if (openSelBtn) {
    openSelBtn.hidden = Boolean(v.detail);
    openSelBtn.disabled = !selectedTx;
  }

  const retryPayBtn = byId("btn-retry");
  retryPayBtn.classList.toggle("highlight", c.can_retry);
  retryPayBtn.setAttribute("aria-disabled", String(!c.can_retry));
  retryPayBtn.title = r.retry || "";

  const recoveryButtons = {
    failover: "btn-failover",
    breaker: "btn-breaker",
    dlq: "btn-dlq",
    rebalance: "btn-liquidity",
  };
  for (const [name, id] of Object.entries(recoveryButtons)) {
    const option = v.recovery_options[name];
    const button = byId(id);
    button.classList.toggle("highlight", !v.paused && option.enabled && option.show);
    button.setAttribute("aria-disabled", String(v.paused || !option.enabled));
    button.title = option.reason;
    let price = name === "failover" ? byId("btn-failover-cost") : button.querySelector(".recovery-price");
    if (!price) {
      price = document.createElement("span");
      price.className = "recovery-price";
      button.append(" ", price);
    }
    price.textContent = recoveryPrice(option);
  }
  byId("btn-dlq-badge").textContent = String(v.broker.dlq_count);

  const pauseLabel = v.paused ? '<kbd>P</kbd> Resume' : '<kbd>P</kbd> Pause';
  for (const id of ["btn-pause", "btn-hud-pause"]) {
    const button = byId(id);
    if (button.innerHTML !== pauseLabel) button.innerHTML = pauseLabel;
  }
  for (const button of byId("action-dock").querySelectorAll("button")) {
    button.tabIndex = isDemo ? -1 : 0;
  }
  byId("more-clock-note").textContent = v.paused
    ? "Simulation paused · Press P to resume"
    : "Shift clock running · Press P to pause";
}

function applyDemoHighlight(demo) {
  const tgt = demo && demo.target ? demo.target : null;
  const sig = tgt ? `${demo.panel}:${tgt.type}:${tgt.id}:${tgt.payment_id || ""}` : "";
  if (sig === lastDemoTargetSig) return;
  clearDemoHighlight();
  lastDemoTargetSig = sig;
  if (!tgt) return;

  let domEl = null;
  let svgEl = null;
  if (tgt.type === "payment") {
    if (demo.panel === "details") {
      domEl = byId("payment-detail-panel");
    } else if (tgt.payment_id && queueRowMap.has(Number(tgt.payment_id))) {
      domEl = queueRowMap.get(Number(tgt.payment_id)).el;
    }
  } else if (tgt.type === "lane") {
    if (tgt.id === "HUB") {
      svgEl = byId("node-hub");
      domEl = byId("topology-card");
    } else {
      svgEl = byId(`node-lane-${tgt.id}`);
      domEl = byId(`sum-lane-${tgt.id}`);
    }
  } else if (tgt.type === "control") {
    domEl = byId(`btn-${tgt.id}`);
  } else if (tgt.type === "upgrade") {
    const idx = Number(tgt.id);
    const cards = byId("shop-grid").children;
    if (Number.isInteger(idx) && cards[idx]) domEl = cards[idx];
  } else if (tgt.type === "metric") {
    if (tgt.id === "grade") domEl = byId("demo-rep-grade");
    else if (tgt.id === "accuracy") domEl = byId("demo-rep-acc-card");
    else if (tgt.id === "availability") domEl = byId("demo-rep-avail-card");
  } else if (tgt.type === "audit") {
    domEl = byId("audit-list");
  }

  if (svgEl) {
    svgEl.classList.add("demo-highlight-svg");
    currentDemoHighlightSvg = svgEl;
  }
  if (domEl && !domEl.closest("[hidden]")) {
    domEl.classList.add("demo-highlight");
    currentDemoHighlightEl = domEl;
    if (typeof domEl.scrollIntoView === "function") {
      try {
        domEl.scrollIntoView({ block: "nearest", inline: "nearest", behavior: reducedMotionQuery.matches ? "auto" : "smooth" });
      } catch {
        domEl.scrollIntoView({ block: "nearest" });
      }
    }
  }
}

function renderDemoReportView(demo) {
  showView("demo_report");
  const repWrap = demo.report;
  if (!repWrap) return;
  const rep = repWrap.report;
  byId("demo-rep-title").textContent = demo.state === "complete" ? "Demo complete" : "Sample shift report";
  byId("demo-rep-sub").textContent = repWrap.label || "Demo results • Not saved";
  const gradeEl = byId("demo-rep-grade");
  gradeEl.textContent = rep.grade;
  gradeEl.className = `grade-badge grade-${rep.grade}`;

  byId("demo-rep-score").textContent = Number(repWrap.score || 0).toLocaleString();
  byId("demo-rep-accuracy").textContent = `${Number(repWrap.accuracy ?? 100).toFixed(1)}%`;
  byId("demo-rep-availability").textContent = `${Number(repWrap.availability ?? 100).toFixed(1)}%`;
  byId("demo-rep-combo").textContent = `×${repWrap.best_combo ?? 0}`;
  byId("demo-rep-incidents").textContent = String(repWrap.incidents_resolved ?? 0);

  const tbody = byId("demo-rep-table-body");
  tbody.replaceChildren();
  (repWrap.table_rows || []).forEach(([m1, v1, m2, v2]) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${escapeHtml(m1)}</td><td class="num">${escapeHtml(v1)}</td><td>${escapeHtml(m2)}</td><td class="num">${escapeHtml(v2)}</td>`;
    tbody.append(tr);
  });

  const objList = byId("demo-rep-objectives");
  objList.replaceChildren();
  (rep.objectives || []).forEach(o => {
    const li = document.createElement("li");
    const left = document.createElement("span");
    left.textContent = `${o.label} (${o.target}) — ${o.actual}`;
    const badge = document.createElement("span");
    badge.className = "obj-status " + (o.met ? "pass" : "miss");
    badge.textContent = o.met ? "PASS" : "MISS";
    li.append(left, badge);
    objList.append(li);
  });

  const insights = byId("demo-rep-insights");
  insights.replaceChildren();
  (rep.insights || []).forEach(text => {
    const li = document.createElement("li");
    li.textContent = text;
    insights.append(li);
  });

  byId("demo-complete-actions").hidden = demo.state !== "complete";
}

function renderDemoView(frame) {
  const demo = frame.demo;
  if (!demo) return;
  consoleEl.classList.add("demo-watching");
  byId("demo-chrome").hidden = false;

  const elapsedStr = formatClock(Math.floor((demo.elapsed_ticks || 0) / 10));
  const totalStr = formatClock(Math.floor((demo.duration_ticks || 900) / 10));
  const pausedSuffix = demo.state === "paused" ? " • PAUSED" : "";
  byId("demo-header-text").textContent = `DEMO • ${elapsedStr} / ${totalStr} • Not saved${pausedSuffix}`;
  byId("demo-chapter-pill").textContent = demo.chapter_title || demo.chapter || "Watch Demo";

  const exBadge = byId("demo-example-badge");
  if (demo.example_label) {
    exBadge.hidden = false;
    exBadge.textContent = demo.example_label;
  } else {
    exBadge.hidden = true;
  }

  const playingControls = byId("demo-controls-playing");
  playingControls.hidden = demo.state === "complete" || demo.state === "error";
  const pauseBtn = byId("demo-btn-pause");
  if (pauseBtn) {
    pauseBtn.innerHTML = demo.state === "paused" ? '<kbd>P</kbd> Resume' : '<kbd>P</kbd> Pause';
  }

  const actChip = byId("demo-action-chip");
  if (demo.action) {
    actChip.hidden = false;
    actChip.textContent = demo.shortcut ? `AUTO [${demo.shortcut}] ${demo.action}` : `AUTO ${demo.action}`;
  } else {
    actChip.hidden = true;
  }

  const capText = demo.caption || "";
  byId("demo-caption-text").textContent = capText;
  if (capText && capText !== lastDemoCaptionAnnounced) {
    lastDemoCaptionAnnounced = capText;
    const srEl = byId("demo-sr-caption");
    if (srEl) srEl.textContent = capText;
  }

  if (demo.state === "error") {
    showView("demo_error");
    byId("demo-error-text").textContent = demo.error_message || "Demo interrupted. Restart or return to the menu.";
  } else if (demo.panel === "report" || demo.state === "complete") {
    renderDemoReportView(demo);
  } else if (demo.panel === "shop") {
    renderShopView(frame.view);
  } else if (demo.panel === "audit") {
    renderAuditView(frame.view);
  } else {
    renderGameView(frame.view, true);
  }

  applyDemoHighlight(demo);
}

function renderShopView(v) {
  showView("shop");
  byId("shop-credits").textContent = `Credits: ${v.metrics.budget.toLocaleString()}`;
  const grid = byId("shop-grid");
  grid.replaceChildren();
  v.upgrades.forEach(u => {
    const card = document.createElement("div");
    card.className = "shop-card";
    const top = document.createElement("div");
    top.className = "shop-card-top";
    const h3 = document.createElement("h3");
    h3.textContent = u.name;
    const tier = document.createElement("span");
    tier.className = "pill" + (u.tier === u.max_tier ? " accent" : "");
    tier.textContent = `Tier ${u.tier}/${u.max_tier}`;
    top.append(h3, tier);

    const p = document.createElement("p");
    p.textContent = u.desc;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.dataset.upgradeKey = u.key;
    btn.disabled = !u.can_afford || (latestFrame && latestFrame.state === "demo");
    btn.innerHTML = u.cost === null ? "MAX TIER" : `<kbd>${u.key}</kbd> Buy · ${u.cost} CR`;
    btn.addEventListener("click", () => {
      if (latestFrame && latestFrame.state === "demo") return;
      sendKey(u.key);
    });

    card.append(top, p, btn);
    grid.append(card);
  });
  const msg = byId("shop-message");
  msg.textContent = v.message.text;
  msg.className = `game-message ${v.message.kind || "info"}`;
}

function renderAuditView(v) {
  showView("audit");
  byId("audit-kpi-pill").textContent = `Availability ${v.metrics.availability.toFixed(1)}% · Broker ${v.broker.status} · Liq ${v.liquidity.value}%`;

  const tab = v.audit_tab === "payments" ? "payments" : "log";
  const payments = Array.isArray(v.audit_payments) ? v.audit_payments : [];
  byId("audit-payments-count").textContent = `(${payments.length})`;
  for (const name of ["log", "payments"]) {
    const button = byId(`audit-tab-${name}`);
    button.setAttribute("aria-selected", String(tab === name));
    button.tabIndex = tab === name ? 0 : -1;
  }
  byId("audit-log-panel").hidden = tab !== "log";
  byId("audit-payments-panel").hidden = tab !== "payments";

  if (tab === "log") {
    const list = byId("audit-list");
    list.replaceChildren();
    if (!v.audit_log.length) {
      const empty = document.createElement("div");
      empty.className = "audit-row";
      empty.textContent = "No confirmed incidents or completions recorded yet.";
      list.append(empty);
      return;
    }
    v.audit_log.forEach(item => {
      const row = document.createElement("div");
      row.className = `audit-row ${item.kind}`;
      const t = document.createElement("span");
      t.textContent = `${item.time_seconds.toFixed(1)}s`;
      const k = document.createElement("span");
      k.textContent = item.kind.toUpperCase();
      const m = document.createElement("span");
      m.textContent = item.message;
      row.append(t, k, m);
      list.append(row);
    });
    return;
  }

  const listEl = byId("audit-payments-list");
  const detPanel = byId("audit-detail-panel");
  const detail = v.audit_detail || null;

  if (detail) {
    listEl.hidden = true;
    detPanel.hidden = false;
    byId("audit-det-id").textContent = detail.display_id;
    const st = byId("audit-det-status");
    st.textContent = detail.status;
    st.className = `state-pill state-${detail.state}`;
    byId("audit-det-ref").textContent = `Ref ${detail.reference}`;
    byId("audit-det-src").textContent = detail.source_name;
    byId("audit-det-purpose").textContent = detail.purpose;
    byId("audit-det-amt").textContent = detail.amount_display;
    byId("audit-det-priority").textContent = detail.priority;
    byId("audit-det-processing").textContent = `Lane: ${detail.lane || "None"} · Dispatches: ${detail.attempts}`;
    byId("audit-det-prior").textContent = detail.prior_match ? detail.prior_match.summary : "None";
    byId("audit-det-screening").textContent = detail.screening;
    const outEl = byId("audit-det-outcome");
    if (detail.wrong_choice) {
      outEl.hidden = false;
      outEl.className = "detail-outcome-banner bad";
      outEl.textContent = `Incorrect disposition: chose ${detail.wrong_choice.chosen}, expected ${detail.wrong_choice.expected}. ${detail.wrong_choice.explanation || ""}`;
    } else if (detail.closed_reason) {
      outEl.hidden = false;
      outEl.className = "detail-outcome-banner";
      outEl.textContent = detail.closed_reason;
    } else {
      outEl.hidden = true;
    }
    byId("audit-det-sender-name").textContent = detail.parties.sender_name;
    byId("audit-det-sender-meta").textContent = `${detail.parties.sender_account_masked} · ${detail.parties.sender_bank}`;
    byId("audit-det-benef-name").textContent = detail.parties.beneficiary_name;
    byId("audit-det-benef-meta").textContent = `${detail.parties.beneficiary_account_masked} · ${detail.parties.beneficiary_bank}`;
    const om = byId("audit-det-omitted");
    om.hidden = !(detail.omitted_events > 0);
    if (detail.omitted_events > 0) om.textContent = `${detail.omitted_events} earlier event(s) omitted`;
    const evList = byId("audit-det-events");
    evList.replaceChildren();
    detail.events.forEach(ev => {
      const li = document.createElement("li");
      const tm = document.createElement("span");
      tm.className = "detail-event-time";
      tm.textContent = ev.time;
      const txt = document.createElement("span");
      txt.textContent = ev.label;
      li.append(tm, txt);
      evList.append(li);
    });
    return;
  }

  detPanel.hidden = true;
  listEl.hidden = false;
  const sig = JSON.stringify({ sel: v.audit_selection, count: payments.length, top: payments[0]?.id, topT: payments[0]?.last_activity_tick });
  if (sig === lastAuditPaymentsSig) return;
  lastAuditPaymentsSig = sig;
  listEl.replaceChildren();
  if (!payments.length) {
    const empty = document.createElement("div");
    empty.className = "audit-row";
    empty.textContent = "No payments recorded in this shift yet.";
    listEl.append(empty);
    return;
  }
  payments.forEach((item, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "audit-pay-row" + (idx === v.audit_selection ? " selected" : "");
    btn.dataset.paymentId = String(item.id);
    btn.setAttribute("role", "option");
    btn.setAttribute("aria-selected", String(idx === v.audit_selection));
    btn.tabIndex = idx === v.audit_selection ? 0 : -1;
    btn.innerHTML =
      `<span class="mono-strong">${escapeHtml(item.display_id)}</span>` +
      `<span>${escapeHtml(item.source)}</span>` +
      `<span class="num-col">${escapeHtml(item.amount_display)}</span>` +
      `<span>${escapeHtml(item.status)}</span>` +
      `<span class="num-col">${escapeHtml(item.last_activity_time)}</span>`;
    btn.addEventListener("click", () => openPaymentById(item.id));
    listEl.append(btn);
  });
}

function renderResultsView(v) {
  showView("results");
  byId("res-debrief-btn").hidden = !v.debrief_available;
  byId("res-title").textContent = v.title;
  const rsLabel = v.ruleset === "operations" ? ` · ${v.ruleset_label || "Operations"}` : "";
  byId("res-sub").textContent = `${v.mode_name}${rsLabel} · ${v.difficulty.toUpperCase()} · ${v.report.summary}`;

  const gradeEl = byId("res-grade");
  gradeEl.textContent = v.report.grade;
  gradeEl.className = `grade-badge grade-${v.report.grade}`;

  // Prioritized key outcomes
  byId("res-hero-score").textContent = Number(v.score || 0).toLocaleString();
  const bestEl = byId("res-hero-best");
  if (v.mode === "sandbox") {
    bestEl.textContent = "Practice";
  } else if (v.personal_best !== null && v.personal_best !== undefined) {
    bestEl.textContent = Number(v.personal_best).toLocaleString() + (v.is_new_best ? " ★" : "");
  } else {
    bestEl.textContent = "Not saved";
  }
  byId("res-hero-accuracy").textContent = `${Number(v.accuracy ?? 100).toFixed(1)}%`;
  byId("res-hero-combo").textContent = `×${v.best_combo ?? 0}`;
  byId("res-hero-incidents").textContent = v.incidents_total > 0
    ? `${v.incidents_resolved}/${v.incidents_total}`
    : String(v.incidents_resolved ?? 0);

  // Single attributable actionable tip (omit if none)
  const tipEl = byId("res-tip");
  if (v.report && v.report.actionable_tip) {
    tipEl.hidden = false;
    tipEl.textContent = `Actionable tip: ${v.report.actionable_tip}`;
  } else {
    tipEl.hidden = true;
    tipEl.textContent = "";
  }

  const tbody = byId("res-table-body");
  tbody.replaceChildren();
  v.table_rows.forEach(([m1, v1, m2, v2]) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${escapeHtml(m1)}</td><td class="num">${escapeHtml(v1)}</td><td>${escapeHtml(m2)}</td><td class="num">${escapeHtml(v2)}</td>`;
    tbody.append(tr);
  });

  const objList = byId("res-objectives");
  objList.replaceChildren();
  v.report.objectives.forEach(o => {
    const li = document.createElement("li");
    const left = document.createElement("span");
    left.textContent = `${o.label} (${o.target}) — ${o.actual}`;
    const badge = document.createElement("span");
    badge.className = "obj-status " + (o.met ? "pass" : "miss");
    badge.textContent = o.met ? "PASS" : "MISS";
    li.append(left, badge);
    objList.append(li);
  });

  const insights = byId("res-insights");
  insights.replaceChildren();
  v.report.insights.forEach(text => {
    const li = document.createElement("li");
    li.textContent = text;
    insights.append(li);
  });

  const achWrap = byId("res-achievements-wrap");
  const achBox = byId("res-achievements");
  achBox.replaceChildren();
  if (v.new_achievements.length) {
    achWrap.hidden = false;
    v.new_achievements.forEach(a => {
      const chip = document.createElement("span");
      chip.className = "ach-chip";
      chip.textContent = `+ ${a.title}`;
      chip.title = a.desc;
      achBox.append(chip);
    });
  } else {
    achWrap.hidden = true;
  }

  byId("res-save-status").textContent = v.save_status;
}

function renderDebriefView(v) {
  showView("debrief");
  const body = byId("debrief-rows");
  const signature = JSON.stringify(v);
  if (body.dataset.rendered === signature) return;
  body.dataset.rendered = signature;

  byId("debrief-page").textContent = `Page ${v.page} of ${v.pages}`;
  const omitted = byId("debrief-omitted");
  omitted.hidden = v.omitted === 0;
  omitted.textContent = v.omitted ? `${v.omitted} earlier events omitted.` : "";
  byId("debrief-prev").setAttribute("aria-disabled", String(v.page === 1));
  byId("debrief-next").setAttribute("aria-disabled", String(v.page === v.pages));

  body.replaceChildren();
  for (const { time, summary } of v.rows) {
    const row = body.insertRow();
    row.insertCell().textContent = time;
    row.insertCell().textContent = summary;
  }
  if (!v.rows.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = 2;
    cell.textContent = "No events recorded.";
  }
}

function renderAchievementsView(v) {
  showView("achievements");
  byId("ach-stats").textContent = `Finished runs: ${v.runs} · Correct routes: ${v.correct} · ${storageStatus()}`;
  const grid = byId("ach-grid");
  grid.replaceChildren();
  v.items.forEach(item => {
    const card = document.createElement("div");
    card.className = "ach-card" + (item.unlocked ? " unlocked" : "");
    const strong = document.createElement("strong");
    strong.textContent = `${item.unlocked ? "[X]" : "[ ]"} ${item.title}`;
    const small = document.createElement("small");
    small.textContent = item.desc;
    card.append(strong, small);
    if (item.progress) {
      const prog = document.createElement("div");
      prog.className = "ach-progress";
      const track = document.createElement("div");
      track.className = "ach-progress-track";
      const fill = document.createElement("div");
      fill.className = "ach-progress-fill";
      const pct = Math.min(100, Math.round((item.progress.current / Math.max(1, item.progress.target)) * 100));
      fill.style.width = `${pct}%`;
      track.append(fill);
      const label = document.createElement("span");
      label.className = "ach-progress-label";
      label.textContent = `${item.progress.current}/${item.progress.target}`;
      prog.append(track, label);
      card.append(prog);
    }
    grid.append(card);
  });
  const legacySection = byId("ach-legacy-section");
  const legacyGrid = byId("ach-legacy-grid");
  const legacyItems = Array.isArray(v.legacy_items) ? v.legacy_items : [];
  if (legacySection && legacyGrid) {
    legacyGrid.replaceChildren();
    legacySection.hidden = legacyItems.length === 0;
    legacyItems.forEach(item => {
      const card = document.createElement("div");
      card.className = "ach-card unlocked";
      const strong = document.createElement("strong");
      strong.textContent = `[X] ${item.title}`;
      const small = document.createElement("small");
      small.textContent = item.desc;
      card.append(strong, small);
      legacyGrid.append(card);
    });
  }
}

function storageStatus() {
  if (storageFailure) return storageFailure;
  if (saveEnabled === false) return "Saving paused (session only)";
  if (hasSavedProfile) return "Saved locally in this browser";
  return "No saved progress yet";
}

function storageNotice() {
  return storageStatus() + (clearFailed ? " · Could not clear saved data. Try again from Records." : "");
}

function updateSaveUi() {
  const label = saveEnabled === null ? "Session Only"
    : saveEnabled === false ? "Save Paused"
    : storageFailure ? "Save Pending" : "Save On";
  const status = `Online · Payment Rush 2.4 · ${storageNotice()}`;
  if (saveToggleBtn.textContent !== label) saveToggleBtn.textContent = label;
  saveToggleBtn.disabled = saveEnabled === null || session.state === "demo";
  saveToggleBtn.setAttribute("aria-pressed", String(saveEnabled === true));
  if (!storageFailure && document.activeElement === saveRetryBtn) saveToggleBtn.focus();
  saveRetryBtn.hidden = !storageFailure;
  saveRetryBtn.disabled = session.state === "demo";
  if (statusEl.textContent !== status) {
    statusEl.textContent = status;
    session.set_storage_status(storageStatus());
  }
}

function recordStorageFailure(message, now) {
  storageFailure = message;
  const delay = STORAGE_RETRY_DELAYS[storageRetryIndex++];
  storageRetryAt = delay === undefined ? Infinity : now + delay;
}

function syncBrowserPersistence(now) {
  // Use the existing snapshot loop without writing on every frame after a failure.
  if (session.state === "demo" || now < storageRetryAt) return;
  if (saveEnabled === null) {
    saveEnabled = browserStorage.isSaveEnabled();
    if (saveEnabled === null) {
      recordStorageFailure("Could not read save settings. Progress is in this tab.", now);
      return;
    }
    session.set_persistence(saveEnabled);
  }
  if (pendingSavePreference) {
    if (!browserStorage.setSaveEnabled(saveEnabled)) {
      const message = saveEnabled ? "Could not enable saving. Changes are unsaved."
        : "Saving paused for this tab. Pause could not be saved.";
      recordStorageFailure(message, now);
      return;
    }
    pendingSavePreference = false;
  }
  if (!profileLoaded) {
    const saved = browserStorage.loadProfile();
    if (saved === undefined) {
      const message = saveEnabled ? "Could not read saved data. Progress is in this tab."
        : "Saving paused. Could not read saved data.";
      recordStorageFailure(message, now);
      return;
    }
    const hasSessionProgress = session.profile_revision !== 0;
    hasSavedProfile = saved !== null && session.import_profile(saved, hasSessionProgress);
    profileLoaded = true;
    if (!hasSessionProgress && lastSavedRevision === null) lastSavedRevision = session.profile_revision;
  }
  const revision = session.profile_revision;
  if (saveEnabled && revision !== lastSavedRevision) {
    if (!browserStorage.saveProfile(session.export_profile(true))) {
      recordStorageFailure("Changes are unsaved. Retry storage to save progress.", now);
      return;
    }
    lastSavedRevision = revision;
    hasSavedProfile = true;
  }
  storageFailure = "";
  storageRetryIndex = 0;
  storageRetryAt = 0;
}

function retryBrowserPersistence() {
  storageRetryAt = 0;
  storageRetryIndex = 0;
  renderSnapshot();
}

function formatUtcTimestamp(ts) {
  if (!ts) return "—";
  return ts.replace("T", " ").replace("Z", "").slice(0, 16);
}

let renderedPerformance = "";

function renderPerformance({ history_note, groups }, notes) {
  const signature = JSON.stringify([history_note, groups, notes]);
  if (signature === renderedPerformance) return;
  byId("rec-performance-history").textContent = history_note;
  byId("rec-performance-empty").hidden = groups.length > 0;
  const notesEl = byId("rec-performance-notes");
  notesEl.textContent = notes.join(" ");
  notesEl.hidden = groups.length === 0;
  const cards = groups.map(group => {
    const card = document.createElement("li");
    const heading = document.createElement("h4");
    heading.textContent = group.label;
    const metrics = document.createElement("dl");
    for (const [label, value, metric] of [
      ["Shifts", group.samples],
      ["Avg. accuracy", group.accuracy, "accuracy"],
      ["Avg. availability", group.availability, "availability"],
      ["Best combo", group.best_combo, "best_combo"],
      ["Best grade", group.best_grade, "grade"],
      ["Score change", group.score_change, "score"],
    ]) {
      const term = document.createElement("dt");
      const detail = document.createElement("dd");
      const known = metric ? group.metric_samples?.[metric] : undefined;
      term.textContent = known === undefined ? label : `${label} (${known}/${group.samples} known)`;
      detail.textContent = value ?? "—";
      metrics.append(term, detail);
    }
    card.append(heading, metrics);
    return card;
  });
  byId("rec-performance-groups").replaceChildren(...cards);
  renderedPerformance = signature;
}

function renderRecordsView(v) {
  showView("records");
  byId("rec-career").textContent = `Career cleared: ${v.career_completed}/8 · Missions unlocked: ${v.career_unlocked} · ${storageNotice()}`;
  renderPerformance(v.performance, v.performance_notes);

  const tbody = byId("rec-table-body");
  tbody.replaceChildren();
  if (!v.rows.length) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>No records yet. Complete a shift to record your best score.</td><td class="num">-</td>`;
    tbody.append(tr);
  } else {
    v.rows.forEach(r => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${escapeHtml(r.label)}</td><td class="num">${r.score.toLocaleString()}</td>`;
      tbody.append(tr);
    });
  }

  const legacySection = byId("rec-legacy-section");
  const legacyBody = byId("rec-legacy-body");
  const legacyRows = Array.isArray(v.legacy_rows) ? v.legacy_rows : [];
  if (legacySection && legacyBody) {
    legacyBody.replaceChildren();
    legacySection.hidden = legacyRows.length === 0;
    legacyRows.forEach(r => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${escapeHtml(r.label)}</td><td class="num">${r.score.toLocaleString()}</td>`;
      legacyBody.append(tr);
    });
  }

  const history = Array.isArray(v.history) ? v.history : [];
  byId("rec-history-heading").textContent = `Recent Shift History (${history.length})`;
  const hbody = byId("rec-history-body");
  hbody.replaceChildren();
  if (!history.length) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td colspan="6">No completed shifts recorded yet. Sandbox and abandoned runs are not added to history.</td>`;
    hbody.append(tr);
  } else {
    history.forEach(item => {
      const tr = document.createElement("tr");
      const rsTag = item.ruleset === "operations" ? " · Operations" : "";
      const legTag = item.legacy ? ' <span class="legacy-tag">Legacy</span>' : "";
      const modeDetail = item.mode === "career"
        ? `${item.mode_name} · S${item.stage}`
        : `${item.mode_name}${rsTag} · ${item.difficulty.toUpperCase()}`;
      const outcomeLabel = item.won ? "CLEARED" : "ENDED";
      const score = item.score?.toLocaleString() ?? "—";
      const accuracy = item.accuracy == null ? "—" : `${item.accuracy.toFixed(1)}%`;
      const grade = item.grade
        ? `<span class="mini-grade grade-${escapeHtml(item.grade)}">${escapeHtml(item.grade)}</span>` : "—";
      tr.innerHTML =
        `<td>${escapeHtml(formatUtcTimestamp(item.timestamp))}</td>` +
        `<td>${escapeHtml(modeDetail)}${legTag}</td>` +
        `<td class="num">${score}</td>` +
        `<td class="num">${accuracy}</td>` +
        `<td>${grade}</td>` +
        `<td><span class="outcome-pill ${item.won ? "won" : ""}">${outcomeLabel}</span></td>`;
      hbody.append(tr);
    });
  }
}

function renderHelpView(state) {
  showView("help");
  const midShift = state === "gamehelp";
  byId("help-tutorial-btn").hidden = midShift;
  const opsBtn = byId("help-ops-practice-btn");
  if (opsBtn) opsBtn.hidden = midShift;
  byId("help-training-btn").hidden = midShift;
  byId("help-practice-note").hidden = !midShift;
  byId("help-return-btn").innerHTML = midShift
    ? "Return to shift <kbd>ENTER</kbd>"
    : "Return to menu <kbd>ENTER</kbd>";
}

/* ================= Smooth 60 FPS Visual Interpolation ================= */

function animateVisuals(now) {
  if (!latestFrame || asciiMode) return;
  const isLiveGame = latestFrame.state === "game";
  const isDemoQueue = latestFrame.state === "demo" && latestFrame.demo
    && (latestFrame.demo.panel === "queue" || latestFrame.demo.panel === "details");
  if (!isLiveGame && !isDemoQueue) return;
  const v = latestFrame.view;
  if (!v) return;

  const isRunning = active && !document.hidden && !v.paused;
  const reduced = reducedMotionQuery.matches;
  const interpTicks = (!reduced && isRunning)
    ? Math.max(0, Math.min(0.95, (now - lastSyncAt) / 100))
    : 0;
  const smoothTick = v.tick + (v.remainder || 0) + interpTicks;

  // CSS hides the packet layer immediately when the motion preference changes.
  for (const f of reduced ? [] : v.flights) {
    const dot = flightDotMap.get(f.payment_id);
    if (!dot) continue;
    const pathEl = f.via_backup ? SVG_PATHS["backup:" + f.lane] : SVG_PATHS["lane:" + f.lane];
    if (!pathEl || typeof pathEl.getTotalLength !== "function") continue;
    const len = pathEl.getTotalLength();
    const span = Math.max(1, f.due_tick - f.start_tick);
    const progress = Math.max(0, Math.min(1, (smoothTick - f.start_tick) / span));
    const pt = pathEl.getPointAtLength(progress * len);
    dot.setAttribute("cx", pt.x.toFixed(1));
    dot.setAttribute("cy", pt.y.toFixed(1));
  }

  // 2. Inbound arrival packets (disabled under reduced motion)
  for (let i = inboundPackets.length - 1; i >= 0; i--) {
    const p = inboundPackets[i];
    const progress = (now - p.start) / p.duration;
    if (progress >= 1 || !isRunning || reduced) {
      p.el.remove();
      inboundPackets.splice(i, 1);
      continue;
    }
    const len = p.path.getTotalLength();
    const pt = p.path.getPointAtLength(progress * len);
    p.el.setAttribute("cx", pt.x.toFixed(1));
    p.el.setAttribute("cy", pt.y.toFixed(1));
  }

  // 3. Deadline progress bars: freeze when held or paused; never simulate expiry between frames
  for (const entry of queueRowMap.values()) {
    const rem = (entry.deadlineHeld || !isRunning || reduced)
      ? entry.remainingTicks
      : entry.remainingTicks > 0
        ? Math.max(0.05, entry.remainingTicks - interpTicks)
        : 0;
    const ratio = Math.max(0, Math.min(1, rem / Math.max(1, entry.totalSla)));
    entry.slaFill.style.transform = `scaleX(${ratio.toFixed(4)})`;
  }
}

function trackGameStarted(frame) {
  if (!frame || frame.state !== "game" || !frame.view) return;
  const runId = Number(frame.run_id || 0);
  if (!runId || runId === lastTrackedRunId) return;
  lastTrackedRunId = runId;
  if (typeof window.gtag !== "function") return;
  try {
    window.gtag("event", "game_started", {
      game_mode: frame.view.mode,
      difficulty: frame.view.difficulty,
      ruleset: frame.view.ruleset || "standard",
    });
  } catch {
    // Ignore blocked or unavailable analytics runtime.
  }
}

/* ================= Main Sync & Single Authoritative Loop ================= */

function canFocus(el) {
  return el && !el.disabled && el.getClientRects().length > 0;
}

function focusCurrentView() {
  const view = Object.values(VIEWS).find(el => !el.hidden);
  if (latestFrame?.state === "demo" && !byId("demo-controls-playing").hidden) {
    byId("demo-btn-pause").focus();
    return;
  }
  const target = view === VIEWS.game ? byId("hud-mode") : view?.querySelector("h1, h2") || loadingTextEl;
  target.tabIndex = -1;
  target.focus();
}

function restoreViewFocus(previous, frame, focused) {
  if (previous?.state !== frame.state) {
    if (previous?.state === "debrief" && frame.state === "results") {
      byId("res-debrief-btn").focus();
      return;
    }
    if (previous?.state === "game" || previous?.state === "menu") {
      overlayOpener = focused;
      if (moreDrawerOpen) {
        if (byId("ops-more-drawer").contains(focused)) overlayOpener = byId("btn-more");
        closeMoreDrawer(false);
      }
    }
    if (frame.state === "game" || frame.state === "menu") {
      const target = previous?.state === "demo" && frame.state === "menu"
        ? byId("mode-card-demo") : overlayOpener;
      overlayOpener = null;
      if (canFocus(target) && target !== consoleEl) {
        target.focus();
        return;
      }
    }
    focusCurrentView();
    return;
  }

  if (frame.state === "game" && !previous.view.detail && frame.view.detail) {
    byId("detail-back-btn").focus({preventScroll: true});
    return;
  }
  if (frame.state === "audit" && !previous.view.audit_detail && frame.view.audit_detail) {
    byId("audit-detail-back").focus();
    return;
  }
  if (frame.state === "training" && previous.view.title !== frame.view.title) {
    focusCurrentView();
    return;
  }
  if (document.activeElement !== document.body && canFocus(document.activeElement)) return;

  let target;
  if (frame.state === "game") {
    // Closing details restores the queue position and focus together.
    if (previous.view.detail && !frame.view.detail) return;
    target = queueRowMap.get(frame.view.selected_id)?.el || byId("queue-heading");
  } else if (frame.state === "audit") {
    const list = byId("audit-payments-list");
    const openedId = previous.view.audit_detail?.id;
    target = list.querySelector(`[data-payment-id="${openedId}"]`);
    if (!canFocus(target)) target = list.querySelector('[aria-selected="true"]');
    if (!canFocus(target)) target = byId(`audit-tab-${frame.view.audit_tab}`);
  } else if (frame.state === "shop" && focused.dataset.upgradeKey) {
    target = byId("shop-grid").querySelector(`[data-upgrade-key="${focused.dataset.upgradeKey}"]:not(:disabled)`)
      || VIEWS.shop.querySelector(".overlay-footer button");
  } else if (frame.state === "tutorial" || frame.state === "ops_practice") {
    const prefix = frame.state === "tutorial" ? "tut" : "opsp";
    target = frame.view.finished ? byId(prefix === "tut" ? "tut-start-arcade-btn" : "opsp-start-btn")
      : frame.view.step_complete ? byId(`${prefix}-next-btn`) : null;
  }
  if (canFocus(target)) target.focus();
  else focusCurrentView();
}

function renderSnapshot() {
  if (!session) return;
  const focused = document.activeElement;
  const focusWasInConsole = consoleEl.contains(focused);
  const previous = latestFrame;
  const now = performance.now();
  syncBrowserPersistence(now);
  updateSaveUi();
  const prevState = previous?.state;
  const frame = JSON.parse(session.frame());
  latestFrame = frame;
  lastSyncAt = now;

  if (frame.run_id !== currentRunId) {
    currentRunId = frame.run_id;
    clearGameDomCaches();
  }
  trackGameStarted(frame);

  const inActiveSessionStates = s => s === "game" || s === "shop" || s === "audit" || s === "gamehelp" || s === "demo";
  if (prevState && inActiveSessionStates(prevState) && !inActiveSessionStates(frame.state)) {
    clearGameDomCaches();
  }

  if (frame.state !== "demo") {
    consoleEl.classList.remove("demo-watching");
    const demoChrome = byId("demo-chrome");
    if (demoChrome) demoChrome.hidden = true;
    clearDemoHighlight();
  }

  if (frame.paused) {
    clearTransientFx();
  }

  applyTheme(frame.theme);
  handleEngineEvents(frame.run_id, frame.events, frame.view, frame.state === "demo");

  const announcement = byId("training-announcement");
  let trainingMessage = "";
  if (frame.state === "training") {
    const { feedback, prompt } = frame.view;
    trainingMessage = feedback.includes(prompt) ? feedback : [feedback, prompt].filter(Boolean).join(" ");
  }
  if (announcement.textContent !== trainingMessage) announcement.textContent = trainingMessage;

  if (asciiMode) {
    renderAscii(frame, previous);
  } else {
    switch (frame.state) {
      case "menu": renderMenuView(frame.view); break;
      case "demo": renderDemoView(frame); break;
      case "tutorial": renderTutorialView(frame.view); break;
      case "ops_practice": renderOpsPracticeView(frame.view); break;
      case "training": renderTrainingView(frame.view); break;
      case "game": renderGameView(frame.view, false); break;
      case "shop": renderShopView(frame.view); break;
      case "audit": renderAuditView(frame.view); break;
      case "results": renderResultsView(frame.view); break;
      case "debrief": renderDebriefView(frame.view); break;
      case "achievements": renderAchievementsView(frame.view); break;
      case "records": renderRecordsView(frame.view); break;
      case "help":
      case "gamehelp": renderHelpView(frame.state); break;
    }
    if (focusWasInConsole && !onlinePanel.hidden) restoreViewFocus(previous, frame, focused);
    animateVisuals(lastSyncAt);
  }
}

function stop() {
  active = false;
  loopToken += 1;
  if (rafId !== null) {
    cancelAnimationFrame(rafId);
    rafId = null;
  }
  if (asciiMeasureRaf !== null) {
    cancelAnimationFrame(asciiMeasureRaf);
    asciiMeasureRaf = null;
  }
  clearTransientFx();
  audio.stopPulse();
}

function setLoadingPhase(phase, detail = "") {
  loadingSpinner.hidden = false;
  loadingErrorActions.hidden = true;
  retryBtn.hidden = true;
  loadingTextEl.textContent = phase;
  loadingDetailEl.textContent = detail;
  statusEl.textContent = phase;
}

function fail(err) {
  const refocus = consoleEl.contains(document.activeElement) || asciiWrapper.contains(document.activeElement);
  stop();
  loadingSpinner.hidden = true;
  loadingTextEl.textContent = "Could not load Payment Rush";
  loadingDetailEl.textContent = "The Python runtime or game package could not be loaded. Check your connection and retry, or play offline in your terminal.";
  loadingErrorActions.hidden = false;
  statusEl.textContent = "Load failed — retry or play in terminal";
  outputEl.textContent = "Game unavailable. Retry loading or play in your terminal.";
  showView("loading");
  retryBtn.hidden = false;
  if (refocus) (asciiMode ? retryBtn : loadingRetryBtn).focus();
  console.error(err);
  if (session) {
    try { session.destroy(); } catch {}
    session = null;
  }
  latestFrame = null;
  lastTrackedRunId = 0;
  asciiColsSent = 78;
  asciiRowsSent = 25;
  previousAsciiActions = "";
  actionsEl.replaceChildren();
  clearGameDomCaches();
}

function tickLoop(token, now) {
  if (!active || token !== loopToken) return;
  if (document.hidden) {
    lastEngineAt = now;
    lastSyncAt = now;
  } else {
    if (now - lastEngineAt >= 100) {
      const dt = Math.min((now - lastEngineAt) / 1000, 0.25);
      lastEngineAt = now;
      try {
        session.tick(dt);
        renderSnapshot();
      } catch (err) {
        fail(err);
        return;
      }
    } else {
      animateVisuals(now);
    }
  }
  if (active && token === loopToken) {
    rafId = requestAnimationFrame(ts => tickLoop(token, ts));
  }
}

function resume() {
  if (!session) return;
  if (rafId !== null) {
    cancelAnimationFrame(rafId);
    rafId = null;
  }
  active = true;
  loopToken += 1;
  const myToken = loopToken;
  lastEngineAt = performance.now();
  lastSyncAt = lastEngineAt;
  applyNetworkCollapseState();
  if (asciiMode) syncAsciiViewportNow(false);
  renderSnapshot();
  if (audio.musicEnabled) audio.startPulse();
  rafId = requestAnimationFrame(ts => tickLoop(myToken, ts));
}

function sendKey(key) {
  if (!active || !session) return;
  try {
    audio.ensureContext();
    session.key(key);
    lastEngineAt = performance.now();
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function startDemoNow() {
  if (!active || !session) return;
  try {
    audio.ensureContext();
    if (typeof session.start_demo === "function") {
      session.start_demo();
    } else {
      session.key("4");
      session.key("enter");
    }
    lastEngineAt = performance.now();
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function selectCareerMission(delta) {
  if (!active || !session) return;
  try {
    audio.ensureContext();
    if (typeof session.select_career_mission === "function") {
      session.select_career_mission(delta);
    } else {
      session.key("2");
      session.key(delta > 0 ? "j" : "k");
    }
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function sendPaymentAction(key, expectedId, expectedShift = null, expectedRevision = null) {
  if (!active || !session || (latestFrame && latestFrame.state === "demo")) return;
  try {
    audio.ensureContext();
    if (typeof session.act_on_payment === "function") {
      const idArg = expectedId !== null && expectedId !== undefined && expectedId !== "" ? Number(expectedId) : null;
      const revArg = expectedRevision !== null && expectedRevision !== undefined && expectedRevision !== "" ? Number(expectedRevision) : null;
      const shiftArg = expectedShift !== null && expectedShift !== undefined && expectedShift !== "" ? String(expectedShift) : null;
      session.act_on_payment(key, idArg, shiftArg, revArg);
    } else {
      session.key(key);
    }
    lastEngineAt = performance.now();
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function selectPaymentById(id) {
  if (!active || !session || (latestFrame && latestFrame.state === "demo")) return;
  try {
    audio.ensureContext();
    session.select_payment(id);
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function openPaymentById(id) {
  if (!active || !session || (latestFrame && latestFrame.state === "demo")) return;
  try {
    audio.ensureContext();
    if (typeof session.open_payment === "function") {
      session.open_payment(Number(id));
    } else {
      session.select_payment(Number(id));
    }
    lastAuditPaymentsSig = "";
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function closePaymentDetail() {
  if (!active || !session || (latestFrame && latestFrame.state === "demo")) return;
  try {
    audio.ensureContext();
    if (typeof session.close_payment === "function") {
      session.close_payment();
    } else {
      session.key("escape");
    }
    lastAuditPaymentsSig = "";
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function setRuleset(ruleset) {
  if (!active || !session) return;
  try {
    audio.ensureContext();
    if (typeof session.set_ruleset === "function") {
      session.set_ruleset(ruleset);
    } else {
      session.key("o");
    }
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

function setAuditTab(tab) {
  if (!active || !session) return;
  try {
    audio.ensureContext();
    if (typeof session.set_audit_tab === "function") {
      session.set_audit_tab(tab);
    }
    lastAuditPaymentsSig = "";
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

/* ================= Pyodide Runtime Loader (Truthful 3-Phase Load & Safe Retry) ================= */

async function loadPyodideRuntime() {
  if (pyodideInstance) return pyodideInstance;
  if (!window.loadPyodide) {
    await new Promise((resolve, reject) => {
      // Remove any previously failed script element before retrying
      document.querySelectorAll('script[data-pr-pyodide="1"]').forEach(el => el.remove());
      const script = document.createElement("script");
      script.dataset.prPyodide = "1";
      script.src = runtime + "pyodide.js";
      script.onload = resolve;
      script.onerror = () => {
        script.remove();
        reject(new Error("Python runtime could not load"));
      };
      document.head.append(script);
    });
  }
  pyodideInstance = await window.loadPyodide({ indexURL: runtime });
  return pyodideInstance;
}

async function openOnline() {
  requestedPanel = "online";
  terminalPanel.hidden = true;
  onlinePanel.hidden = false;
  if (session) {
    resume();
    if (asciiMode) screenEl.focus();
    else focusCurrentView();
    return;
  }
  if (loading) return;
  loading = true;
  showView("loading");
  (asciiMode ? screenEl : loadingTextEl).focus();
  try {
    // Phase 1: Loading Python
    setLoadingPhase("Loading Python", "Downloading and initializing the Pyodide Python runtime.");
    const pyodide = await loadPyodideRuntime();

    // Phase 2: Loading game
    setLoadingPhase("Loading game", "Fetching the Payment Rush portable Python archive.");
    const response = await fetch(gameURL);
    if (!response.ok) throw new Error("Game package unavailable: " + response.status);
    const archive = new Uint8Array(await response.arrayBuffer());
    pyodide.FS.writeFile("/tmp/payment-rush.pyz", archive);

    // Phase 3: Preparing menu
    setLoadingPhase("Preparing menu", "Starting the authoritative 10 Hz simulation session.");
    if (session) {
      try { session.destroy(); } catch {}
      session = null;
    }
    session = pyodide.runPython(
      "import sys\n" +
      "if '/tmp/payment-rush.pyz' not in sys.path: sys.path.insert(0, '/tmp/payment-rush.pyz')\n" +
      "from payment_rush.browser import BrowserSession\n" +
      "BrowserSession()"
    );
    saveEnabled = null;
    pendingSavePreference = false;
    profileLoaded = false;
    lastSavedRevision = null;
    hasSavedProfile = false;
    storageFailure = "";
    storageRetryIndex = 0;
    storageRetryAt = 0;
    clearFailed = false;
    if (requestedPanel === "online") {
      resume();
    }
  } catch (err) {
    fail(err);
  } finally {
    loading = false;
  }
}

function closeOnline() {
  requestedPanel = null;
  stop();
  audio.suspend();
  onlinePanel.hidden = true;
}

function openTerminal() {
  closeOnline();
  requestedPanel = "terminal";
  terminalPanel.hidden = false;
  terminalPanel.querySelector("h2").focus();
}

/* ================= Event Wiring (Registered Once) ================= */

cacheSvgPaths();
applyNetworkCollapseState();

byId("online").addEventListener("click", openOnline);
retryBtn.addEventListener("click", openOnline);
loadingRetryBtn.addEventListener("click", openOnline);
loadingTerminalLink.addEventListener("click", e => {
  e.preventDefault();
  openTerminal();
});
byId("terminal").addEventListener("click", openTerminal);
byId("back-home").addEventListener("click", () => {
  closeOnline();
  byId("online").focus();
});

reducedMotionQuery.addEventListener?.("change", () => {
  if (reducedMotionQuery.matches) clearTransientFx();
  animateVisuals(performance.now());
});

byId("network-toggle-btn").addEventListener("click", () => {
  const currentlyCollapsed = byId("topology-svg-wrap").hidden;
  userNetworkPref = !currentlyCollapsed;
  applyNetworkCollapseState();
});

byId("btn-metrics-toggle").addEventListener("click", () => {
  const box = byId("kpi-collapsible");
  const open = box.classList.toggle("mobile-open");
  byId("btn-metrics-toggle").setAttribute("aria-expanded", String(open));
});

byId("mobile-policy-toggle").addEventListener("click", () => {
  const strip = byId("policy-strip");
  const open = strip.classList.toggle("mobile-open");
  byId("mobile-policy-toggle").setAttribute("aria-expanded", String(open));
});

byId("btn-more").addEventListener("click", () => {
  if (moreDrawerOpen) closeMoreDrawer(true);
  else openMoreDrawer();
});

byId("btn-more-close").addEventListener("click", () => closeMoreDrawer(true));

window.addEventListener("resize", () => {
  applyNetworkCollapseState();
  if (lastDetailOpenedId !== null) requestAnimationFrame(() => requestAnimationFrame(alignTouchDetails));
  if (window.innerWidth >= 768 && moreDrawerOpen) {
    closeMoreDrawer(false);
  }
  scheduleAsciiViewportSync();
});

if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", () => {
    scheduleAsciiViewportSync();
  });
}

if (typeof ResizeObserver === "function" && asciiWrapper) {
  asciiResizeObserver = new ResizeObserver(() => {
    scheduleAsciiViewportSync();
  });
  asciiResizeObserver.observe(asciiWrapper);
}

if (document.fonts && document.fonts.ready) {
  document.fonts.ready.then(() => {
    scheduleAsciiViewportSync();
  });
}

saveToggleBtn.addEventListener("click", () => {
  if (!session || saveEnabled === null || session.state === "demo") return;
  saveEnabled = !saveEnabled;
  pendingSavePreference = true;
  session.set_persistence(saveEnabled);
  if (saveEnabled) lastSavedRevision = -1;
  retryBrowserPersistence();
});

saveRetryBtn.addEventListener("click", retryBrowserPersistence);

clearHistoryBtn.addEventListener("click", () => {
  if (!session) return;
  if (clearHistoryBtn.dataset.confirm !== "1") {
    clearHistoryBtn.dataset.confirm = "1";
    clearHistoryBtn.textContent = "Confirm clear?";
    clearConfirmTimer = window.setTimeout(() => {
      clearHistoryBtn.dataset.confirm = "0";
      clearHistoryBtn.textContent = "Clear saved data";
    }, 4000);
    return;
  }
  if (clearConfirmTimer !== null) {
    clearTimeout(clearConfirmTimer);
    clearConfirmTimer = null;
  }
  clearHistoryBtn.dataset.confirm = "0";
  clearHistoryBtn.textContent = "Clear saved data";
  if (!browserStorage.clearProfile()) {
    clearFailed = true;
    renderSnapshot();
    showToast("Could Not Clear Saved Data", "Try clearing again when browser storage is available.", "warn");
    return;
  }
  session.clear_profile();
  clearFailed = false;
  profileLoaded = true;
  hasSavedProfile = false;
  lastSavedRevision = session.profile_revision;
  retryBrowserPersistence();
  showToast("Saved Data Cleared", "Local browser records, career progress and run history were reset.", "warn");
});

soundToggleBtn.addEventListener("click", () => {
  audio.sfxEnabled = !audio.sfxEnabled;
  soundToggleBtn.setAttribute("aria-pressed", String(audio.sfxEnabled));
  soundToggleBtn.textContent = audio.sfxEnabled ? "SFX On" : "SFX Muted";
  if (audio.sfxEnabled) audio.play("dispatched");
});

musicToggleBtn.addEventListener("click", () => {
  audio.musicEnabled = !audio.musicEnabled;
  musicToggleBtn.setAttribute("aria-pressed", String(audio.musicEnabled));
  musicToggleBtn.textContent = audio.musicEnabled ? "Pulse On" : "Pulse Off";
  if (audio.musicEnabled) {
    audio.ensureContext();
    audio.startPulse();
  } else {
    audio.stopPulse();
  }
});

viewToggleBtn.addEventListener("click", () => {
  asciiMode = !asciiMode;
  viewToggleBtn.setAttribute("aria-pressed", String(asciiMode));
  viewToggleBtn.textContent = asciiMode ? "Command Center" : "ASCII View";
  consoleEl.hidden = asciiMode;
  asciiWrapper.hidden = !asciiMode;
  if (session) {
    if (asciiMode) {
      syncAsciiViewportNow(true);
      scheduleAsciiViewportSync();
    } else {
      renderSnapshot();
    }
  }
  if (asciiMode) screenEl.focus();
  else focusCurrentView();
});

// Wire Menu buttons
byId("menu-diff-btn").addEventListener("click", () => sendKey("d"));
byId("btn-ruleset-standard").addEventListener("click", () => setRuleset("standard"));
byId("btn-ruleset-operations").addEventListener("click", () => setRuleset("operations"));
byId("menu-theme-btn").addEventListener("click", () => sendKey("t"));
byId("menu-start-btn").addEventListener("click", () => sendKey("enter"));
byId("menu-tutorial-btn").addEventListener("click", () => sendKey("g"));
byId("menu-ops-practice-btn").addEventListener("click", () => sendKey("i"));
byId("menu-ops-offer-btn").addEventListener("click", () => sendKey("i"));
byId("menu-help-btn").addEventListener("click", () => sendKey("h"));
byId("menu-ach-btn").addEventListener("click", () => sendKey("a"));
byId("menu-rec-btn").addEventListener("click", () => sendKey("l"));

// Payment detail & Audit tabs controls
byId("detail-back-btn").addEventListener("click", () => closePaymentDetail());
byId("detail-evidence-nav").addEventListener("click", event => {
  const button = event.target.closest("button[data-detail-section]");
  if (!button) return;
  const heading = byId(button.dataset.detailSection);
  const body = byId("detail-scroll-body");
  body.scrollTop += heading.getBoundingClientRect().top - body.getBoundingClientRect().top;
  heading.scrollIntoView({block: "nearest", behavior: "instant"});
  heading.focus({preventScroll: true});
});
byId("audit-tab-log").addEventListener("click", () => setAuditTab("log"));
byId("audit-tab-payments").addEventListener("click", () => setAuditTab("payments"));
byId("audit-detail-back").addEventListener("click", () => closePaymentDetail());
byId("audit-return-btn").addEventListener("click", e => {
  e.stopPropagation();
  sendKey("a");
});

// Selection & revision-guarded payment action buttons (capture shift, payment ID & revision at press time!)
function captureCurrentTarget() {
  if (!latestFrame || latestFrame.state !== "game" || !latestFrame.view) {
    return { id: null, shift: null, revision: null, detailed: false };
  }
  const v = latestFrame.view;
  if (v.detail) {
    return { id: v.detail.id, shift: v.detail.shift, revision: v.detail.revision, detailed: true };
  }
  const sel = Array.isArray(v.queue) ? v.queue.find(q => q.selected) : null;
  return {
    id: sel ? sel.id : v.selected_id,
    shift: v.shift || null,
    revision: sel ? sel.revision : null,
    detailed: false,
  };
}

function bindPaymentActionButton(btn, key) {
  btn.addEventListener("pointerdown", () => {
    const cap = captureCurrentTarget();
    btn.dataset.pressedPaymentId = cap.id !== null && cap.id !== undefined ? String(cap.id) : "";
    btn.dataset.pressedShift = cap.shift || "";
    btn.dataset.pressedRevision = cap.revision !== null && cap.revision !== undefined ? String(cap.revision) : "";
  });
  btn.addEventListener("click", () => {
    const hasCaptured = "pressedPaymentId" in btn.dataset;
    const capId = btn.dataset.pressedPaymentId;
    const capShift = btn.dataset.pressedShift;
    const capRev = btn.dataset.pressedRevision;
    delete btn.dataset.pressedPaymentId;
    delete btn.dataset.pressedShift;
    delete btn.dataset.pressedRevision;

    if (hasCaptured) {
      sendPaymentAction(key, capId !== "" ? Number(capId) : null, capShift || null, capRev !== "" ? Number(capRev) : null);
    } else {
      const cap = captureCurrentTarget();
      sendPaymentAction(key, cap.id, cap.shift, cap.revision);
    }
  });
  btn.addEventListener("focus", () => {
    const reasonEl = byId("control-reason");
    if (reasonEl && btn.title) reasonEl.textContent = btn.title;
  });
}

[1, 2, 3, 4].forEach(num => bindPaymentActionButton(byId(`btn-route-${num}`), String(num)));
bindPaymentActionButton(byId("btn-check"), "c");
bindPaymentActionButton(byId("btn-retry"), "r");

// Show unavailable reason beside ops controls on focus
["btn-failover", "btn-breaker", "btn-dlq", "btn-liquidity"].forEach(id => {
  const el = byId(id);
  if (!el) return;
  el.addEventListener("focus", () => {
    const reasonEl = byId("control-reason");
    if (reasonEl && el.title) reasonEl.textContent = el.title;
  });
});

// Delegated data-key, demo, tutorial & operations practice button handler across Console views
consoleEl.addEventListener("click", event => {
  const demoBtn = event.target.closest("button[data-demo-key]");
  if (demoBtn && !demoBtn.disabled) {
    sendKey(demoBtn.dataset.demoKey);
    return;
  }
  if (latestFrame && latestFrame.state === "demo") {
    return;
  }
  const tutBtn = event.target.closest("button[data-tut-key]");
  if (tutBtn && !tutBtn.disabled) {
    sendKey(tutBtn.dataset.tutKey);
    return;
  }
  const opspBtn = event.target.closest("button[data-opsp-key]");
  if (opspBtn && !opspBtn.disabled) {
    sendKey(opspBtn.dataset.opspKey);
    return;
  }
  const btn = event.target.closest("button[data-key]");
  if (!btn || btn.disabled || btn.getAttribute("aria-disabled") === "true") return;
  if (moreDrawerOpen && btn.closest("#ops-more-drawer")) {
    closeMoreDrawer(btn === document.activeElement);
  }
  sendKey(btn.dataset.key);
});

document.addEventListener("visibilitychange", () => {
  enterHeld = false;
  const now = performance.now();
  lastEngineAt = now;
  lastSyncAt = now;
  if (document.hidden) {
    clearTransientFx();
    audio.stopPulse();
    if (active && session && latestFrame && latestFrame.state === "demo" &&
        latestFrame.demo && latestFrame.demo.state === "playing" &&
        typeof session.pause_demo === "function") {
      try {
        session.pause_demo("hidden");
        renderSnapshot();
      } catch {}
    }
  } else if (active && audio.musicEnabled) {
    audio.startPulse();
  }
});

window.addEventListener("blur", () => {
  enterHeld = false;
});

document.addEventListener("keyup", event => {
  if (event.key === "Enter") enterHeld = false;
});

document.addEventListener("keydown", event => {
  if (!active || event.key === "Tab" || event.ctrlKey || event.altKey || event.metaKey ||
      event.target.closest("input,textarea,select,[contenteditable='true']")) return;

  if (event.key === "Escape" && moreDrawerOpen) {
    event.preventDefault();
    closeMoreDrawer(true);
    return;
  }

  // Consume Enter activation once and require key release before handling the next Enter
  if (event.key === "Enter") {
    if (event.repeat || enterHeld) {
      event.preventDefault();
      return;
    }
    enterHeld = true;
  }

  // Respect focused native buttons and links for Enter/Space
  if ((event.target.closest("button,a") || event.target.closest("summary")) &&
      ["Enter", " "].includes(event.key)) return;

  const mapped = {
    ArrowUp: "up",
    ArrowDown: "down",
    ArrowLeft: "left",
    ArrowRight: "right",
    Enter: "enter",
    Escape: "escape",
    Backspace: "backspace",
  };
  const key = mapped[event.key] || event.key.toLowerCase();

  // Graphical Records scrolls natively. Performance paging belongs to ASCII.
  if (!asciiMode && latestFrame?.state === "records" &&
      ["up", "down", "left", "right", " ", "p"].includes(key)) return;

  // Ignore keyboard auto-repeat on actions; keep navigation and ASCII history scroll repeat
  const asciiDetailActive = isAsciiDetailOpen();
  const isNavKey = key === "up" || key === "down" || key === "w" || key === "s"
    || (asciiDetailActive && (key === "left" || key === "right"));
  if (event.repeat && !isNavKey) {
    event.preventDefault();
    return;
  }

  // Strict Watch Demo playback key handling: disable all game/settings/shop actions while watching
  if (latestFrame && latestFrame.state === "demo") {
    const demoState = latestFrame.demo ? latestFrame.demo.state : "playing";
    const allowed = demoState === "complete"
      ? ["enter", "2", "r", "escape", "q"]
      : demoState === "error"
        ? ["r", "escape", "q"]
        : ["p", " ", "r", "enter", "escape", "q"];
    if (allowed.includes(key)) {
      event.preventDefault();
      sendKey(key);
    }
    return;
  }

  // Let evidence headings and focused scroll regions use native scrolling.
  if ((event.target.closest("#detail-scroll-body") || event.target.matches?.('[role="region"][tabindex="0"]')) &&
      ["ArrowUp", "ArrowDown", " "].includes(event.key)) {
    return;
  }

  if (!asciiMode && latestFrame?.state === "audit" && event.target.getAttribute("role") === "tab" &&
      (key === "left" || key === "right")) {
    event.preventDefault();
    const tab = latestFrame.view.audit_tab === "log" ? "payments" : "log";
    setAuditTab(tab);
    byId(`audit-tab-${tab}`).focus();
    return;
  }

  if (key === "m" && latestFrame && latestFrame.state !== "tutorial" && latestFrame.state !== "ops_practice") {
    event.preventDefault();
    soundToggleBtn.click();
    return;
  }

  // Route period (.) overflow toggle strictly to ASCII details
  if (key === ".") {
    if (asciiDetailActive) {
      event.preventDefault();
      sendKey(".");
    }
    return;
  }

  // Route Left/Right history scrolling strictly to ASCII details (preserve Audit tab switching)
  if ((key === "left" || key === "right") && latestFrame) {
    if (latestFrame.state === "game") {
      if (asciiDetailActive) {
        event.preventDefault();
        sendKey(key);
      }
      return;
    }
    if (latestFrame.state === "audit" && latestFrame.view && latestFrame.view.audit_detail) {
      if (asciiMode) {
        event.preventDefault();
        sendKey(key);
      }
      return;
    }
  }

  // Route live game payment commands through shift+ID+revision boundary when details are open
  if (latestFrame && latestFrame.state === "game" && latestFrame.view && latestFrame.view.detail &&
      ["1", "2", "3", "4", "c", "r"].includes(key)) {
    event.preventDefault();
    const d = latestFrame.view.detail;
    sendPaymentAction(key, d.id, d.shift, d.revision);
    return;
  }

  if (/^[1-6dwstjakhlpucfrqxbvegmino? ]$/.test(key) || ["up", "down", "left", "right", "enter", "escape", "backspace"].includes(key)) {
    event.preventDefault();
    const moving = ["up", "down", "w", "s"].includes(key);
    const list = moving && event.target.closest('[role="listbox"]');
    sendKey(key);
    if (list) list.querySelector('[aria-selected="true"]')?.focus();
  }
});

// Portable PowerShell terminal launcher command with SHA-256 verification
const quotedURL = "'" + gameURL.replace(/'/g, "''") + "'";
const command = [
  '$dir = Join-Path ([System.IO.Path]::GetTempPath()) ("payment-rush-" + [guid]::NewGuid())',
  'New-Item -ItemType Directory -Path $dir -ErrorAction Stop | Out-Null',
  'try {',
  '  $game = Join-Path $dir "payment-rush.pyz"',
  '  Invoke-WebRequest -Uri ' + quotedURL + ' -OutFile $game -ErrorAction Stop',
  '  $checksum = Join-Path $dir "payment-rush.pyz.sha256"',
  '  Invoke-WebRequest -Uri ' + "'" + (gameURL + ".sha256").replace(/'/g, "''") + "'" + ' -OutFile $checksum -ErrorAction Stop',
  '  $expected = ((Get-Content -LiteralPath $checksum -Raw).Trim() -split "\\s+")[0]',
  '  if ($expected -notmatch "^[A-Fa-f0-9]{64}$" -or (Get-FileHash -LiteralPath $game -Algorithm SHA256).Hash -ne $expected) { throw "Game checksum mismatch" }',
  '  if (Get-Command py -ErrorAction SilentlyContinue) { py -3 $game }',
  '  elseif (Get-Command python -ErrorAction SilentlyContinue) { python $game }',
  '  else { Write-Error "Python 3.10+ is required. See GitHub Releases for native builds." }',
  '} finally { Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue }'
].join("\n");

const powershellEl = byId("powershell");
powershellEl.textContent = command;

function selectPowerShellCommand() {
  try {
    const range = document.createRange();
    range.selectNodeContents(powershellEl);
    const sel = window.getSelection();
    if (sel) {
      sel.removeAllRanges();
      sel.addRange(range);
    }
    powershellEl.focus();
  } catch {}
}

byId("copy-command").addEventListener("click", async () => {
  try {
    if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
      throw new Error("Clipboard API unavailable");
    }
    await navigator.clipboard.writeText(command);
    byId("copy-status").textContent = "Copied to clipboard.";
  } catch {
    selectPowerShellCommand();
    byId("copy-status").textContent = "Clipboard blocked. Command selected above — press Ctrl+C (or Cmd+C) to copy.";
  }
});

// Deep links for the two play options. No automatic download occurs for terminal.
if (window.location.hash === "#online") openOnline();
else if (window.location.hash === "#terminal") openTerminal();
