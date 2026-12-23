# Game design and architecture

## Product intent

An approachable payment-operations arcade with meaningful operational trade-offs, not a replica of any bank or real-world infrastructure. A 90-second shift is the main onboarding loop. Career introduces mechanics gradually up to the multi-incident CTO boss wave; Sandbox enables safe practice.

Payment Rush 2.1 powers **two cohesive experiences from a single Python simulation engine**:
- **Terminal edition**: compact 78×25 ASCII layout plus an automatic Enhanced 100×30+ / 120×35+ layout (`Auto / Classic / Enhanced`), independent color/Unicode capability detection, 6-cell deadline bars, and an optional `navy` palette.
- **Browser edition**: responsive desktop (≥ 1100px), tablet (768–1099px), and mobile (< 768px + landscape < 520px height) command center with a single accessible queue representation, separated Selected / In transit / Last event status panels, press-to-release selection race guards, collapsible SVG network topology, synthesized Web Audio, guided 5-step practice, and an independent Classic ASCII view toggle.

## Architecture

```text
Python simulation engine (payment_rush/engine.py — 10 Hz authoritative ticks)
        │
        ▼
Versioned Game State & Confirmed Events (schema_version: 2 in browser.py)
   ├── Terminal renderer (payment_rush/ui.py + terminal.py — ASCII interface)
   └── Browser renderer (web/app.js + style.css — SVG, motion, audio, keyed DOM)
```

## State model

A new request is classified in priority order `repeat > risk > urgent > regular`, then dispatched.
Routing lanes have cooldowns and asynchronous transit time. A dropped acknowledgement moves the request to `UNKNOWN`; a status query (`C`) with finite delay confirms settlement or marks `RETRY`. A retry (`R`) preserves the `Payment` instance and reference. Terminal completion is guarded by request ID and settled reference; repeat references may be rejected but never settle twice.

### Payment Rush 2.0 operational mechanics

- **Message broker telemetry**: tracks queue utilization, backlog state (`HEALTHY` / `BACKLOG` / `CONGESTED`), and consumer lag.
- **Circuit breaker (`B`)**: free temporary lane isolation that stops traffic to a failing service, halts outage cascade timers, and holds SLA countdowns for queued payments targeting that lane.
- **Dead-letter queue (`E`)**: expired or overflowed unsettled requests are parked in a bounded DLQ for a short recovery window; recovering re-enqueues with a grace SLA while preserving duplicate-settlement guards.
- **Settlement reconciliation (`reconcile` / `MISMATCH`)**: ledger sync drift surfaces `MISMATCH` payments that must be reconciled with `C` before finalizing or safely retrying.
- **Virtual settlement liquidity (`V`)**: settlements draw from a regenerating virtual liquidity pool; heavy bursts or `liquidity` incidents drain capacity, and operators can spend 25 credits to rebalance to 100%.
- **Cascading incidents & CTO Boss Wave**: unmitigated primary incidents at higher stages or in Incident Commander can trigger dependent secondary incidents without disturbing the independent arrival/event RNG streams. Career Stage 8 triggers a simultaneous multi-incident boss wave (`gateway` + `surge` + `lag` + `timeout`).
- **Mission objectives & End-of-shift report**: tracks live accuracy, average latency, and service availability targets and produces a graded operational summary (`S`/`A`/`B`/`C`/`D`) with decision insights.

### Payment Rush 2.1 presentation contract & guided practice

- **Authoritative deadline & hold model**: `engine.py` defines `deadline_metrics()` and `Game.is_deadline_held(p)` as the sole source of truth. Deadlines display `ceil(remaining_ticks / 10)` seconds with exact thresholds (`>60` normal, `31–60` amber, `0–30` red with `!`). Under a circuit breaker hold, `held_ticks` prevents `total_sla_ticks` drift so displayed fill and seconds freeze cleanly and resume without a jump.
- **Selection identity & race protection**: rows, focus, and button activation are keyed strictly by `payment.id` (never reference or array index). `BrowserSession.act_on_payment(key, expected_id)` cancels activation and emits `"Selection changed. Choose a payment."` if selection shifts or disappears between press and release. Keyboard auto-repeat is ignored on irreversible actions while kept for queue navigation.
- **Shared guided first shift (`payment_rush/tutorial.py`)**: an isolated 5-step practice session shared across terminal and browser without touching live `Game` state, RNG, daily seeds, or records. Persists only an optional `tutorial_v1_seen` flag when saving is enabled.
- **Run-scoped event deduplication & shift tips**: `BrowserSession` increments `run_id` per run so redraws, pauses, view switches, and resizes never duplicate feedback, combo milestone accents (upward crossing of 10/25/50), or 180ms lane arrival glows. `Game.actionable_tip()` derives one tip from attributable error categories when present.

### Deterministic simulation & smooth rendering

The game uses a 10 Hz deterministic, single-threaded engine (`TICKS = 10`). Arrival RNG, event RNG, and per-payment outcome RNG remain separate so deterministic daily sequences stay independent of routing decisions. In the browser, visual motion (packet transit along SVG paths and SLA bars) is smoothly interpolated via `requestAnimationFrame` between 10 Hz engine ticks without altering simulation decisions, simulating expiry between frames, or leaking hidden `outcome_settled` / `unknown` flags. Virtual time pauses for shops, help, audit, resizing, player pause, and hidden browser tabs.

## Modules

- `engine.py`: authoritative simulation, payments, queues, flights, multi-incident/cascade engine, circuit breaker, DLQ, liquidity, reconciliation, deadline/hold metrics, actionable error tips, objectives, shift report, and confirmed event stream.
- `tutorial.py`: shared, isolated 5-step guided first-shift exercise used by both terminal and browser.
- `browser.py`: nonblocking browser adapter exposing schema v2 structured JSON state/events, `act_on_payment` race guard, tutorial view, and ANSI lines.
- `terminal.py`: POSIX cbreak/select or Windows console + nonblocking msvcrt, UTF-8 capability detection, ANSI-safe cell clipping, alternate-screen rendering and teardown.
- `ui.py`: compact 78×25 and enhanced 100×30+/120×35+ terminal screens, tutorial screen, and palettes (`classic`, `navy`, `matrix`, `amber`, `ice`); text remains meaningful without color.
- `storage.py`: validated local profile, atomic file replacement, v0.1 score migration, achievements, optional `display_mode` and `tutorial_v1_seen` preferences.
- `__main__.py`: CLI (`--display`, `--theme`, `--no-color`, etc.), virtual clock, keyboard state, tutorial/menu overlays, demo, daily seeds.
- `web/`: Payment Rush 2.1 responsive browser command center (`index.html`, `style.css`, `app.js`, optimized `cover.webp` + `cover.png`).
- `scripts/`: portable zipapp, static web bundler with asset hashing, and native archive/checksum builders.
- `tests/`: engine, browser adapter, v2.1 contract/layout/tutorial suite (`test_v21.py`), packaging, POSIX PTY smoke, and Chromium Playwright verification (`browser_smoke.cjs`).

## Simplifications

Risk is a plainly marked fictional flag, repeated references are explicitly identified, liquidity is a virtual percentage pool, and credits are not money. No real fraud model, balances, ledger, AML decision, bank connectivity, Kafka client, or operational security control exists. In the browser edition, each player's validated profile and recent shift history (up to 50 finished runs) persist locally in `localStorage` with a pause-saving toggle and one-click clear control; no servers, accounts, cookies, or uploads are used.
