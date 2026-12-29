# Changelog

## Unreleased — Payment Rush 2.4 (Game Modes, Watch Demo & Single-Screen Details)

- Expand reviewed AI application edits, require test coverage and retry failed development checks on fresh runners.
- Derive missing AI ticket sizing and explain skipped or oversized work before pickup.
- Repair GitHub Projects queries for AI selection and QA on the personal board.
- Propose a separate production PR for owner review after automatic AI QA and CI pass.
- Check enabled project workflows weekly and show the actual card order on mismatch.
- Keep payment evidence clear of routing controls on small screens and restore the queue on return (#14).
- Check Status rows and Priority columns in the weekly backlog audit. Separate AI test setup, regression and browser failures in Actions.
- Isolate automatic rework tests, report blocked publication and audit backlog configuration weekly.
> Choose Arcade, Career or Sandbox, or watch a 90-second automated shift. Your Career progress and previous records carry over. Earned Survivor and Daily Operator badges appear under Legacy achievements.

### Game Modes, Career Navigation & Legacy Compatibility
- Focused the menu under **GAME MODES** on three playable modes (**1 Arcade**, **2 Career**, **3 Sandbox**) and one viewing option (**4 Watch Demo**), retiring Survival, standalone Incident Commander, and Daily Challenge from new play while keeping incident simulation, Career mission 6 (Incident Commander), Operations ruleset, guided tutorial (`G`), Operations practice (`I`), and both browser presentations.
- Placed Career mission selection directly on the Career card with Previous/Next buttons outside the card's main button (`K`/`J` semantics, selecting Career without starting, clamped to `1..career_unlocked` capped at 8).
- Separated menu selection from last playable configuration so selecting or watching Demo hides irrelevant settings, ignores `D`/`O`, preserves Arcade Operations/Career/difficulty settings, and focuses Watch Demo on return; added Enter key-release guarding and focused native-button precedence.
- Replaced active `survivor` and `daily` achievements with **Crisis Manager** (win a Standard Arcade or Career shift in which at least three incidents end; tracks `stats.best_incidents_won` capped at 3) and **Reliable Operator** (win five Standard Arcade shifts; tracks `stats.arcade_wins` capped at 5).
- Added idempotent profile migration preserving earned `Survivor` and `Daily Operator` badges under **Legacy achievements** (excluded from the 10-badge active denominator) and keeping retired `survival`, `incident`, and `daily` bests, daily records, and run history read-only under **Legacy** in Records without replay.
- Added `--showcase` CLI flag to launch the curated 90-second Watch Demo directly (rejecting combinations with explicit game setup, `--demo`, or `--headless-demo`, and rejecting retired `--mode` values with exit code `2` while allowing `--theme`, `--display`, and `--no-color`).

### Deterministic 90-Second Watch Demo (`payment_rush/demo.py`)
- Added shared `DemoSession` running a deterministic 900-tick (90s at 10 Hz, seed 42) showcase on a disposable Standard Sandbox simulation plus an isolated temporary Operations investigation example excluded from report totals.
- Covered all 10 chapters: multi-channel arrivals, Urgent/Standard routing, Repeat > Risk > Urgent precedence, Operations evidence inspection, API timeout `UNKNOWN` -> `Check status` -> `RETRY` -> single safe retry, gateway outage `Circuit breaker` (`B`) + `Gateway backup` (`F`), surge/lag + Shop upgrade with real credit debit, liquidity rebalance (`V`) + reconciliation mismatch (`C`) + Audit log (`A`), overlapping incidents + DLQ recovery (`E`), and the real operational report labeled **Demo results • Not saved**.
- Added persistent `DEMO • MM:SS / 01:30 • Not saved` chrome, polite caption-only screen-reader announcements, single-target outline + `ACTIVE` marker highlights, `>= 44px` touch controls on mobile, explicit resume after hidden tab or undersized terminal pauses, safe error state (`Demo interrupted. Restart or return to the menu.`), and verified zero profile mutation or persistence across every Demo exit path.
- Added acceptance suite `tests/test_v24_modes_demo.py` (M01–B01) and updated `tests/browser_smoke.cjs`.

### Fixes
- Browser and terminal profiles now retain valid progress when history contains oversized numbers or invalid difficulty values. Only valid runs count toward the 50-entry history limit.

### Single-Screen Terminal & Browser ASCII Payment Details
- Replaced the paginated *Decision* / *Parties* / *History* terminal and browser ASCII payment detail views with a single-screen table (`ui.resolve_detail_geometry`, `ui.payment_detail_screen`, `ui.DetailScrollState`) that fits transaction fields, processing state, side-by-side sender/beneficiary parties, prior match & screening evidence, and reverse-chronological history at the minimum `78×25` terminal size.
- Added responsive single-screen detail layouts evaluated from largest to smallest: **Compact** (`78×25`, ≥3 events), **Full** (`100×30`, ≥5 events), **Extended** (`120×35`, ≥8 events with 2 extra evidence/feedback rows), and live **Split** (`140×40+`, ≥10 events with engine-ordered queue and 6-row network summary beside a `≥100`-cell detail table). Audit always uses a full-width read-only table, native `classic` display mode forces Compact ASCII with spare rows allocated to history, and non-UTF-8/no-color terminals preserve exact geometry safely.
- Replaced live and audit page counters in `payment_rush/__main__.py` and `payment_rush/browser.py` with anchored history scrolling (`Left`/`Right` newer/older, pinning the top visible event when new events arrive or the terminal resizes) and a `.` (`[.] Full text`) overflow toggle for unusually long descriptive fields marked with trailing `~`, while preserving `Record unavailable - Esc to queue` command locking and stripping raw control characters from event text.
- Added presentation-only `BrowserSession.set_ascii_viewport(cols, rows)` (defaulting to `78×25`) and dynamic browser ASCII container measurement in `web/app.js` + `web/style.css` using computed monospace cell width and line height coalesced per animation frame (via `ResizeObserver`, `visualViewport`, and font-load readiness), clamping small mobile viewports to a scrollable `78×25` grid without pausing simulation and scoping `.` and history keys strictly to ASCII details without affecting the graphical Command Center or analytics.
- Added acceptance suite `tests/test_v24_details.py` (T01–T18), updated `tests/test_v22_v23.py` (A19), and extended `tests/browser_smoke.cjs` (T17).

### Main Menu Layout & Credits
- Reorganized the terminal, browser ASCII, and browser Command Center main menu with a double-line separator and extra breathing room before a dedicated **GAME SETTINGS** section displaying control keys on the left and descriptions/values on the right (including inline `[A]` Achievements, `[T]` Theme, and `[V]` Display controls on the same row as their values, expanding cleanly on `≥ 30`-row terminals while keeping `78×25` compact compliance).
- Added a double-line separated **DISCLAIMER** section (`All payments are fictional. No connection to banking systems.`) and a **DEVELOPED BY: Denis Malendra** section across both terminal and browser menus.

---

## Unreleased — Payment Rush 2.2 & 2.3 (Payment Details & Operations)

### Payment Details & Investigation (2.2)
- Added `payment_rush/payment_details.py` providing a single Python-owned view model, versioned deterministic fictional party/bank/purpose/screening identities (SHA-256 keyed independently of gameplay RNG), shift-scoped bounded record retention (all live/in-flight/DLQ records + latest 100 closed records + any opened record + full-shift original-by-reference metadata), and timestamped (`+MM:SS.t`) lifecycle timelines (newest 20 events with omitted-events indicator).
- Added live payment inspection across all live modes without pausing, consuming credits, changing deadlines, or altering Standard simulation determinism: `Enter` opens selected payment, clicking/tapping or focused `Space` selects and opens in one action, `Up`/`Down` or `W`/`S` navigates adjacent queued records without wrapping, `Escape`/`Back` returns and restores focus and queue scroll position. Opened records remain visible through dispatch, status checks, expiry, and completion.
- Added shift token, payment ID, and eligibility revision validation on `BrowserSession.act_on_payment(key, expected_id, expected_shift, expected_revision)` (`"Payment changed. Check its current status."`), plus single-batch terminal input guards and `Left`/`Right` arrow decoding in `terminal.py`.
- Added responsive Payment Details layouts: 40% queue / 60% details desktop split at ≥ 1000 px, full-width detail sheet below 1000 px with pinned header/context/actions (≥ 44 px touch targets), and a paginated 78×25 / 100×30+ terminal & ASCII details screen (`Decision`, `Parties`, `History` newest page first).
- Added a read-only **Payments** tab under Audit (`A`) listing current-shift records newest activity first and rejecting all payment mutations.

### Operations Ruleset (2.3)
- Added the opt-in **Operations** ruleset for Arcade shifts (`O` on menu, browser ruleset toggle, CLI `--ruleset standard|operations` rejecting non-Arcade combinations).
- Suppressed routing flags and answer hints from Operations queues (showing ID, source, amount, Attention, and SLA only), ASCII views, selected summaries, audit lists, and public JSON payloads; required opening a payment (`"Open a payment with Enter first"`) before `1–4`, `C`, or `R`.
- Added exact repeat instruction copying in Operations (while consuming baseline RNG draws), Operations pacing (`easy: 65/350`, `normal: 50/250`, `hard: 35/180` ticks, 20-tick min arrival gap, 120-tick min SLA), and DLQ recovery safeguards restoring uncertain/interrupted/in-flight transfers safely (`UNKNOWN`/`MISMATCH`/`RETRY`/`NEW`) without blind resends.
- Separated Operations personal best records by difficulty (`arcade:operations:<difficulty>`), tagged run history with `ruleset` (defaulting missing legacy tags to `standard`), retained ruleset and seed on replay, and excluded Operations from Career unlocks and achievements for this release.
- Added an untimed, skippable 4-step **Operations practice (`I`)** exercise teaching rule precedence and safe timeout retry (including blocked early `R` before `C`) alongside the preserved 5-step guided tutorial (`G`).
- Added Google Analytics 4 (`G-KRE1CCJ53E`) in `web/index.html` and one-per-shift `game_started` (`game_mode`, `difficulty`, `ruleset`) event reporting in `web/app.js`, and updated web/README/design privacy disclosures (standalone terminal edition remains completely offline with zero analytics).
- Added acceptance test suite `tests/test_v22_v23.py` (A01–A22) and extended `tests/browser_smoke.cjs`.

---

## Unreleased — Payment Rush 2.1 (Visual Polish & Guided Play)

### Shared Presentation Contract & Visual Language (PR21-01)
- Unified payment selection, state hints (`NEW`, `UNKNOWN`, `MISMATCH`, `CHECK`, `RECONCILE`, `RETRY`, empty), and policy strip wording across terminal and browser without changing simulation rules, scoring, RNG, or difficulty.
- Added canonical engine deadline and breaker-hold calculation (`deadline_metrics`, `Game.is_deadline_held`, `Payment.held_ticks`) so `ceil(remaining_ticks / 10)` seconds, 60/30-tick thresholds (`4s` at 31, `! 3s` at 30), and breaker-held fill fractions freeze cleanly without drift or simulated between-frame expiry.
- Added press-to-release selection race protection (`BrowserSession.act_on_payment`) that cancels stale activations and announces `"Selection changed. Choose a payment."`, plus keyboard auto-repeat suppression on irreversible actions while keeping Arrow/`W`/`S` navigation repeat.
- Refined the dark dashboard visual tokens (`#080F1A` / `#101C2C`, cyan `#22D3EE` selection, amber `#FBBF24` focus ring, purple `#C084FC` combo milestones) and added an optional `navy` terminal palette alongside Classic, Matrix, Amber, and Ice.

### PowerShell & Terminal Layouts (PR21-02)
- Added terminal menu setting **Display Auto / Classic / Enhanced** (`V` on menu, `--display` CLI flag) with interactive UTF-8 capability detection, independent color/`NO_COLOR` handling, ANSI-safe display-cell clipping reserving the last column, and safe ASCII/compact fallbacks.
- Implemented the Enhanced 30-line layout at ≥ 100×30 (6 visible rows with 6-cell deadline bars `[##----]`, full policy strip, per-field ANSI styling with reverse-video selected reference) and up to 10 queue rows + feedback history at ≥ 120×35 while retaining the 78×25 compact budget and resize pause-state preservation.

### Browser Dashboard & Mobile Play (PR21-03, PR21-04)
- Reorganized desktop (≥ 1100px, max 1440px) into four equal headline metrics (Score, Combo, Integrity, Time), secondary operational telemetry, collapsible network topology (auto-collapsed below 800px height or 768px width with compact lane summary), reserved expandable incident banner with live free/paid/insufficient-credit backup cues, fluid queue, and a 300px status column separating **Selected**, **In transit**, and **Last event**.
- Replaced the shrunken mobile table with a single accessible queue list (`role="listbox"`) that adapts cleanly from desktop grid columns to two-line mobile cards with zero horizontal scrolling, sticky bottom action dock (`≥ 44×44px` targets, safe-area inset, unstuck at 200% zoom), landscape split layout (< 520px height), and an Escape-dismissible **More** drawer with focus restoration.

### Guided First Shift, Feedback & Resilience (PR21-05, PR21-06, PR21-07, PR21-08)
- Added the shared, isolated 5-step **Learn to play (`G`)** exercise (`payment_rush/tutorial.py`) available in both terminal and browser menus and menu-help (never forced, unscored, optional `tutorial_v1_seen` flag only when saving is enabled).
- Scoped browser event deduplication to `run_id`, separated dispatch (`"sent"`) from confirmed settlement, added 1-second purple combo milestone accents at 10/25/50 and 180ms lane arrival glows (respecting `prefers-reduced-motion`), and prioritized end-of-shift results with verified personal best and a single attributable actionable tip when applicable.
- Added truthful three-phase browser loading (`Loading Python`, `Loading game`, `Preparing menu`), single-loop safe retry recovery with a direct Terminal link, manual-selection clipboard fallback for the PowerShell SHA-256 command, and quiet screen-reader live-region announcements excluding deadline ticks.
- Added `tests/test_v21.py` and expanded `tests/browser_smoke.cjs` to cover T01–T12 across terminal layouts, deadline/breaker holds, selection races, guided tutorial, boss wave, load recovery, and 8 responsive browser viewports.

---

## Unreleased — Payment Rush 2.0

### Browser Command Center & Animations
- Redesigned browser gameplay into an interactive **Payment Operations Command Center** backed by the authoritative Python simulation engine, with a one-click **ASCII View** toggle to retain the classic terminal display.
- Live SVG network topology (`MOBILE`, `WEB`, `ATM`, `API` -> `PAYMENT HUB` -> `INSTANT`, `STANDARD`, `REVIEW`) with smoothly interpolated 60 fps payment packets decoupled from the 10 Hz simulation ticks.
- Animated Payment Lifecycle tracker (`SRC -> HUB -> LANE`), live SLA progress bars, gateway failure/isolation states, glowing backup bypass rerouting, floating score rewards (`+150`), escalating combo intensity tiers, achievement/mission unlock toasts, and optional subtle CRT monitor glow (respecting `prefers-reduced-motion`).
- Pure Web Audio API synthesized retro sound effects and optional ambient synth pulse, muteable via UI controls or `M`.
- Local per-browser **Records & Run History** (`localStorage`): automatically persists each user's recent shift history (last 50 finished runs with UTC timestamp, mode, score, accuracy, grade, and outcome), personal bests, career progress, achievements, and theme across page refreshes, with a toolbar toggle to pause saving and a two-click **Clear saved data** control (local-only; zero accounts, cookies, or uploads).
- Stable keyed DOM queue reconciliation and direct click/tap payment selection instead of rebuilding the screen every 75 ms.
- Added an optimized `cover.webp` (88% smaller than `cover.png`) served via `<picture>` with PNG fallback.

### Gameplay Mechanics (Shared Across Terminal & Browser)
- **Message Broker telemetry**: live queue utilization, backlog state, and consumer lag visibility.
- **Circuit Breaker (`B`)**: free temporary lane isolation that stops traffic to a failing service, halts cascade timers, and holds buffered SLAs.
- **Dead-Letter Queue (`E`)**: inspect and recover expired/overflowed unsettled payments with a grace SLA without risking double settlement.
- **Settlement Reconciliation (`reconcile` / `MISMATCH`)**: investigate inconsistent ledger statuses via `C` before finalizing or safely retrying.
- **Virtual Settlement Liquidity (`V`)**: regenerating settlement capacity pool with credit-based liquidity rebalancing during surges and liquidity constraints.
- **Cascading Incidents & CTO Boss Wave**: unmitigated service failures trigger dependent incidents; Career Stage 8 features a multi-incident boss wave combining traffic surge, consumer lag, gateway outage, and API timeouts.
- **Mission Objectives & End-of-Shift Operational Report**: live accuracy, latency, and availability targets with a graded operational report (`S`–`D`) and decision insights.

### Technical, Testing & CI Improvements
- Added a documented, versioned JSON state and confirmed event stream (`schema_version: 2`) in `payment_rush/browser.py` that never leaks hidden payment outcomes.
- Extended Playwright browser smoke tests (`tests/browser_smoke.cjs`) to cover both desktop and mobile (390×844) gameplay, reduced motion, Classic ASCII toggle, and zero browser storage.
- Scoped the 5-OS native PyInstaller build matrix in `.github/workflows/ci.yml` to `main`, `release/**`, tags, and manual dispatch while running fast Python/portable/web checks on feature branches.
- Removed tracked temporary `.patch` files and added `*.patch` to `.gitignore`.

---

# Payment Rush 1.0.0

- Six playable modes: Arcade, eight-mission Career, Survival, Incident Commander, daily seeded challenges, and configurable Sandbox.
- Live terminal network with animated in-flight transfers, queue selection, SLA deadlines and processing lane availability.
- Correct-disposition scoring, duplicate prevention, explicit unknown-status checking and idempotent retry, backup routing, seven incidents and four infrastructure upgrades.
- Three difficulties, four palettes, guide, audit log, personal records, local career progression and ten achievements.
- Local score migration from v0.1; no accounts or network dependency.
- Automated simulation, storage, UI, and interactive POSIX terminal coverage.
- CI builds Windows x64, Linux x64/ARM64, macOS Intel/Apple Silicon executables and a Python portable zipapp; successful tagged builds publish checksummed assets.

Native executable builds and Windows/macOS interactive acceptance must pass in the target environments before the first stable public release. The v1.0 source and portable Python package are provided for review.
