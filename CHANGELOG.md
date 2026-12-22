# Changelog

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
