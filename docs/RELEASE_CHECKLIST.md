# Release checklist

## Local validation

- [ ] Source tests pass on Python 3.10, 3.12 and 3.13 (CI).
- [ ] Source and frozen executable --version and --headless-demo succeed (CI).
- [ ] Verify all five native archives and portable zipapp against SHA-256 (CI release gate).
- [ ] Verify source launch and manual interactive controls on Windows Terminal, PowerShell and CMD.
- [ ] Verify source launch and packaged control behavior on macOS Terminal (Intel / Apple Silicon as applicable).
- [ ] Verify Linux terminal on x64 and ARM64 where available.
- [ ] On physical iOS and Android devices, start a shift, open a queued payment with a tap, and route it with the on-screen controls. Switch apps mid-shift, return after several seconds, and verify the shift and payment clocks resume without catching up.
- [ ] At 78×25, 99×30, 100×29, 100×30, and 120×35 (T01/T02): verify compact/enhanced layout switching, Display Auto/Classic/Enhanced, UTF-8 vs ASCII fallback, `--no-color` / `NO_COLOR`, resize shrink/restore preserving pause state, and clean cursor/console teardown.
- [ ] Guided first shift (T08): complete all 5 tutorial steps in terminal and browser, trigger wrong-action guidance on each step, test Step 5 `B` note and `F` (`65 CR`) -> `2`, test Skip and Replay, verify disabled saving and Clear Data reset `tutorial_v1_seen`, and confirm seeded runs and daily seeds are unaffected.
- [ ] Open Training exercises from the main menu and Guide in both editions. Complete all six exercises, try an out-of-sequence action, reset mid-exercise and after completion, and exit without profile changes. On a narrow browser viewport, check keyboard focus, touch controls, and announcement of the next instruction. In the terminal, shrink below 78×25 mid-exercise, exit, and restore the window to verify it returns to the menu. Verify Daily remains retired and its legacy records survive training.
- [ ] Selection, deadlines & states (T03/T04/T05): verify duplicate-reference selection stability, press-to-release selection race cancellation (`"Selection changed. Choose a payment."`), exact deadline thresholds (61/60/31/30/1/0 ticks), breaker hold freeze/resume with zero fill drift, and hints for `NEW`, `UNKNOWN`, `CHECK`, `RETRY`, `MISMATCH`, `RECONCILE`, and empty queue.
- [ ] Try Career Stage 6 (Incident Commander) & Stage 8 (CTO Boss Wave, T09): concurrent incidents banner (+expand), paid/free/insufficient-credit backup labels, circuit breaker (`B`), API `UNKNOWN` check (`C`), ledger `MISMATCH` reconcile (`C`), DLQ recovery (`E`), liquidity rebalance (`V`), and prioritized end-of-shift results with attributable tip.
- [ ] Browser edition (`dist/web` + Playwright `tests/browser_smoke.cjs`, T06/T07/T10/T11): verify truthful loading phases + blocked-load retry recovery + clipboard fallback selection, responsive zero-overflow matrix (`1440×900`, `1280×720`, `1024×768`, `768×1024`, `767×900`, `390×844`, `320×568`, `844×390`), mobile `More` drawer Escape/focus restore, keyboard-only & 200% zoom, reduced motion, no deadline tick announcements in live regions, Classic ASCII toggle, and `localStorage` persistence + pause-saving + clear-data reset across Chromium, Firefox, desktop Safari, iOS Safari, and Android Chrome.
- [ ] Payment details & Operations (2.2 / 2.3 / 2.4, A01–A22 & T01–T18): verify golden Standard play baseline determinism with and without inspection, open by Enter/click/Space, non-wrapping adjacent navigation, shift+ID+revision stale-action rejection (`"Payment changed. Check its current status."`), Operations open-first guard and answer suppression, DLQ recovery safeguards (no blind resend), bounded 100-closed archive + 20-event window, Audit `Payments` read-only inspection, Operations separate records/history tags/replay, 4-step Operations practice, single-screen terminal & ASCII details across `78×25` (Compact), `100×30` (Full), `120×35` (Extended), and `140×40` (live Split / full-width Audit), `Left`/`Right` anchored history scrolling, `.` overflow toggle, dynamic browser ASCII resizing, and browser graphical details at `320×568`, `768×1024`, and `1440×900`.
- [ ] Operations balance gate (2.3): observe at least five first-time players completing Operations practice and two Normal shifts each (aiming for 4/5 resolving a timeout without coaching by shift two) before widening Operations to additional modes.
- [ ] Moderate a small Operations evidence-finding comparison using the layout before PR-009 and the updated layout. Give each player equivalent fictional tasks on both layouts and alternate which layout they see first. With the shift clock running, ask players to locate the prior submission and its amount, find the screening finding, and read the current status or latest history event. Give no navigation or routing hints. Compare time to the first correct answer, completion before expiry, and where players look first. Record the results by layout.
- [ ] Game modes, Legacy migration & Watch Demo (2.4, M01–B01): verify four ordered `GAME MODES` (`Arcade`, `Career`, `Sandbox`, `Watch Demo`), 5/6 ignored, retired `--mode` & conflicting `--showcase` CLI flags exiting with code 2, Career card arrows outside main button selecting Career without starting, Demo settings isolation and Watch Demo focus return, deterministic 900-tick showcase covering all 10 chapters and real report, pause/resume/hidden-tab/shrink-terminal explicit resume, fault/stall safety, zero persistence across all Demo exit paths, idempotent migration of old 10/10 profiles into 8/10 active + `Legacy achievements` + read-only `Legacy` records, `Crisis Manager` and `Reliable Operator` unlocks, and interactive `python -m payment_rush --showcase` + `python dist/payment-rush.pyz --showcase`.
- [ ] Complete Career mission 1, reopen process, verify next mission, local best, theme and achievements persist; verify Sandbox and Watch Demo never record scores.
- [ ] Review docs/README and confirm archive names/permissions.
- [ ] Confirm package unsigned/not notarized status is understood. No security bypass required.

### Cross-platform gameplay regression

Run each applicable check twice. Record the OS and architecture, browser engine and version, elapsed times, skip reasons, and failure screenshots with the release checks.

- `python -m unittest discover -s tests -p test_ai_terminal_resize_clock.py -v` checks the shared terminal game loop with a controlled clock and simulated terminal sizes. Source-test discovery runs it on every host. It checks the shift and the queued payment at tick resolution after six seconds below the minimum size, both during live play and with `P` already active. The native checks below cover OS-specific console behavior.
- `python -m unittest discover -s tests -p test_ai_cross_platform_gameplay.py -v` runs the Linux/macOS PTY check and the browser adapter smoke tests for installed Playwright engines. The PTY check covers startup, resizing during a paused shift, and cursor, screen, and terminal-mode restoration.
- `python -m unittest discover -s tests -p test_ai_windows_console_gameplay.py -v` runs the Windows source game in a disposable console and checks startup, pause across resize, resume, and cursor and console-mode restoration after quitting from the undersized warning. The release native jobs discover this check and the POSIX check where supported. Runners without a usable Windows console report a skip. Keep the manual native executable and physical-device checks above.
- The Pages smoke job provisions Chromium after Python discovery and checks startup and touch routing with the built archive. The offline check below adds controlled visibility and frame timing assertions for the shift and payment clocks. Use an existing Playwright installation and the pinned Pyodide 0.27.7 runtime assets to run it in Chromium, Firefox, and WebKit. Missing assets and browsers are reported as skips. `--artifacts` saves a failure screenshot when the browser page is available, and the diagnostic output includes the engine, failing phase and asset errors.

```sh
python tests/test_ai_portable_browser_gameplay.py -v --pyodide-dir path/to/pyodide --artifacts path/to/browser-failures
```

Repeat with `--headed` on a runner with a display to also test a real browser tab switch. The test reports when the browser fails to emit a native hidden event. Record Firefox and WebKit runs separately from the existing Chromium Pages job.

- [ ] On a browser runner with Chromium, Playwright, and local Pyodide 0.27.7 assets, run `python tests/test_ai_portable_debrief.py -v --pyodide-dir path/to/pyodide`. A passing run verifies both browser debrief layouts at 320 px, including text contrast, the omitted count, and scrolling within the Classic ASCII panel. The explicit check fails if prerequisites are missing.

- [ ] Record two provisioned offline browser runs per engine and retain the logs and any failure screenshots. Trusted CI wiring for the offline browser check and its failure artifacts is pending.
- [ ] Record macOS PTY and Windows console results from the native jobs, including any console skips.

Development verification on Linux x86_64 passed twice for the PTY and adapter suite (2.53 s and 2.62 s, including three browser skips per run) and the terminal clock regression (0.013 s and 0.012 s). Playwright browser executables and a provisioned Pyodide runtime were unavailable for local browser verification.

## Public release

1. Integrate changes through feature PRs targeting `main-dev`. Confirm development CI and browser checks pass and complete the manual checklist.
2. The owner opens a promotion PR with base `main` and head `main-dev`. Check the full diff and wait for CI on the proposed production merge.
3. The owner manually merges the promotion PR using a merge commit to retain shared history. Verify production CI and the Pages deployment on `main`. Agents must stop before production promotion.
4. For a versioned release only, the owner tags the verified production commit on `main` with its exact version, e.g.:

```sh
git tag -a v1.0.0 -m "Payment Rush 1.0.0"
git push origin v1.0.0
```

The tag starts CI again. Publishing is gated on successful source tests, native build/smoke tests and checksums, and uses the repository's GitHub Actions token. The publish job checks tag/version equality and creates the GitHub release containing the tested archives, checksum files, portable zipapp and changelog. If the workflow fails, fix the failure before creating a new version/tag. Do not silently overwrite an existing public version.

At development handoff, Linux source and PTY tests plus portable zipapp smoke are locally verified. Native packaging and Windows/macOS manual checks are pending until the workflow and tester run.
