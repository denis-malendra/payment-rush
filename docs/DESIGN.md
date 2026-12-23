# Game design and architecture

## Product intent

An approachable payment-operations arcade with meaningful operational trade-offs, not a replica of any bank or real-world infrastructure. A 90-second shift is the main onboarding loop. Career introduces mechanics gradually up to the multi-incident CTO boss wave; Sandbox enables safe practice.

Payment Rush 2.0 powers **two distinct experiences from a single Python simulation engine**:
- **Terminal edition**: compact, ASCII-safe 78×25 command center.
- **Browser edition**: interactive retro operations center with an animated SVG routing network, smoothly interpolated payment packets, animated SLA bars, synthesized Web Audio feedback, end-of-shift operational report, and an optional Classic ASCII view toggle.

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

### Deterministic simulation & smooth rendering

The game uses a 10 Hz deterministic, single-threaded engine (`TICKS = 10`). Arrival RNG, event RNG, and per-payment outcome RNG remain separate so deterministic daily sequences stay independent of routing decisions. In the browser, visual motion (packet transit along SVG paths and SLA bars) is smoothly interpolated via `requestAnimationFrame` between 10 Hz engine ticks without altering simulation decisions or leaking hidden `outcome_settled` / `unknown` flags. Virtual time pauses for shops, help, audit, resizing, player pause, and hidden browser tabs.

## Modules

- `engine.py`: authoritative simulation, payments, queues, flights, multi-incident/cascade engine, circuit breaker, DLQ, liquidity, reconciliation, objectives, shift report, and confirmed event stream.
- `browser.py`: nonblocking, memory-only browser adapter exposing schema v2 structured JSON state/events alongside ANSI lines.
- `terminal.py`: POSIX cbreak/select or Windows console + nonblocking msvcrt, ANSI alternate-screen rendering and teardown.
- `ui.py`: ASCII-safe screens and palettes (78×25 minimum); text remains meaningful without color.
- `storage.py`: validated local profile, atomic file replacement, v0.1 score migration, achievements.
- `__main__.py`: CLI, virtual clock, keyboard state, menu overlays, demo, daily seeds.
- `web/`: Payment Rush 2.0 browser command center (`index.html`, `style.css`, `app.js`, optimized `cover.webp` + `cover.png`).
- `scripts/`: portable zipapp, static web bundler with asset hashing, and native archive/checksum builders.
- `tests/`: engine, browser adapter, packaging, POSIX PTY smoke, and Chromium Playwright desktop/mobile smoke tests.

## Simplifications

Risk is a plainly marked fictional flag, repeated references are explicitly identified, liquidity is a virtual percentage pool, and credits are not money. No real fraud model, balances, ledger, AML decision, bank connectivity, Kafka client, or operational security control exists. In the browser edition, each player's validated profile and recent shift history (up to 50 finished runs) persist locally in `localStorage` with a pause-saving toggle and one-click clear control; no servers, accounts, cookies, or uploads are used.
