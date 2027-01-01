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

### Payment Rush 2.2 & 2.3: Payment details & Operations ruleset

- **Shared payment record & view model (`payment_rush/payment_details.py`)**: deterministic fictional party/bank/purpose/screening identities generated once via SHA-256 keyed on `(effective_shift_seed, original_id, CATALOGUE_VERSION)` without touching gameplay RNG. Stores a shift-scoped bounded archive (all live, in-flight, and DLQ records + latest 100 closed records + any pinned opened record) plus shift-long `original_by_ref` metadata and newest 20 timeline events per record.
- **Command boundary & input safety**: `opened_id` is tracked separately from queue selection. Each payment record increments an integer `revision` on eligibility/state transitions (never on countdown ticks). Detailed `act_on_payment(key, expected_id, expected_shift, expected_revision)` calls validate shift token, screen, open ID, revision, queue membership, and legal state before any mutation, rejecting stale presses with `"Payment changed. Check its current status."`. Terminal input batches discard additional payment commands after a target or state change.
- **Operations ruleset (`ruleset="operations"`, Arcade only)**: suppresses routing flags/hints in the queue, ASCII, notifications, and audit list; requires opening a payment before `1–4`, `C`, or `R`; copies original instruction attributes on repeats while consuming baseline RNG draws; applies Operations pacing (`easy: 65/350`, `normal: 50/250`, `hard: 35/180`, 20-tick min arrival gap, 120-tick min base SLA); restores DLQ recoveries safely (`UNKNOWN`/`MISMATCH`/`RETRY`/`NEW`) without blind resends; separates best scores by difficulty (`arcade:operations:<difficulty>`) and tags run history with `ruleset` while excluding Operations from Career unlocks and achievements.
- **Audit Payments tab & Operations practice**: `A` adds a read-only `Payments` tab (newest activity first) rejecting all payment mutations. `OperationsPracticeSession` in `tutorial.py` teaches precedence (`2`, `3`, `4`) and safe retry (`1` -> timeout -> blocked early `R` -> `C` -> `R`) with zero record or credit awards.
- **Training exercises**: Open Training exercises (`N`) from the main menu or Guide in either edition. Choose timeout, gateway outage, reconciliation, queue pressure, dead-letter recovery, or liquidity. Use `X` to reset the current exercise, `N` to choose another, or Escape to return to the main menu. In the terminal, Escape and `Q` return to the menu even while practice is paused for resize. Both browser presentations announce feedback and the next instruction together. Each exercise uses a fresh, deterministic Sandbox with fictional payments. Practice time advances only to resolve an action, and practice never writes to the player profile or touches live random streams.

### Payment Rush 2.4: Game modes, Watch Demo & Single-Screen Details

- **Focused menu & mode retirement (`engine.py`, `storage.py`, `browser.py`, `__main__.py`, `ui.py`, `web/`)**: Ships three playable modes (`arcade`, `career`, `sandbox`) plus `Watch Demo` in fixed `GAME MODES` order. Separates `PLAYABLE_MODES` from `HISTORICAL_MODES` (`survival`, `incident`, `daily`), migrating earned `survivor`/`daily` badges idempotently into `legacy_achievements` (displayed separately under *Legacy achievements*) and preserving retired records/history read-only under *Legacy* in Records. Replaces those two active achievement slots with `crisis_manager` (win with >= 3 ended incidents) and `reliable_operator` (win 5 Standard Arcade shifts), tracking `stats.best_incidents_won` and `stats.arcade_wins`.
- **Shared deterministic Watch Demo (`payment_rush/demo.py`)**: A 900-tick (90s at 10 Hz) `DemoSession` owning a disposable Standard Sandbox simulation with narrowly scoped curated-arrival/incident hooks plus an isolated temporary Operations investigation example excluded from report totals. Covers all 10 operational chapters (arrivals, routing, precedence, Operations investigation, timeout/check/retry, breaker & backup, surge/lag/shop upgrade, liquidity rebalance/mismatch reconciliation/audit log, overlapping incidents/DLQ recovery, and real operational report). Exposes a common `demo` JSON payload (`null` outside Demo), requires explicit resume after hidden tab or undersized terminal pauses, transitions cleanly to `"error"` on failed scripted actions, and guarantees zero profile mutation or persistence across all exit paths. Accessible from menu (`4`), one-click browser card, or `--showcase` CLI flag.
- **Single-screen terminal & ASCII payment details (`ui.resolve_detail_geometry`, `ui.payment_detail_screen`)**: replaces paginated *Decision* / *Parties* / *History* screens with a single fixed-table view fitting `78×25` (Compact), `100×30` (Full), `120×35` (Extended), and `140×40+` live Split (queue + network left pane alongside a `≥100`-cell detail table; Audit always renders full-width read-only). Native `classic` mode forces Compact ASCII with spare rows allocated to history; `unicode_ok=False` and browser ASCII preserve identical geometry with ASCII separators.
- **Anchored history scrolling & overflow fallback (`ui.DetailScrollState`)**: `Left`/`Right` scrolls reverse-chronological events (including same-tick ties) in place while pinning the top visible event across live arrivals and viewport resizes. Unusually long descriptive values mark trailing `~` only after padding/label compression and expose full wrapped text inside the history area via `.` (`[.] Full text`).
- **Investigation layout**: Terminal and ASCII place the amount first in the transaction table and put findings above parties and history. The graphical Command Center pins the payment ID, amount, current status and SLA above shortcuts to Findings, Parties and History. The evidence region has an inset keyboard focus outline. Up and Down scroll when focus is on an evidence heading or in the evidence region. From the queue or detail header, Up and Down navigate payments by ID in current queue order, stopping at either end or when the inspected record has left the queue. Expiry updates the open record in place and preserves the first visible history entry while it is retained, including when the History heading is still on screen. Graphical Audit lists its retained events oldest first. Operations shows the underlying evidence and gives all four routing choices equal treatment.
- **Dynamic browser ASCII sizing (`BrowserSession.set_ascii_viewport` + `web/app.js`)**: measures the visible `.screen` container from computed monospace cell width and line height via `ResizeObserver`, `visualViewport`, and font-load completion coalesced per animation frame, clamping small viewports to a scrollable `78×25` grid without pausing simulation or altering graphical Command Center controls.

### Incident and recovery displays

The terminal status line and browser incident chips identify concurrent incidents individually. Compact payment details place the opened record's queue status next to its ID, leaving room for incident labels and the other queue deadline. In the terminal and browser ASCII view, press **A** to inspect active incidents and recovery options in the paused Audit Log. The incident and recovery sections appear above recent log entries and use current engine state even after a new notice arrives. The graphical browser HUD exposes service impacts under **Incident details** and shares the engine-supplied recovery costs and availability. Idle backup has a separate label from available free and paid backup. When a focused recovery button in the incident banner becomes unavailable, browser focus moves to Incident details, another available recovery action, or the shift pause button. Unavailable recovery actions in **More** leave the drawer open. A breaker holds buffered deadlines while it isolates a lane, and backup can still be activated during the hold. Both editions show the audit award alongside other incident resolutions when they occur together. Both direct players to check UNKNOWN or reconcile MISMATCH before retrying. Operations notices tell players to open the payment before using **C**.

### Shift debrief

After an Arcade or Career shift ends at the time limit or loses integrity, select **Shift debrief** on the browser results or press **D** in the terminal or Classic ASCII view. Use **Up/Down** or the browser page buttons to navigate and **Escape** to return to results. The shift review is read-only and has no effect on grades, scores or records.

Both editions keep the latest **80** confirmed events in memory and show the number of earlier events omitted. The review starts with the oldest retained event, shows elapsed shift time to a tenth of a second, and preserves engine order for events on the same tick. Dispatch, acknowledgement timeout, and confirmed settlement are separate events. Incidents are marked as started, extended when their active window lengthens, or ended. When backup releases a breaker on the same lane, the review lists the release just before backup activation at the same timestamp. The review is available from the current shift's results. In the native terminal, the current page is preserved while the resize warning is on screen. In the browser's Classic ASCII view, debrief lines wrap to the panel width.

### Deterministic simulation & smooth rendering

The game uses a 10 Hz deterministic, single-threaded engine (`TICKS = 10`). Arrival RNG, event RNG, and per-payment outcome RNG remain separate so deterministic daily sequences stay independent of routing decisions. In the browser, visual motion (packet transit along SVG paths and SLA bars) is smoothly interpolated via `requestAnimationFrame` between 10 Hz engine ticks without altering simulation decisions, simulating expiry between frames, or leaking hidden `outcome_settled` / `unknown` flags. Virtual time pauses for shops, help, audit, resizing, player pause, and hidden browser tabs.

In the browser, Tab moves between controls and into the selected queue row. Up and Down move through payments, Enter or Space opens details, and Escape returns to the row. Screen changes move focus to the new screen and returning from an overlay restores its opener when available. On short viewports, including those at high browser zoom, the action dock scrolls with the page.

Changing the system's reduced-motion preference takes effect during a shift. Reduced motion hides moving packets, stops decorative effects, and updates SLA bars at engine ticks. Text still identifies payments in transit, operational states, held deadlines, and critical deadlines marked with `!`. Live announcements cover confirmed events and state changes, while countdowns update silently.

## Modules

- `engine.py`: authoritative simulation, `PLAYABLE_MODES`/`HISTORICAL_MODES`/`MENU_ENTRIES`, payments, queues, flights, multi-incident/cascade engine, circuit breaker, DLQ, liquidity, reconciliation, deadline/hold metrics, actionable error tips, objectives, shift report, Operations ruleset pacing/recovery safeguards, and confirmed event stream.
- `demo.py`: deterministic 900-tick `DemoSession` showcase controller shared by terminal (`--showcase` / menu 4) and browser, with disposable simulations, scripted action assertions, pause/restart/error handling, and real sample report.
- `payment_details.py`: deterministic fictional identity generation, shift-scoped bounded record store, evidence formatting, status/action projection, and audit payment listing.
- `tutorial.py`: shared, isolated 5-step guided first-shift exercise and 4-step Operations investigation practice.
- `browser.py`: nonblocking browser adapter exposing schema v2 structured JSON state/events, `act_on_payment` race guard, tutorial view, and ANSI lines.
- `terminal.py`: POSIX cbreak/select or Windows console + nonblocking msvcrt, UTF-8 capability detection, ANSI-safe cell clipping, alternate-screen rendering and teardown.
- `ui.py`: compact 78×25 and enhanced 100×30+/120×35+ terminal screens, tutorial screen, and palettes (`classic`, `navy`, `matrix`, `amber`, `ice`); text remains meaningful without color.
- `storage.py`: validated local profile, atomic file replacement, v0.1 score migration, achievements, optional `display_mode` and `tutorial_v1_seen` preferences.
- `__main__.py`: CLI (`--display`, `--theme`, `--no-color`, etc.), virtual clock, keyboard state, tutorial/menu overlays, demo, daily seeds.
- `web/`: Payment Rush 2.1 responsive browser command center (`index.html`, `style.css`, `app.js`, optimized `cover.webp` + `cover.png`).
- `scripts/`: portable zipapp, static web bundler with asset hashing, and native archive/checksum builders.
- `tests/`: engine, browser adapter, v2.1 contract/layout/tutorial suite (`test_v21.py`), packaging, POSIX PTY smoke, and Chromium Playwright verification (`browser_smoke.cjs`).

## Simplifications

Risk is a plainly marked fictional flag, repeated references are explicitly identified, liquidity is a virtual percentage pool, and credits are not money. No real fraud model, balances, ledger, AML decision, bank connectivity, Kafka client, or operational security control exists. In the browser edition, each player's validated profile and recent shift history (up to 50 finished runs) persist locally in `localStorage` with a pause-saving toggle and a two-click clear control. Google Analytics 4 (`G-KRE1CCJ53E`) records page visits and `game_started` (`game_mode`, `difficulty`) events. There are no game servers, accounts, or score uploads, and the standalone terminal edition remains offline with zero analytics.

The browser reports failed storage operations while keeping progress in memory. It retries saving at most twice automatically, then offers **Retry storage**, which saves the current profile revision. Pausing stops profile writes in the current tab immediately, and a failed preference write is reported in the toolbar. Clearing data resets the in-memory profile only after browser storage confirms deletion.

**Personal Performance** appears in graphical browser Records and on the terminal and browser ASCII records screens (`L`, then `P`, and Up/Down for additional pages). Arcade shifts are grouped by difficulty and ruleset. Career shifts are also separated by mission. Each group shows its shift count, mean shift accuracy and availability, best combo and grade, and the score difference from its oldest to its newest retained shift. Partial histories show how many values are known for each metric. Score change requires two shifts with known endpoint scores, including zero. Previously saved defaults are indistinguishable from actual values. Retired modes remain in history and count toward the shared 50-shift limit. Graphical Records scrolls natively, and ASCII paging returns the pane to the heading. Browser summaries include shifts played while saving is paused and reset when saved data is cleared successfully.

For the offline mobile dashboard regression, build the site and run the test with a local Playwright Chromium installation and the pinned Pyodide 0.27.7 files.

```sh
python scripts/build_web.py
python -m unittest discover -s tests -p test_ai_browser_storage.py -v
PYTHONPATH=. python tests/test_ai_browser_storage.py --web-dir dist/web --pyodide-dir path/to/pyodide BrowserStorageTests.test_packaged_dashboard_matches_terminal_on_mobile
```
