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
const saveToggleBtn = byId("save-toggle");
const clearHistoryBtn = byId("clear-history-btn");
const soundToggleBtn = byId("sound-toggle");
const musicToggleBtn = byId("music-toggle");
const viewToggleBtn = byId("view-toggle");
const toastsEl = byId("toasts");
const fxLayerEl = byId("fx-layer");

const STORAGE_PROFILE_KEY = "payment_rush.profile.v1";
const STORAGE_PREF_KEY = "payment_rush.save_enabled.v1";

const browserStorage = {
  available() {
    try {
      const k = "__pr_test__";
      window.localStorage.setItem(k, "1");
      window.localStorage.removeItem(k);
      return true;
    } catch {
      return false;
    }
  },
  isSaveEnabled() {
    try {
      const val = window.localStorage.getItem(STORAGE_PREF_KEY);
      return val === null ? true : val === "1";
    } catch {
      return false;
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
      return null;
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
const reducedMotionQuery = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };

const VIEWS = {
  loading: byId("view-loading"),
  menu: byId("view-menu"),
  game: byId("view-game"),
  shop: byId("view-shop"),
  audit: byId("view-audit"),
  results: byId("view-results"),
  help: byId("view-help"),
  achievements: byId("view-achievements"),
  records: byId("view-records"),
};

const ANSI_COLORS = {
  32: "#339b60", 33: "#d2a645", 90: "#879b9d", 91: "#ff7772",
  92: "#66f1ac", 93: "#ffcc66", 94: "#8dafff", 96: "#75e1e9", 97: "#e5efee"
};

let session = null;
let loading = false;
let active = false;
let rafId = null;
let lastEngineAt = 0;
let lastSyncAt = 0;
let requestedPanel = null;
let asciiMode = false;
let latestFrame = null;
let previousAsciiActions = "";
let lastScoreShown = null;
let lastComboShown = null;
let lastIntegrityKey = "";
let lastIncidentSig = "";
let lastObjectivesSig = "";
let lastLifecycle = null;
let storageReady = false;
let saveEnabled = false;
let lastSavedRevision = -1;
let clearConfirmTimer = null;

// Stable DOM maps to prevent full-DOM rebuilds every frame
const queueRowMap = new Map();
const flightDotMap = new Map();
const inboundPackets = [];
const activeBursts = [];

const SVG_PATHS = {};
const LANE_CENTERS = {
  INSTANT: { x: 730, y: 52 },
  STANDARD: { x: 730, y: 138 },
  REVIEW: { x: 730, y: 224 },
  REJECT: { x: 386, y: 138 },
};

/* ================= Synthesized Web Audio (Zero External Assets) ================= */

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

  tone(freq, duration, type = "triangle", gainPeak = 0.06, delay = 0) {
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
      this.tone(420, 0.05, "sine", 0.025);
    } else if (kind === "dispatched") {
      this.tone(520, 0.06, "triangle", 0.035);
    } else if (kind === "settled") {
      const lift = Math.min(180, combo * 10);
      this.tone(540 + lift, 0.09, "triangle", 0.055, 0);
      this.tone(720 + lift, 0.13, "triangle", 0.055, 0.065);
    } else if (kind === "reviewed" || kind === "rejected") {
      this.tone(600, 0.08, "sine", 0.045, 0);
      this.tone(680, 0.1, "sine", 0.04, 0.055);
    } else if (kind === "penalty") {
      this.tone(170, 0.18, "sawtooth", 0.05, 0);
      this.tone(130, 0.2, "sawtooth", 0.045, 0.1);
    } else if (kind === "incident") {
      this.tone(780, 0.1, "square", 0.035, 0);
      this.tone(580, 0.12, "square", 0.035, 0.11);
    } else if (kind === "powerup") {
      this.tone(400, 0.08, "triangle", 0.05, 0);
      this.tone(560, 0.08, "triangle", 0.05, 0.06);
      this.tone(760, 0.14, "triangle", 0.055, 0.12);
    } else if (kind === "achievement") {
      [523, 659, 784, 1046].forEach((f, i) => this.tone(f, 0.14, "triangle", 0.06, i * 0.08));
    } else if (kind === "warn") {
      this.tone(460, 0.09, "square", 0.03, 0);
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
      gain.gain.exponentialRampToValueAtTime(0.018, now + 0.03);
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

/* ================= Helpers & FX ================= */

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

function showToast(title, body, kind = "good") {
  const el = document.createElement("div");
  el.className = "toast" + (kind === "warn" ? " warn" : "");
  const h = document.createElement("div");
  h.className = "toast-title";
  h.textContent = title;
  const p = document.createElement("div");
  p.className = "toast-body";
  p.textContent = body;
  el.append(h, p);
  toastsEl.append(el);
  while (toastsEl.children.length > 3) {
    toastsEl.firstElementChild.remove();
  }
  window.setTimeout(() => { el.remove(); }, 4200);
}

function spawnFloatScore(text, kind = "good", anchorEl = null) {
  if (reducedMotionQuery.matches || asciiMode) return;
  const el = document.createElement("div");
  el.className = "float-score" + (kind === "bad" ? " bad" : kind === "bonus" ? " bonus" : "");
  el.textContent = text;
  const consoleRect = consoleEl.getBoundingClientRect();
  let x = consoleRect.width * 0.5;
  let y = 96;
  if (anchorEl) {
    const r = anchorEl.getBoundingClientRect();
    if (r.width > 0 && consoleRect.width > 0) {
      x = r.left - consoleRect.left + r.width * 0.5;
      y = r.top - consoleRect.top + 8;
    }
  }
  el.style.left = Math.round(x) + "px";
  el.style.top = Math.round(y) + "px";
  fxLayerEl.append(el);
  while (fxLayerEl.children.length > 10) {
    fxLayerEl.firstElementChild.remove();
  }
  window.setTimeout(() => { el.remove(); }, 980);
}

function spawnSvgBurst(lane, isBad = false) {
  if (reducedMotionQuery.matches || asciiMode) return;
  const pos = LANE_CENTERS[lane] || LANE_CENTERS.STANDARD;
  const layer = byId("packet-layer");
  const ring = document.createElementNS(SVG_NS, "circle");
  ring.setAttribute("cx", String(pos.x));
  ring.setAttribute("cy", String(pos.y));
  ring.setAttribute("r", "6");
  ring.setAttribute("class", "packet-ring" + (isBad ? " bad" : ""));
  layer.appendChild(ring);
  activeBursts.push({ el: ring, born: performance.now() });
}

function pulseSourceNode(source) {
  const node = byId("node-src-" + source);
  if (!node) return;
  node.classList.add("pulse");
  window.setTimeout(() => node.classList.remove("pulse"), 320);
}

function clearTransientFx() {
  fxLayerEl.replaceChildren();
  inboundPackets.forEach(item => item.el.remove());
  inboundPackets.length = 0;
  activeBursts.forEach(item => item.el.remove());
  activeBursts.length = 0;
}

function clearGameDomCaches() {
  queueRowMap.forEach(entry => entry.tr.remove());
  queueRowMap.clear();
  flightDotMap.forEach(dot => dot.remove());
  flightDotMap.clear();
  clearTransientFx();
  lastScoreShown = null;
  lastComboShown = null;
  lastIntegrityKey = "";
  lastIncidentSig = "";
  lastObjectivesSig = "";
  lastLifecycle = null;
}

/* ================= Confirmed Engine Event Processor ================= */

function handleEngineEvents(events) {
  if (!Array.isArray(events) || !events.length) return;
  const packetLayer = byId("packet-layer");
  const scoreCard = byId("kpi-score-card");
  const now = performance.now();

  for (const ev of events) {
    switch (ev.kind) {
      case "arrival":
        pulseSourceNode(ev.source);
        audio.play("arrival");
        if (!reducedMotionQuery.matches && !asciiMode && SVG_PATHS["src:" + ev.source]) {
          const dot = document.createElementNS(SVG_NS, "circle");
          dot.setAttribute("r", "5.5");
          dot.setAttribute("class", "packet-dot inbound");
          packetLayer.appendChild(dot);
          inboundPackets.push({ el: dot, path: SVG_PATHS["src:" + ev.source], start: now, duration: 420 });
          if (inboundPackets.length > 12) {
            const old = inboundPackets.shift();
            old.el.remove();
          }
        }
        break;

      case "dispatched":
        audio.play("dispatched");
        lastLifecycle = {
          ref: ev.reference,
          src: ev.source || "HUB",
          dest: ev.lane,
          state: ev.via_backup ? "BACKUP ROUTE" : "PROCESSING",
          stateKind: "info",
          caption: ev.via_backup
            ? `Rerouting #${ev.reference} through backup to ${ev.lane}…`
            : `Routing #${ev.reference} from Hub to ${ev.lane}…`,
          paymentId: ev.payment_id,
          startTick: ev.start_tick,
          dueTick: ev.due_tick,
        };
        break;

      case "settled":
      case "reviewed":
      case "rejected": {
        audio.play(ev.kind, ev.combo || 1);
        spawnSvgBurst(ev.lane, false);
        const label = `+${ev.points}` + (ev.combo >= 5 ? ` ×${ev.combo}` : "");
        spawnFloatScore(label, ev.combo >= 10 ? "bonus" : "good", scoreCard);
        lastLifecycle = {
          ref: ev.reference,
          src: ev.source || "HUB",
          dest: ev.lane,
          state: ev.kind.toUpperCase(),
          stateKind: "good",
          caption: `#${ev.reference} ${ev.kind} cleanly (+${ev.points} pts, +${ev.credits} CR).`,
          paymentId: null,
        };
        break;
      }

      case "unknown":
        audio.play("warn");
        lastLifecycle = {
          ref: ev.reference,
          src: "API",
          dest: ev.lane || "LANE",
          state: "UNKNOWN",
          stateKind: "warn",
          caption: `#${ev.reference} acknowledgement lost — select & press C to check status!`,
          paymentId: null,
        };
        break;

      case "mismatch":
        audio.play("warn");
        lastLifecycle = {
          ref: ev.reference,
          src: "HUB",
          dest: ev.lane || "LEDGER",
          state: "MISMATCH",
          stateKind: "warn",
          caption: `#${ev.reference} ledger mismatch — select & press C to reconcile!`,
          paymentId: null,
        };
        break;

      case "check_started":
        audio.play("dispatched");
        lastLifecycle = {
          ref: ev.reference,
          src: "HUB",
          dest: ev.reconcile ? "LEDGER" : "GATEWAY",
          state: ev.reconcile ? "RECONCILING" : "CHECKING",
          stateKind: "info",
          caption: ev.reconcile ? `Reconciling ledger status for #${ev.reference}…` : `Querying settlement status for #${ev.reference}…`,
          paymentId: null,
        };
        break;

      case "retry_ready":
        audio.play("powerup");
        lastLifecycle = {
          ref: ev.reference,
          src: "HUB",
          dest: ev.lane || "LANE",
          state: "RETRY READY",
          stateKind: "good",
          caption: `#${ev.reference} confirmed NOT SETTLED — press R to safely retry.`,
          paymentId: null,
        };
        break;

      case "penalty":
        audio.play("penalty");
        spawnFloatScore("-35", "bad", scoreCard);
        spawnSvgBurst("REJECT", true);
        break;

      case "incident_started":
        audio.play("incident");
        break;

      case "incident_cascaded":
        audio.play("incident");
        if (ev.cause === "boss_wave") {
          showToast("CTO BOSS WAVE", `Simultaneous ${ev.event.toUpperCase()} active!`, "warn");
        } else {
          showToast("CASCADING INCIDENT", `${String(ev.cause || "").toUpperCase()} triggered ${ev.event.toUpperCase()}!`, "warn");
        }
        break;

      case "failover_activated":
      case "breaker_tripped":
      case "liquidity_rebalanced":
      case "dlq_recovered":
      case "upgrade_purchased":
        audio.play("powerup");
        break;

      case "achievement_unlocked":
        audio.play("achievement");
        showToast("Achievement Unlocked", `${ev.title} — ${ev.desc}`, "good");
        break;

      case "mission_unlocked":
        audio.play("achievement");
        showToast("Career Mission Unlocked", `Stage ${ev.stage}/8: ${ev.title}`, "good");
        break;
    }
  }
}

/* ================= Classic ASCII Renderer (Optional Toggle) ================= */

function renderAnsiLine(line) {
  const frag = document.createDocumentFragment();
  const regex = /\x1b\[([0-9;]*)m/g;
  let color = null, index = 0, match;
  const append = value => {
    if (!value) return;
    if (!color) frag.append(document.createTextNode(value));
    else {
      const span = document.createElement("span");
      span.style.color = color;
      span.textContent = value;
      frag.append(span);
    }
  };
  while ((match = regex.exec(line))) {
    append(line.slice(index, match.index));
    color = ANSI_COLORS[match[1]] || null;
    index = regex.lastIndex;
  }
  append(line.slice(index));
  return frag;
}

function renderAscii(frame) {
  const frag = document.createDocumentFragment();
  frame.lines.forEach((line, i) => {
    if (i) frag.append(document.createTextNode("\n"));
    frag.append(renderAnsiLine(line));
  });
  outputEl.replaceChildren(frag);
  const signature = JSON.stringify(frame.actions);
  if (signature !== previousAsciiActions) {
    previousAsciiActions = signature;
    actionsEl.replaceChildren();
    frame.actions.forEach(([key, label, selected]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = label;
      if (frame.state === "menu" && /^[1-6]$/.test(key)) btn.setAttribute("aria-pressed", String(selected));
      btn.addEventListener("click", () => sendKey(key));
      actionsEl.append(btn);
    });
  }
}

/* ================= Structured 2.0 View Renderers ================= */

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
  byId("menu-daily-badge").textContent = `Daily Best (${view.day}): ${view.daily_best.toLocaleString()}`;
  byId("menu-ach-badge").textContent = `Achievements: ${view.achievements_unlocked}/${view.achievements_total}`;

  const grid = byId("menu-modes");
  if (grid.childElementCount !== view.modes.length) {
    grid.replaceChildren();
    view.modes.forEach(m => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mode-card";
      btn.dataset.modeKey = m.key;
      const head = document.createElement("div");
      head.className = "mode-card-head";
      const title = document.createElement("strong");
      title.textContent = m.name;
      const kbd = document.createElement("kbd");
      kbd.textContent = m.key;
      head.append(title, kbd);
      const desc = document.createElement("small");
      desc.textContent = m.desc;
      btn.append(head, desc);
      btn.addEventListener("click", () => sendKey(m.key));
      grid.append(btn);
    });
  }
  Array.from(grid.children).forEach((btn, i) => {
    const m = view.modes[i];
    btn.setAttribute("aria-pressed", String(m.selected));
  });

  const diffBtn = byId("menu-diff-btn");
  diffBtn.textContent = view.mode === "daily" ? "NORMAL (FIXED)" : view.difficulty.toUpperCase();
  diffBtn.disabled = view.mode === "daily";

  byId("menu-theme-btn").textContent = view.theme.toUpperCase();

  const mission = view.missions[view.stage - 1] || view.missions[0];
  byId("menu-stage-label").textContent = `${mission.stage}/8 ${mission.name}` + (mission.completed ? " ✓" : "");
  byId("menu-stage-desc").textContent = `${mission.desc} · Goal: ${mission.objective}`;
  byId("menu-stage-prev").disabled = view.stage <= 1;
  byId("menu-stage-next").disabled = view.stage >= view.career_unlocked;
}

function renderGameView(v) {
  showView("game");
  const m = v.metrics;

  byId("hud-mode").textContent = v.mode_name.toUpperCase();
  byId("hud-stage").textContent = `Stage ${v.level}/8`;
  byId("hud-boss").hidden = !v.boss_active;
  byId("hud-paused").hidden = !v.paused;

  const clockEl = byId("hud-clock");
  if (v.remaining_seconds === null) {
    clockEl.textContent = formatClock(v.elapsed_seconds);
    clockEl.classList.remove("urgent");
  } else {
    clockEl.textContent = formatClock(v.remaining_seconds);
    clockEl.classList.toggle("urgent", v.remaining_seconds <= 10);
  }

  // Score KPI
  const scoreEl = byId("kpi-score");
  if (lastScoreShown !== m.score) {
    const card = byId("kpi-score-card");
    if (lastScoreShown !== null && m.score > lastScoreShown && !reducedMotionQuery.matches) {
      card.classList.add("bump");
      window.setTimeout(() => card.classList.remove("bump"), 180);
    }
    lastScoreShown = m.score;
    scoreEl.textContent = m.score.toLocaleString();
  }

  // Combo KPI with escalating tiers
  const comboCard = byId("kpi-combo-card");
  if (lastComboShown !== m.combo) {
    lastComboShown = m.combo;
    byId("kpi-combo").textContent = `×${m.combo}`;
    comboCard.classList.toggle("combo-tier-1", m.combo >= 5 && m.combo < 10);
    comboCard.classList.toggle("combo-tier-2", m.combo >= 10 && m.combo < 20);
    comboCard.classList.toggle("combo-tier-3", m.combo >= 20);
  }

  // Integrity KPI
  const intKey = `${v.mode}:${m.health}:${m.max_health}`;
  if (lastIntegrityKey !== intKey) {
    lastIntegrityKey = intKey;
    const intCard = byId("kpi-integrity-card");
    const pipsEl = byId("kpi-integrity-pips");
    if (v.mode === "sandbox") {
      byId("kpi-integrity-text").textContent = "SAFE";
      intCard.classList.remove("danger");
      pipsEl.replaceChildren();
    } else {
      byId("kpi-integrity-text").textContent = `${m.health}/${m.max_health}`;
      const low = m.health <= 2;
      intCard.classList.toggle("danger", low);
      pipsEl.replaceChildren();
      for (let i = 0; i < m.max_health; i++) {
        const pip = document.createElement("span");
        pip.className = "pip" + (i >= m.health ? " empty" : low ? " low" : "");
        pipsEl.append(pip);
      }
    }
  }

  byId("kpi-credits").textContent = m.budget.toLocaleString();

  // Operational telemetry strip
  byId("tele-accuracy").textContent = `${m.accuracy.toFixed(1)}%`;
  byId("tele-availability").textContent = `${m.availability.toFixed(1)}%`;
  byId("tele-latency").textContent = `${m.avg_latency.toFixed(1)}s`;

  const brokerEl = byId("tele-broker");
  brokerEl.textContent = `${v.broker.status} · ${v.broker.utilization}%` + (v.broker.consumer_lag > 0 ? ` (+${v.broker.consumer_lag}s lag)` : "");
  brokerEl.className = "tele-pill " + (v.broker.status === "CONGESTED" ? "bad" : v.broker.status === "BACKLOG" ? "warn" : "ok");

  const liqEl = byId("tele-liquidity");
  liqEl.textContent = `${v.liquidity.value}%` + (v.liquidity.status !== "HEALTHY" ? ` ${v.liquidity.status}` : "");
  liqEl.className = "tele-pill " + (v.liquidity.status === "CRITICAL" ? "bad" : v.liquidity.status === "STRAINED" ? "warn" : "ok");

  const dlqEl = byId("tele-dlq");
  dlqEl.textContent = String(v.broker.dlq_count);
  dlqEl.className = "tele-pill " + (v.broker.dlq_count > 0 ? "warn" : "");

  // Update Hub gauges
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

  // Update Lane Nodes & Paths
  ["INSTANT", "STANDARD", "REVIEW"].forEach(lane => {
    const info = v.lanes[lane];
    const node = byId("node-lane-" + lane);
    const statusText = byId("status-lane-" + lane);
    const pathEl = SVG_PATHS["lane:" + lane];
    const backupEl = SVG_PATHS["backup:" + lane];

    node.setAttribute("class", `net-node lane-node state-${info.state}`);
    const labelMap = {
      OPEN: "ONLINE",
      BUSY: "PROCESSING",
      SLOW: "DEGRADED",
      DOWN: "DOWN",
      BACKUP: "BACKUP ACTIVE",
      ISOLATED: `ISOLATED ${info.breaker_remaining_seconds}s`,
    };
    statusText.textContent = labelMap[info.state] || info.state;

    pathEl.classList.toggle("down", info.state === "DOWN");
    pathEl.classList.toggle("isolated", info.state === "ISOLATED");
    pathEl.classList.toggle("slow", info.state === "SLOW");
    pathEl.classList.toggle("active", info.state === "OPEN" || info.state === "BUSY");
    backupEl.classList.toggle("engaged", info.via_backup);
  });

  // Sync in-flight packet SVG nodes by stable payment_id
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

  // Incident Banner(s)
  const incBanner = byId("incident-banner");
  const incSig = JSON.stringify(v.incidents);
  if (incSig !== lastIncidentSig) {
    lastIncidentSig = incSig;
    if (!v.incidents.length) {
      incBanner.hidden = true;
      incBanner.replaceChildren();
    } else {
      incBanner.hidden = false;
      incBanner.replaceChildren();
      v.incidents.forEach(inc => {
        const card = document.createElement("div");
        const isDown = inc.event === "gateway" || inc.event === "database";
        card.className = "incident-card" + (inc.mitigated ? " mitigated" : !isDown ? " warn-kind" : "");

        const main = document.createElement("div");
        main.className = "incident-main";
        const title = document.createElement("div");
        title.className = "incident-title";
        const prefix = inc.cause === "boss_wave" ? "BOSS WAVE · " : inc.cause ? `CASCADE (${inc.cause.toUpperCase()}) · ` : "⚠ ";
        const laneLabel = inc.down_lane ? `${inc.down_lane} ` : "";
        title.textContent = `${prefix}${laneLabel}${inc.event.toUpperCase()} INCIDENT`;
        const desc = document.createElement("div");
        desc.className = "incident-desc";
        desc.textContent = inc.message;
        main.append(title, desc);

        const right = document.createElement("div");
        right.className = "incident-right";
        const timer = document.createElement("span");
        timer.className = "incident-timer";
        timer.textContent = `${String(inc.remaining_seconds).padStart(2, "0")}s`;
        right.append(timer);

        if (isDown && !inc.mitigated) {
          const ctaF = document.createElement("button");
          ctaF.type = "button";
          ctaF.className = "incident-cta";
          ctaF.textContent = `Backup (${m.failover_cost} CR) [F]`;
          ctaF.addEventListener("click", () => sendKey("f"));
          right.append(ctaF);
        } else if (inc.event === "liquidity" && v.controls.can_rebalance) {
          const ctaV = document.createElement("button");
          ctaV.type = "button";
          ctaV.className = "incident-cta";
          ctaV.textContent = `Rebalance (${v.liquidity.rebalance_cost} CR) [V]`;
          ctaV.addEventListener("click", () => sendKey("v"));
          right.append(ctaV);
        }

        card.append(main, right);
        incBanner.append(card);
      });
    }
  }

  // Reconcile Incoming Payments Queue by stable payment.id (no full-DOM rebuild!)
  byId("queue-count").textContent = `${m.queue_len}/${m.queue_limit}`;
  const tbody = byId("queue-body");
  byId("queue-empty").hidden = v.queue.length > 0;
  const activeIds = new Set();

  v.queue.forEach((tx, index) => {
    activeIds.add(tx.id);
    let entry = queueRowMap.get(tx.id);
    if (!entry) {
      const tr = document.createElement("tr");
      tr.className = "queue-row";
      tr.dataset.paymentId = String(tx.id);
      tr.tabIndex = 0;

      const refCell = document.createElement("td");
      refCell.className = "cell-ref";
      const srcCell = document.createElement("td");
      srcCell.className = "cell-src";
      const amtCell = document.createElement("td");
      amtCell.className = "cell-amt";
      const flagsCell = document.createElement("td");
      const stateCell = document.createElement("td");
      const statePill = document.createElement("span");
      statePill.className = "state-pill";
      stateCell.append(statePill);

      const slaCell = document.createElement("td");
      slaCell.className = "sla-cell";
      const slaWrap = document.createElement("div");
      slaWrap.className = "sla-wrap";
      const slaTrack = document.createElement("div");
      slaTrack.className = "sla-track";
      const slaFill = document.createElement("div");
      slaFill.className = "sla-fill";
      slaTrack.append(slaFill);
      const slaSec = document.createElement("span");
      slaSec.className = "sla-sec";
      slaWrap.append(slaTrack, slaSec);
      slaCell.append(slaWrap);

      tr.append(refCell, srcCell, amtCell, flagsCell, stateCell, slaCell);
      tr.addEventListener("click", () => selectPaymentById(tx.id));
      tr.addEventListener("keydown", e => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectPaymentById(tx.id);
        }
      });

      entry = { tr, refCell, srcCell, amtCell, flagsCell, statePill, slaFill, slaSec, flagSig: "", stateSig: "", totalSla: tx.total_sla_ticks, remainingTicks: tx.remaining_ticks };
      queueRowMap.set(tx.id, entry);
      tbody.append(tr);
    }

    // Maintain exact engine order without tearing down existing nodes
    if (tbody.children[index] !== entry.tr) {
      tbody.insertBefore(entry.tr, tbody.children[index] || null);
    }

    entry.tr.classList.toggle("selected", tx.selected);
    entry.tr.classList.toggle("urgent-sla", tx.remaining_seconds <= 3);
    entry.tr.setAttribute("aria-selected", String(tx.selected));

    const refText = (tx.selected ? "▸ " : "") + "#" + tx.reference;
    if (entry.refCell.textContent !== refText) entry.refCell.textContent = refText;
    if (entry.srcCell.textContent !== tx.source) entry.srcCell.textContent = tx.source;
    const amtText = formatCredits(tx.cents) + " CR";
    if (entry.amtCell.textContent !== amtText) entry.amtCell.textContent = amtText;

    const flagSig = `${tx.duplicate}:${tx.risk}:${tx.urgent}:${tx.from_dlq}`;
    if (entry.flagSig !== flagSig) {
      entry.flagSig = flagSig;
      entry.flagsCell.replaceChildren();
      if (tx.duplicate) {
        const b = document.createElement("span");
        b.className = "flag-badge repeat";
        b.textContent = "REPEAT";
        entry.flagsCell.append(b);
      }
      if (tx.risk) {
        const b = document.createElement("span");
        b.className = "flag-badge risk";
        b.textContent = "RISK";
        entry.flagsCell.append(b);
      }
      if (tx.urgent) {
        const b = document.createElement("span");
        b.className = "flag-badge urgent";
        b.textContent = "URGENT";
        entry.flagsCell.append(b);
      }
      if (!tx.duplicate && !tx.risk && !tx.urgent) {
        const b = document.createElement("span");
        b.className = "flag-badge regular";
        b.textContent = "REGULAR";
        entry.flagsCell.append(b);
      }
      if (tx.from_dlq) {
        const b = document.createElement("span");
        b.className = "flag-badge dlq";
        b.textContent = "DLQ";
        entry.flagsCell.append(b);
      }
    }

    if (entry.stateSig !== tx.state) {
      entry.stateSig = tx.state;
      entry.statePill.textContent = tx.state;
      entry.statePill.className = `state-pill state-${tx.state}`;
    }

    entry.totalSla = tx.total_sla_ticks;
    entry.remainingTicks = tx.remaining_ticks;
    entry.slaSec.textContent = `${String(tx.remaining_seconds).padStart(2, "0")}s`;
    const slaState = tx.remaining_seconds <= 3 ? "bad" : tx.remaining_seconds <= 6 ? "warn" : "";
    entry.slaSec.className = "sla-sec" + (slaState ? " " + slaState : "");
    entry.slaFill.className = "sla-fill" + (slaState ? " " + slaState : "");
  });

  for (const [id, entry] of queueRowMap.entries()) {
    if (!activeIds.has(id)) {
      entry.tr.remove();
      queueRowMap.delete(id);
    }
  }

  // Operator Message
  const msgEl = byId("game-message");
  msgEl.textContent = v.message.text;
  msgEl.className = `game-message ${v.message.kind || "info"}`;

  // Live Objectives Pills
  const objSig = JSON.stringify(v.objectives);
  if (objSig !== lastObjectivesSig) {
    lastObjectivesSig = objSig;
    const strip = byId("objectives-strip");
    strip.replaceChildren();
    v.objectives.forEach(o => {
      const span = document.createElement("span");
      span.className = "obj-pill " + (o.met ? "met" : "miss");
      span.textContent = `${o.met ? "✓" : "!"} ${o.label.split(" ")[0]} ${o.actual}`;
      span.title = `${o.label}: actual ${o.actual} (target ${o.target})`;
      strip.append(span);
    });
  }

  // Update Lifecycle Strip fallback when nothing is actively in flight
  const activeFlight = v.flights.length ? v.flights[v.flights.length - 1] : null;
  if (activeFlight) {
    byId("lc-tx").textContent = `TRANSACTION #${activeFlight.reference}`;
    byId("lc-src").textContent = activeFlight.source;
    byId("lc-dest").textContent = activeFlight.via_backup ? "BACKUP" : activeFlight.lane;
    const stEl = byId("lc-state");
    stEl.textContent = activeFlight.via_backup ? "REROUTING" : "PROCESSING";
    stEl.className = "lc-state";
    byId("lc-caption").textContent = activeFlight.via_backup
      ? `Rerouting #${activeFlight.reference} via backup gateway to ${activeFlight.lane}…`
      : `Transmitting #${activeFlight.reference} from Payment Hub to ${activeFlight.lane}…`;
  } else if (lastLifecycle) {
    byId("lc-tx").textContent = `TRANSACTION #${lastLifecycle.ref}`;
    byId("lc-src").textContent = lastLifecycle.src;
    byId("lc-dest").textContent = lastLifecycle.dest;
    const stEl = byId("lc-state");
    stEl.textContent = lastLifecycle.state;
    stEl.className = "lc-state" + (lastLifecycle.stateKind === "warn" ? " warn" : lastLifecycle.stateKind === "bad" ? " bad" : "");
    byId("lc-caption").textContent = lastLifecycle.caption;
  } else if (v.queue.length) {
    const sel = v.queue.find(q => q.selected) || v.queue[0];
    byId("lc-tx").textContent = `TRANSACTION #${sel.reference}`;
    byId("lc-src").textContent = sel.source;
    byId("lc-dest").textContent = sel.state === "NEW" ? "AWAIT ROUTE" : sel.state;
    const stEl = byId("lc-state");
    stEl.textContent = sel.state;
    stEl.className = "lc-state" + (sel.state === "UNKNOWN" || sel.state === "MISMATCH" ? " warn" : "");
    byId("lc-caption").textContent = `Selected #${sel.reference} (${sel.source}) · press 1–4 to route or C/R to recover.`;
  }

  // Contextual Highlights on Operational Buttons
  const c = v.controls;
  byId("btn-check").classList.toggle("highlight", c.can_check);
  byId("btn-retry").classList.toggle("highlight", c.can_retry);
  byId("btn-failover").classList.toggle("highlight", c.can_failover);
  byId("btn-breaker").classList.toggle("highlight", c.can_breaker);
  byId("btn-dlq").classList.toggle("highlight", c.can_dlq);
  byId("btn-dlq-badge").textContent = String(v.broker.dlq_count);
  byId("btn-liquidity").classList.toggle("highlight", c.can_rebalance && v.liquidity.value < 55);
  byId("btn-pause").innerHTML = v.paused ? "<kbd>P</kbd> Resume" : "<kbd>P</kbd> Pause";
  byId("btn-survival-end").hidden = v.mode !== "survival";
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
    btn.disabled = !u.can_afford;
    btn.innerHTML = u.cost === null ? "MAX TIER" : `<kbd>${u.key}</kbd> Buy · ${u.cost} CR`;
    btn.addEventListener("click", () => sendKey(u.key));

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
}

function renderResultsView(v) {
  showView("results");
  byId("res-title").textContent = v.title;
  byId("res-sub").textContent = `${v.mode_name} · ${v.difficulty.toUpperCase()} · ${v.report.summary}`;

  const gradeEl = byId("res-grade");
  gradeEl.textContent = v.report.grade;
  gradeEl.className = `grade-badge grade-${v.report.grade}`;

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

function renderAchievementsView(v) {
  showView("achievements");
  const scope = v.persistence_enabled ? "Saved locally in this browser" : "Saving paused (session only)";
  byId("ach-stats").textContent = `Finished runs: ${v.runs} · Correct routes: ${v.correct} · ${scope}`;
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
}

function updateSaveUi() {
  if (!storageReady) {
    saveToggleBtn.disabled = true;
    saveToggleBtn.setAttribute("aria-pressed", "false");
    saveToggleBtn.textContent = "💾 Session Only";
    if (session) statusEl.textContent = "Online · Payment Rush 2.0 · Session only";
    return;
  }
  saveToggleBtn.disabled = false;
  saveToggleBtn.setAttribute("aria-pressed", String(saveEnabled));
  saveToggleBtn.textContent = saveEnabled ? "💾 Save On" : "💾 Save Paused";
  if (session) {
    statusEl.textContent = saveEnabled
      ? "Online · Payment Rush 2.0 · Saved in this browser"
      : "Online · Payment Rush 2.0 · Saving paused (session only)";
  }
}

function syncBrowserPersistence(frame) {
  if (!session || !storageReady || !saveEnabled) return;
  if (typeof frame.profile_revision === "number" && frame.profile_revision !== lastSavedRevision) {
    if (browserStorage.saveProfile(session.export_profile())) {
      lastSavedRevision = frame.profile_revision;
    }
  }
}

function formatUtcTimestamp(ts) {
  if (!ts) return "—";
  return ts.replace("T", " ").replace("Z", "").slice(0, 16);
}

function renderRecordsView(v) {
  showView("records");
  const modeNote = v.persistence_enabled ? "Saved locally in this browser" : "Saving paused (session only)";
  byId("rec-career").textContent = `Career cleared: ${v.career_completed}/8 · Missions unlocked: ${v.career_unlocked} · ${modeNote}`;

  const tbody = byId("rec-table-body");
  tbody.replaceChildren();
  if (!v.rows.length) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>No records yet. Complete a shift to save your best score.</td><td class="num">-</td>`;
    tbody.append(tr);
  } else {
    v.rows.forEach(r => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${escapeHtml(r.label)}</td><td class="num">${r.score.toLocaleString()}</td>`;
      tbody.append(tr);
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
      const modeDetail = item.mode === "career"
        ? `${item.mode_name} · S${item.stage}`
        : `${item.mode_name} · ${item.difficulty.toUpperCase()}`;
      const outcomeLabel = item.won ? "CLEARED" : "ENDED";
      tr.innerHTML =
        `<td>${escapeHtml(formatUtcTimestamp(item.timestamp))}</td>` +
        `<td>${escapeHtml(modeDetail)}</td>` +
        `<td class="num">${item.score.toLocaleString()}</td>` +
        `<td class="num">${Number(item.accuracy).toFixed(1)}%</td>` +
        `<td><span class="mini-grade grade-${escapeHtml(item.grade)}">${escapeHtml(item.grade)}</span></td>` +
        `<td><span class="outcome-pill ${item.won ? "won" : ""}">${outcomeLabel}</span></td>`;
      hbody.append(tr);
    });
  }
}

function renderHelpView(state) {
  showView("help");
  byId("help-return-btn").innerHTML = state === "gamehelp"
    ? "Return to shift <kbd>ENTER</kbd>"
    : "Return to menu <kbd>ENTER</kbd>";
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* ================= Smooth 60 FPS Visual Interpolation ================= */

function animateVisuals(now) {
  if (!latestFrame || asciiMode || latestFrame.state !== "game") return;
  const v = latestFrame.view;
  if (!v) return;

  const isRunning = active && !document.hidden && !v.paused;
  const interpTicks = (!reducedMotionQuery.matches && isRunning)
    ? Math.max(0, Math.min(1.2, (now - lastSyncAt) / 100))
    : 0;
  const smoothTick = v.tick + (v.remainder || 0) + interpTicks;

  // 1. Interpolate in-flight payment packets along SVG paths
  for (const f of v.flights) {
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

  // 2. Interpolate inbound arrival packets (SRC -> HUB)
  for (let i = inboundPackets.length - 1; i >= 0; i--) {
    const p = inboundPackets[i];
    const progress = (now - p.start) / p.duration;
    if (progress >= 1 || !isRunning) {
      p.el.remove();
      inboundPackets.splice(i, 1);
      continue;
    }
    const len = p.path.getTotalLength();
    const pt = p.path.getPointAtLength(progress * len);
    p.el.setAttribute("cx", pt.x.toFixed(1));
    p.el.setAttribute("cy", pt.y.toFixed(1));
  }

  // 3. Clean up expired SVG bursts
  for (let i = activeBursts.length - 1; i >= 0; i--) {
    if (now - activeBursts[i].born > 560) {
      activeBursts[i].el.remove();
      activeBursts.splice(i, 1);
    }
  }

  // 4. Smoothly shrink SLA progress bars
  for (const entry of queueRowMap.values()) {
    const rem = Math.max(0, entry.remainingTicks - interpTicks);
    const ratio = Math.max(0, Math.min(1, rem / Math.max(1, entry.totalSla)));
    entry.slaFill.style.transform = `scaleX(${ratio.toFixed(4)})`;
  }

  // 5. Smoothly animate Lifecycle Strip dot for latest active flight
  const dotIn = byId("lc-dot-in");
  const dotOut = byId("lc-dot-out");
  if (v.flights.length) {
    const f = v.flights[v.flights.length - 1];
    const span = Math.max(1, f.due_tick - f.start_tick);
    const progress = Math.max(0, Math.min(1, (smoothTick - f.start_tick) / span));
    dotIn.hidden = true;
    dotOut.hidden = false;
    dotOut.style.left = `${(progress * 100).toFixed(1)}%`;
  } else {
    dotIn.hidden = true;
    dotOut.hidden = true;
  }
}

/* ================= Main Sync & Frame Loop ================= */

function renderSnapshot() {
  if (!session) return;
  const prevState = latestFrame ? latestFrame.state : null;
  const frame = JSON.parse(session.frame());
  latestFrame = frame;
  lastSyncAt = performance.now();

  if (prevState === "game" && frame.state !== "game" && frame.state !== "shop" && frame.state !== "audit" && frame.state !== "gamehelp") {
    clearGameDomCaches();
  }
  if (frame.paused) {
    clearTransientFx();
  }

  applyTheme(frame.theme);
  handleEngineEvents(frame.events);
  syncBrowserPersistence(frame);

  if (asciiMode) {
    renderAscii(frame);
  } else {
    switch (frame.state) {
      case "menu": renderMenuView(frame.view); break;
      case "game": renderGameView(frame.view); break;
      case "shop": renderShopView(frame.view); break;
      case "audit": renderAuditView(frame.view); break;
      case "results": renderResultsView(frame.view); break;
      case "achievements": renderAchievementsView(frame.view); break;
      case "records": renderRecordsView(frame.view); break;
      case "help":
      case "gamehelp": renderHelpView(frame.state); break;
    }
    animateVisuals(lastSyncAt);
  }
}

function stop() {
  active = false;
  if (rafId !== null) cancelAnimationFrame(rafId);
  rafId = null;
  clearTransientFx();
  audio.stopPulse();
}

function fail(err) {
  stop();
  statusEl.textContent = "Could not load or run the game. Please retry.";
  byId("loading-text").textContent = "Game unavailable. Check your internet connection and browser settings.";
  outputEl.textContent = "Game unavailable. Check your internet connection and browser settings.";
  showView("loading");
  retryBtn.hidden = false;
  console.error(err);
  if (session) {
    try { session.destroy(); } catch {}
    session = null;
  }
  latestFrame = null;
  previousAsciiActions = "";
  actionsEl.replaceChildren();
  clearGameDomCaches();
}

function tickLoop(now) {
  if (!active) return;
  if (document.hidden) {
    lastEngineAt = now;
    lastSyncAt = now;
  } else {
    // Authoritative 10 Hz engine step (every 100ms), decoupled from 60fps visuals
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
  rafId = requestAnimationFrame(tickLoop);
}

function resume() {
  if (active || !session) return;
  active = true;
  lastEngineAt = performance.now();
  lastSyncAt = lastEngineAt;
  renderSnapshot();
  if (audio.musicEnabled) audio.startPulse();
  rafId = requestAnimationFrame(tickLoop);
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

function selectPaymentById(id) {
  if (!active || !session) return;
  try {
    audio.ensureContext();
    session.select_payment(id);
    renderSnapshot();
  } catch (err) {
    fail(err);
  }
}

/* ================= Pyodide Runtime Loader ================= */

async function loadRuntime() {
  if (!window.loadPyodide) {
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = runtime + "pyodide.js";
      script.onload = resolve;
      script.onerror = () => { script.remove(); reject(new Error("Python runtime could not load")); };
      document.head.append(script);
    });
  }
  return window.loadPyodide({ indexURL: runtime });
}

async function openOnline() {
  requestedPanel = "online";
  terminalPanel.hidden = true;
  onlinePanel.hidden = false;
  retryBtn.hidden = true;
  if (session) {
    resume();
    (asciiMode ? screenEl : consoleEl).focus();
    return;
  }
  if (loading) return;
  loading = true;
  showView("loading");
  statusEl.textContent = "Loading Python game engine…";
  byId("loading-text").textContent = "Loading Python simulation engine…";
  try {
    const [pyodide, response] = await Promise.all([loadRuntime(), fetch(gameURL)]);
    if (!response.ok) throw new Error("Game package unavailable: " + response.status);
    const archive = new Uint8Array(await response.arrayBuffer());
    pyodide.FS.writeFile("/tmp/payment-rush.pyz", archive);
    session = pyodide.runPython("import sys\nsys.path.insert(0, '/tmp/payment-rush.pyz')\nfrom payment_rush.browser import BrowserSession\nBrowserSession()");
    storageReady = browserStorage.available();
    saveEnabled = storageReady && browserStorage.isSaveEnabled();
    session.set_persistence(saveEnabled);
    if (storageReady) {
      const saved = browserStorage.loadProfile();
      if (saved) session.import_profile(saved);
    }
    lastSavedRevision = session.profile_revision;
    updateSaveUi();
    if (requestedPanel === "online") {
      resume();
      (asciiMode ? screenEl : consoleEl).focus();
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
  terminalPanel.scrollIntoView({ block: "start" });
}

/* ================= Event Wiring ================= */

cacheSvgPaths();

byId("online").addEventListener("click", openOnline);
retryBtn.addEventListener("click", openOnline);
byId("terminal").addEventListener("click", openTerminal);
byId("back-home").addEventListener("click", closeOnline);

saveToggleBtn.addEventListener("click", () => {
  if (!storageReady || !session) return;
  saveEnabled = !saveEnabled;
  browserStorage.setSaveEnabled(saveEnabled);
  session.set_persistence(saveEnabled);
  if (saveEnabled) {
    browserStorage.saveProfile(session.export_profile());
    lastSavedRevision = session.profile_revision;
    showToast("Browser Saving Enabled", "Scores, career progress and run history will persist locally in this browser.", "good");
  } else {
    showToast("Browser Saving Paused", "New changes stay in memory for this tab until you resume saving.", "warn");
  }
  updateSaveUi();
  renderSnapshot();
});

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
  if (storageReady) browserStorage.clearProfile();
  session.clear_profile();
  lastSavedRevision = session.profile_revision;
  renderSnapshot();
  showToast("Saved Data Cleared", "Local browser records, career progress and run history were reset.", "warn");
});

soundToggleBtn.addEventListener("click", () => {
  audio.sfxEnabled = !audio.sfxEnabled;
  soundToggleBtn.setAttribute("aria-pressed", String(audio.sfxEnabled));
  soundToggleBtn.textContent = audio.sfxEnabled ? "🔊 SFX On" : "🔇 SFX Muted";
  if (audio.sfxEnabled) audio.play("dispatched");
});

musicToggleBtn.addEventListener("click", () => {
  audio.musicEnabled = !audio.musicEnabled;
  musicToggleBtn.setAttribute("aria-pressed", String(audio.musicEnabled));
  musicToggleBtn.textContent = audio.musicEnabled ? "♪ Pulse On" : "♪ Pulse Off";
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
  viewToggleBtn.textContent = asciiMode ? "🖥 Command Center" : "⌨ ASCII View";
  consoleEl.hidden = asciiMode;
  asciiWrapper.hidden = !asciiMode;
  if (session) renderSnapshot();
  (asciiMode ? screenEl : consoleEl).focus();
});

// Wire Menu buttons
byId("menu-diff-btn").addEventListener("click", () => sendKey("d"));
byId("menu-theme-btn").addEventListener("click", () => sendKey("t"));
byId("menu-stage-prev").addEventListener("click", () => sendKey("k"));
byId("menu-stage-next").addEventListener("click", () => sendKey("j"));
byId("menu-start-btn").addEventListener("click", () => sendKey("enter"));
byId("menu-help-btn").addEventListener("click", () => sendKey("h"));
byId("menu-ach-btn").addEventListener("click", () => sendKey("a"));
byId("menu-rec-btn").addEventListener("click", () => sendKey("l"));

// Delegated data-key button handler across Console views
consoleEl.addEventListener("click", event => {
  const btn = event.target.closest("button[data-key]");
  if (!btn || btn.disabled) return;
  sendKey(btn.dataset.key);
});

document.addEventListener("visibilitychange", () => {
  const now = performance.now();
  lastEngineAt = now;
  lastSyncAt = now;
  if (document.hidden) {
    clearTransientFx();
    audio.stopPulse();
  } else if (active && audio.musicEnabled) {
    audio.startPulse();
  }
});

document.addEventListener("keydown", event => {
  if (!active || event.ctrlKey || event.altKey || event.metaKey ||
      event.target.closest("input,textarea,select") ||
      (event.target.closest("button,a") && ["Enter", " "].includes(event.key))) return;
  const mapped = { ArrowUp: "up", ArrowDown: "down", Enter: "enter", Escape: "escape" };
  const key = mapped[event.key] || event.key.toLowerCase();
  if (key === "m") {
    event.preventDefault();
    soundToggleBtn.click();
    return;
  }
  if (/^[1-6dwstjakhlpucfrqxbve? ]$/.test(key) || ["up", "down", "enter", "escape"].includes(key)) {
    event.preventDefault();
    sendKey(key);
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

byId("powershell").textContent = command;
byId("copy-command").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(command);
    byId("copy-status").textContent = "Copied.";
  } catch {
    byId("copy-status").textContent = "Select the command above and copy it manually.";
  }
});

// Deep links for the two play options. No automatic download occurs for terminal.
if (window.location.hash === "#online") openOnline();
else if (window.location.hash === "#terminal") openTerminal();
