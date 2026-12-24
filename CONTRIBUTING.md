# Contributing to Payment Rush

Bug reports, balance feedback, scenario JSON, accessibility improvements and new arcade mechanics are welcome.

1. Branch from the latest upstream `main-dev`. With the project as origin, run `git fetch origin main-dev` then `git switch -c codex/issue-<number>-<short-name> FETCH_HEAD`. Fork contributors should fetch from their upstream remote.
2. Run the Python regression suite and headless smoke:
   ```sh
   python -m unittest discover -s tests -v
   python -m payment_rush --headless-demo --seed 42
   ```
3. For browser changes, build and validate the static site and Playwright smoke tests (desktop + mobile):
   ```sh
   python scripts/build_web.py
   python dist/web/payment-rush.pyz --headless-demo --seed 42
   node --check dist/web/app.js
   node tests/browser_smoke.cjs
   ```
4. Include tests for gameplay, layout, payment details, Operations, Watch Demo, or tutorial changes (`tests/test_game.py`, `tests/test_browser.py`, `tests/test_v21.py`, `tests/test_v22_v23.py`, `tests/test_v24_details.py`, `tests/test_v24_modes_demo.py`) and verify both the browser UI (desktop/tablet/mobile viewport matrix, Watch Demo, detail split/sheet, reduced motion, load recovery) and terminal/ASCII layouts (compact 78×25, full 100×30, extended 120×35, live split 140×40, `--showcase`, and single-screen payment details with history scrolling).
5. Keep generated build products (`dist/`, `release-assets/`) and temporary `.patch` files out of tracked source.
6. Open a PR explicitly targeting `main-dev` (`gh pr create --base main-dev`) describing the problem, the player-facing result, and your test environment.

Agents are authorized to merge their reviewed, passing development PRs into `main-dev` without separate owner confirmation once review threads are resolved and branch rules allow it. Only the owner manually merges a promotion PR from `main-dev` into `main`, which triggers production deployment.

Keep the Python engine authoritative and runtime dependencies minimal. For browser visual changes, use the versioned structured JSON state/event interface (`schema_version: 2`) rather than parsing ANSI strings, and never reveal hidden payment outcomes in animations. Never use real banking data, credentials, personal information, internal bank rules, real integration endpoints or proprietary assets. New rules must be generic, fictional and understandable to casual players. No hidden telemetry, cookies, browser storage persistence, or external network access without explicit approval.

For technical security issues use GitHub's private security reporting if enabled; do not post secrets publicly.

By contributing you agree to the repository's MIT license.
