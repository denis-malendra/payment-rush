# Payment Rush

A real-time banking arcade game for your terminal. Route fictional payments, survive service incidents, and keep the system running for a 90-second shift.

No banking credentials, APIs, real money, telemetry or network access are used.

## Quick start

Requires Python 3.10+ and an interactive terminal at least **78 columns by 25 rows**. No third-party packages are needed for gameplay.

```sh
git clone https://github.com/denis-malendra/payment-rush.git
cd payment-rush
python -m payment_rush
```

On macOS/Linux, use `python3` if `python` is unavailable. On Windows, `py -3 -m payment_rush` also works if the Python launcher is installed.

Optional installation into your Python environment:

```sh
python -m pip install .
payment-rush
```

The planned standalone packages are built by GitHub Actions for Windows, macOS and Linux. Once a build succeeds, download the corresponding executable from the workflow's artifacts and extract it before running. Only execute binaries you trust. No Python installation is needed for a successfully frozen executable.

## How to play

Every payment has a reference, amount in fictional credits (CR), priority, risk flag, repeated-reference flag and deadline.

The rule order matters:

| Key | Route | Rule |
|---|---|---|
| 4 | Reject | Repeated reference (even if urgent or risky) |
| 3 | Review | Risk alert |
| 1 | Instant | Urgent payment |
| 2 | Standard | Everything else |

Select a difficulty using 1–3 from the menu and press Enter to begin.

- **Up / Down**, **W / S** — select a payment in the queue.
- **1–4** — send it to the correct channel.
- **P** — pause/resume.
- **Q** — abandon the active shift and return to menu; quit from menu/results.
- **R** — retry from results.

Correct routing earns 100 points plus speed and combo bonuses. An incorrect route, expired payment or overflow costs one integrity point and 25 score points (minimum zero); it resets your combo. Each processing channel has a brief cooldown. Incidents temporarily take channels offline: switch to another transaction and wait for recovery.

Four difficulty stages run during the shift; arrival frequency increases and deadlines tighten. Exhaust integrity and the shift ends early. Reach 90 seconds with integrity remaining to complete the shift. Remaining queue items at shift end are not counted as errors. Completed and failed shifts record local best scores by difficulty; abandoned shifts do not.

## CLI options

```sh
python -m payment_rush --difficulty hard
python -m payment_rush --seed 42
python -m payment_rush --no-color
python -m payment_rush --version
```

The game requires modern ANSI-capable terminals. Windows Terminal (PowerShell or CMD), Terminal.app on macOS and standard Linux terminals are intended targets. PowerShell ISE and redirected output are not supported. The simulation pauses automatically if the terminal is resized below the minimum.

Best scores are stored under the local application data directory on Windows or `$XDG_DATA_HOME/payment-rush/scores.json` (default `~/.local/share/payment-rush/scores.json`) on macOS/Linux. Override the directory with `PAYMENT_RUSH_DATA_DIR`.

## Development

```sh
python -m unittest discover -s tests -v
```

- `engine.py`: deterministic simulation, routing, incidents and scoring.
- `terminal.py`: cross-platform keyboard input, resizing and ANSI output.
- `ui.py`: menus, dashboard and results.
- `storage.py`: local best scores.

This is an original game inspired by payment-processing concepts, not a financial system, a real payment processor or a compliance training product. Rules are intentionally simplified for entertainment.

## Roadmap

- [x] Offline single-player gameplay
- [x] Three difficulty levels, four escalating shift stages
- [x] Local high scores and no-color mode
- [x] Deterministic seeds and automated tests
- [ ] Validate standalone builds across all three operating systems
- [ ] Daily challenges and more event types
- [ ] Optional online leaderboard

Licensed under MIT.
