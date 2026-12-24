# Payment Rush

**Keep the bank alive. Every payment counts.**

A fast, original terminal arcade game inspired by payment operations. Route fictional transfers, race deadlines, resolve API timeouts, fail over services, and spend virtual credits on infrastructure. No banking knowledge required.

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

```text
 PAYMENT RUSH   INCIDENT COMMANDER   STAGE 4/8   TIME LEFT 00:49
 SCORE 004250  COMBO x14   ACCURACY 100.0%    INTEGRITY [#####]
 CREDITS   804  QUEUE  3/8   FLIGHT 0   AVG  0.0s  LIQ 100%  DLQ 0
 NETWORK    MOBILE / WEB / ATM / API -> PAYMENT HUB
 [HUB] ............... > INSTANT  [OPEN    ]
 [HUB] ............... > STANDARD [DOWN    ]
 [HUB] ............... > REVIEW   [OPEN    ]
 INCOMING PAYMENTS / Settlement unconfirmed (C Check status)
    REF     SRC  AMOUNT(CR)  PRIORITY RSK RPT STATE      SLA
 >  000045  API   2,400.00  URGENT  -   -   UNKNOWN   !  3s
    000046  MOB     120.00  REGULAR YES -   NEW         12s
    000047  WEB     501.10  REGULAR -   YES NEW          7s
 Showing 1-3 of 3   Approved 18 | Review 4 | Reject 3
 INCIDENT: STANDARD down | 4s | F Backup 35 CR | B Breaker
 #000043 settled via INSTANT (+145 pts)
----------------------------------------------------------------------------
 GAMEPLAY                              MENU
 [1] Instant                           [C] Check status
 [2] Standard                          [R] Retry payment
 [3] Review                            [F] Gateway backup
 [4] Reject                            [U] Infrastructure shop
 Repeat 4 > Risk 3 > Urgent 1 > Else 2 [A] Audit log
 [UP/DOWN] or [W/S] Select             [P] Pause
 [B] Breaker  [E] DLQ  [V] Liquidity   [?] Help
                                       [Q] End shift / results
```

Actual compact 78×25 terminal capture during a gateway outage and critical `UNKNOWN` deadline; larger terminals (≥ 100×30) automatically upgrade to the Enhanced layout with 6-cell deadline bars (`[##----] !  3s`), full policy strip, and up to 10 visible queue rows at 120×35.

## Play now

| Play online | Play in terminal |
|---|---|
| [Open browser game](https://denis-malendra.github.io/payment-rush/#online) | [PowerShell launcher](https://denis-malendra.github.io/payment-rush/#terminal) or [GitHub Releases](https://github.com/denis-malendra/payment-rush/releases) |
| Payment Rush 2.4 Command Center: Three playable modes (Arcade, Career, Sandbox) plus one-click 90-second Watch Demo, Payment Details & Operations ruleset, guided practice, responsive desktop/tablet/mobile command center, live SVG network, SLA bars, audio, and Classic ASCII toggle. | Original standalone Python terminal game with Watch Demo (`--showcase`), Auto / Classic / Enhanced display modes, single-screen Payment Details, Operations ruleset (`--ruleset operations`), and ASCII/no-color fallback. |

The browser and PowerShell links become available after GitHub Pages is enabled and deployed. Online play runs the **same Python simulation** via Pyodide in the browser, with three playable modes (Arcade, Career, Sandbox), a one-click 90-second Watch Demo, and local per-browser records, run history (last 50 finished shifts), achievements, theme, and career progress saved via `localStorage` on your device. There is no game server, login, or score upload. The web page includes Google Analytics 4 (`G-KRE1CCJ53E`) to measure basic page visits and playable `game_started` events (`game_mode` and `difficulty`; Watch Demo does not emit game-start events or save data). You can pause local browser saving or clear all saved browser data anytime from the toolbar or Records & History screen. The browser fetches the game and pinned Python runtime assets (the runtime from jsDelivr) and may cache these like any website.

The PowerShell launcher downloads the same portable game and verifies its SHA-256 against the deployed checksum before running it. It cleans up the temporary package afterward; the original terminal game still retains its usual local profile. No remote scripts are piped into PowerShell.

### Local / terminal play

**From source:** Python 3.10+; no gameplay dependencies; no internet after download.

```sh
git clone https://github.com/denis-malendra/payment-rush.git
cd payment-rush
python -m payment_rush
```

On Windows use `py -3 -m payment_rush` if you have the Python launcher. On macOS/Linux use `python3 -m payment_rush` if `python` is unavailable.

Optional Python package installation:

```sh
python -m pip install .
payment-rush
```

**Portable download:** after a successful release, run `python payment-rush.pyz` (or `py -3 payment-rush.pyz`).

**Native executables:** when CI has published a release, see [Releases](https://github.com/denis-malendra/payment-rush/releases). Select the archive matching your OS and CPU.

| OS | Asset suffix | Run after extraction |
|---|---|---|
| Windows x64 | `windows-x64.zip` | `.\payment-rush.exe` |
| macOS Intel | `macos-intel.tar.gz` | `./payment-rush` |
| macOS Apple Silicon | `macos-arm64.tar.gz` | `./payment-rush` |
| Linux x64 | `linux-x64.tar.gz` | `./payment-rush` |
| Linux ARM64 | `linux-arm64.tar.gz` | `./payment-rush` |

The CI workflow creates these assets and SHA-256 files after tests. The packaged builds are not code-signed or notarized. If your OS blocks a binary, use the Python source or portable version instead of bypassing protection. Verify SHA-256 against the matching published file (e.g. `Get-FileHash .\asset.zip -Algorithm SHA256` in PowerShell, `shasum -a 256 asset.tar.gz` on macOS, or `sha256sum asset.tar.gz` on Linux).

Requires a modern ANSI-capable interactive terminal of at least **78 columns × 25 rows**. PowerShell ISE and redirected output are not supported. An undersized screen pauses the simulation and restores your previous pause state when resized back.

### Terminal display modes and fallbacks

From the main menu, press **V** (or pass `--display auto|classic|enhanced`) to choose a layout:

- **Auto (default)**: uses the **Enhanced** layout with box borders, 6-cell deadline bars (`[##----]`), and 6–10 visible queue rows on interactive UTF-8 terminals of at least **100×30** (and up to 10 rows + feedback history at **120×35**); automatically uses **Compact ASCII** below 100×30 or on non-UTF-8 consoles.
- **Classic**: always uses the compact 78×25 ASCII layout even on large UTF-8 terminals.
- **Enhanced**: enables the wide layout at ≥ 100×30 and safely falls back to ASCII borders when UTF-8 box drawing is unsupported, or to Compact below 100×30.

Color capability is kept separate from Unicode: `--no-color` and `NO_COLOR` render cleanly using `>`, `!`, `HELD`, text labels, and ASCII bars without escape sequences. In the browser edition, the **ASCII View** toolbar switch remains independent of terminal display settings.

## Payment details & Operations ruleset (2.2 / 2.3 / 2.4)

- **Single-screen payment details (all live modes, default Standard play)**: Press **Enter** (or click/tap a queue row or press **Space** on a focused browser row) to open any queued payment without pausing, routing, or changing deadlines. In both native terminals and browser ASCII view, transaction fields, processing state, side-by-side sender/beneficiary parties, screening findings, prior matching instructions, and recent timestamped lifecycle history (`+MM:SS.t`, newest first) appear together on one screen across **Compact** (`78×25`), **Full** (`100×30`), **Extended** (`120×35`), and live **Split** (`140×40+`, with queue & network beside the table) layouts. Use **Up/Down** or **W/S** to switch adjacent queued payments without wrapping, **Left/Right** in terminal/ASCII to scroll history while keeping the table fixed, **`.`** to toggle full-text view when unusually long descriptive text overflows (`~`), and **Esc** to return. Opened records stay visible through dispatch, status checks, expiry, and completion.
- **Audit → Payments tab (`A`)**: Switch between the global Audit Log and the read-only current-shift **Payments** list (newest activity first) to inspect payment timelines without altering live state.
- **Operations ruleset (opt-in for Arcade)**: Press **O** on the Arcade menu (or pass `--ruleset operations`) to play with investigation rules. The queue hides explicit routing flags and shows ID, source, amount, attention, and SLA only; payments must be opened before `1–4`, `C`, or `R` can act. Operations uses dedicated pacing (Easy 65/350, Normal 50/250, Hard 35/180 ticks), exact repeat copying, recovery safeguards that prevent blind resends after DLQ recovery, separate personal best scores by difficulty, tagged shift history, and an untimed **Operations practice (`I`)** exercise. Operations shifts are excluded from Career unlocks and existing achievements in this release.

## Guided first shift ("Learn to play")

New to Payment Rush? Choose **Learn to play (`G`)** alongside **Start shift (`Enter`)** on the main menu (or replay it anytime from the menu or Operations Guide). The guided first shift is a fixed, unscored 5-step exercise shared by both terminal and browser:

1. Regular payment (`#0101`) → `2 Standard`
2. Urgent payment (`#0102`) → `1 Instant`
3. Risk + Urgent (`#0103`) → `3 Review` (Risk outranks Urgent)
4. Repeat + Risk (`#0101`, new request ID) → `4 Reject` (Repeat overrides every flag)
5. Gateway outage (`#0105`, Standard DOWN, 100 CR) → `F Backup` (65 CR left) then `2 Standard`

Practice runs in isolated state with no timer, no score, and no effect on career progress, records, or daily seeds. When local saving is enabled, completing or skipping records only an optional `tutorial_v1_seen` flag.

## How to play in one minute

Select a mode and press Enter. Arrow keys or W/S select the payment; apply the **first matching rule**:

| Key | Action | Rule |
|---|---|---|
| 4 | Reject | Repeated reference overrides every other flag |
| 3 | Review | Risk alert |
| 1 | Instant | Urgent payment |
| 2 | Standard | Regular payment |

A correct action sends a payment through an animated processing lane. The payment must complete before its SLA expires. Review and reject are scored as correct disposition but do not count as settled value.

| Key | Meaning |
|---|---|
| Enter / Space | Open details for the selected payment (click/tap row in browser; Esc closes) |
| Left / Right | Scroll Payment Details history newer / older in terminal & ASCII (switches Audit tabs outside details) |
| . | Toggle full-text overflow view inside terminal & ASCII Payment Details when `~` overflow is present |
| C | Check an UNKNOWN payment or reconcile a ledger MISMATCH |
| R | Retry only a confirmed NOT SETTLED payment |
| F | Activate backup for a failed gateway |
| B | Trip a free circuit breaker to isolate a degraded lane and hold buffered SLAs |
| E | Recover a failed/expired payment from the Dead-Letter Queue (DLQ) |
| V | Rebalance virtual settlement liquidity back to 100% (25 credits) |
| U | Shop (pauses the simulation) |
| A | Recent audit log & live operational KPIs (pauses the simulation) |
| P | Pause/resume |
| ? | In-shift guide |
| M | Toggle synthesized sound effects (browser edition) |
| Q | End a shift early and show unsaved results; exit from menu/results |

**Never retry an UNKNOWN payment.** Once its status check finishes, a settled payment completes without a repeat submission; an unsettled payment moves to RETRY and uses the same reference. This simplified game mechanic teaches the idea of idempotency, not a real payment retry policy.

## Game modes and Watch Demo

| Key | Option | Goal |
|---|---|---|
| 1 | Arcade | Route payments and handle incidents in 90 seconds |
| 2 | Career | Complete eight 60-second missions from Junior Operator to CTO |
| 3 | Sandbox | Practice without a time limit or integrity loss; scores are not saved |
| 4 | Watch Demo | Watch a deterministic 90-second automated shift with captions (no input required, no progress saved) |

Arcade and Career display a decreasing MM:SS countdown. Sandbox remains endless and displays elapsed time. The clock stops while paused or in the shop, audit log, or guide. Every completed or manually ended shift displays a score table; demos and Sandbox never save records, and Q abandons a shift without saving.

In Watch Demo, press **P** or **Space** to pause/resume, **R** to restart, **Enter** to start a fresh Arcade shift with your pre-demo settings, **2** on completion to start your selected Career mission, or **Esc / Q** to return to the menu.

In Career, use **J/K** (or the Previous/Next arrows on the Career card) to choose an unlocked mission. Press **D** to cycle difficulty and **O** on Arcade to switch between Standard play and Operations. Press **T** to switch palette (Classic, Navy, Matrix, Amber, Ice) and **V** in the terminal menu to cycle Display mode (Auto, Classic, Enhanced). Press **G** for Learn to play, **I** for Operations practice, **A** for achievements, or **L** for personal records.

Survival, standalone Incident Commander, and Daily Challenge are retired from new play (Career mission 6 remains Incident Commander). Previous records and history from retired modes remain readable under **Legacy** in Records, and earned Survivor and Daily Operator badges appear separately under **Legacy achievements**. Active achievements remain 10 total, replacing Survivor and Daily Operator with **Crisis Manager** (win a shift in which at least three incidents end) and **Reliable Operator** (win five Standard Arcade shifts).

### Career progression

1. Junior Operator — regular and urgent payments.
2. Payment Specialist — faster traffic and decision rules.
3. Fraud Analyst — reject repeat references and review suspicious flags.
4. Integration Engineer — API timeouts and unknown outcomes.
5. System Analyst — message broker consumer lag and transaction surges.
6. Incident Commander — gateway/database failures, failover and circuit breakers.
7. Payment Architect — settlement liquidity, ledger reconciliation, clean audits and upgrade strategy.
8. CTO — multi-incident boss wave (surge + consumer lag + gateway outage + API timeouts) at peak load.

Every mode tracks live **Mission Objectives** (accuracy, average latency, and service availability targets) and concludes with an **End-of-Shift Operational Report** grading operational decisions alongside the scoreboard table.

### Upgrades and scoring

Successful dispositions give 100 points, a remaining-SLA bonus, a combo bonus and 24 virtual credits. An error/expired/overflowed payment loses 35 points (floored at zero), one integrity point, and the combo. The Sandbox preserves integrity; it still displays mistakes.

Credits purchase two tiers of processing speed, queue size or observability, and one backup tier. A failover costs 35 credits unless backup capacity is purchased. Clean audit incidents award a bonus. Unresolved payments at a timed shift's finish are displayed separately, not silently counted as successful. This is intentionally a forgiving arcade boundary.

### Incidents

| Event | Simulation |
|---|---|
| Gateway / review datastore failure | One lane is down; F activates backup, B trips a free circuit breaker |
| API acknowledgement loss | C checks status, R retries only if confirmed safe |
| Traffic surge | Faster arrival intervals (can cascade into liquidity strain) |
| Consumer lag | Broker backlog slows standard processing (can cascade into API timeouts) |
| Settlement liquidity constraint | Faster liquidity drain and slower standard processing; V rebalances capacity |
| Ledger reconciliation drift | Payments surface as MISMATCH; C reconciles without double settlement |
| Audit wave | Bonus for no errors or misses during the audit |
| Cascading incidents & Boss wave | Unmitigated outages trigger dependent failures; Stage 8 CTO combines multiple simultaneous incidents |

Actions are simulated locally. No real credentials, payment data, banking connections, or money are involved.

## CLI and custom challenges

```sh
python -m payment_rush --showcase
python -m payment_rush --mode arcade --ruleset operations
python -m payment_rush --mode career --stage 6 --difficulty hard
python -m payment_rush --demo --seed 42
python -m payment_rush --headless-demo --mode career --stage 8 --seed 42
python -m payment_rush --headless-demo --ruleset operations --seed 42
python -m payment_rush --theme navy --display enhanced
python -m payment_rush --no-color
python -m payment_rush --mode sandbox --scenario scenarios/incident-drill.json
python -m payment_rush --version
```

Two autoplay options are available:
- `--showcase`: launches the curated 90-second **Watch Demo** directly (the same deterministic showcase as menu option 4; cannot be combined with explicit game setup flags, `--demo`, or `--headless-demo`, while allowing `--theme`, `--display`, and `--no-color`).
- `--demo`: visual autoplay for any retained playable mode (`arcade`, `career`, `sandbox`) with optional `--seed`, `--stage`, `--difficulty`, `--ruleset`, or `--scenario`; does not record scores.
- `--headless-demo`: fast non-interactive JSON smoke run for retained playable modes; Sandbox previews stop after 90 virtual seconds. `--seed` repeats the deterministic sequence. Arrival/event RNGs are separate from payment status outcomes. Decisions still change the state of a run.

Passing a retired `--mode` value (`survival`, `incident`, `daily`) exits with code `2` and lists the three supported playable modes (`arcade`, `career`, `sandbox`).

Custom scenario JSON (Sandbox only):

```json
{"interval_ticks": 18, "incidents": true, "events": ["timeout", "gateway"]}
```

Ten ticks = one second; interval must be 8–100. Valid events: gateway, timeout, surge, lag, database, liquidity, audit, reconcile. Sample files are in `scenarios/` (including `scenarios/cto-boss.json`).

## Profile and privacy

Records, career progress, achievements and selected theme are saved locally in `profile.json`. v0.1 scores migrate automatically into the new Arcade records. Set `PAYMENT_RUSH_DATA_DIR` to choose another folder. Default: Windows `%LOCALAPPDATA%/payment-rush`; macOS/Linux `$XDG_DATA_HOME/payment-rush` or `~/.local/share/payment-rush`.

The standalone terminal edition needs no online service, network calls, account or analytics. The browser edition needs internet to initially load its static assets, uses Google Analytics 4 (`G-KRE1CCJ53E`) for basic page visit and `game_started` (`game_mode`, `difficulty`) metrics, and saves each player's validated profile and shift history locally in their own browser (`localStorage`), with a toolbar toggle to pause saving and a Clear Saved Data button in Records & History. No accounts, game servers, or score uploads are used. Online leaderboard and multiplayer are not included.

## Browser development and deployment

The website is built from the same package as the terminal edition:

```sh
python scripts/build_web.py
python -m http.server 8000 --directory dist/web
```

Open http://localhost:8000. Pyodide is loaded only when opening Play Online.

Only the repository owner promotes tested changes by manually merging a PR from `main-dev` into `main`. With GitHub Actions enabled for Pages, this triggers **Build and deploy browser game**. The default project URL is https://denis-malendra.github.io/payment-rush/. The workflow tests the Python game, builds the browser assets and portable archive, and deploys a static Pages artifact.

## Development

Use `main-dev` for development. GitHub defaults to `main`, which is reserved for production. Branch from the latest `main-dev` and explicitly target it when opening a PR. See [Contributing](CONTRIBUTING.md) for commands and [the release checklist](docs/RELEASE_CHECKLIST.md) for owner promotion.

```sh
python -m unittest discover -s tests -v
python scripts/build_portable.py
python dist/payment-rush.pyz --headless-demo --seed 42

# Native executable on the current operating system:
python -m pip install -r requirements-build.txt
python -m PyInstaller --clean --noconfirm --onefile --name payment-rush run_game.py
```

The Python source is dependency-free at runtime. PyInstaller is only a build dependency.

- [Game architecture and design](docs/DESIGN.md)
- [Release and acceptance checklist](docs/RELEASE_CHECKLIST.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

MIT licensed. The project is entertainment inspired by banking/IT concepts, not financial software or professional training.
