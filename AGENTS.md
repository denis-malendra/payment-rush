# Payment Rush — AI contributor instructions

## 1. Product intent

Payment Rush is an original, fictional banking-operations arcade game: keep the bank alive and every payment moving. It must remain accessible to people without banking knowledge while presenting recognizable payment-system concepts.

- Retain both play options: the browser game and the original standalone terminal game.
- Browser direction: a responsive retro operations command center with readable typography, purposeful motion, clear feedback, and keyboard/touch controls.
- Prioritize player comprehension, tension, responsiveness, fairness, and replayability over decorative effects or feature count.
- This is entertainment, not financial software or professional training. Use fictional payments, virtual credits, generic systems, and original or properly licensed assets.
- When implementing something new, consider implementation approach and impact on both game modes (terminal and browser).
- When implementing something new, consider adjusting all dependencies, build scripts, CI/CD and release automation scripts and updating documentation, including `CONTRIBUTING.md`, `docs/RELEASE_CHECKLIST.md`, `CHANGELOG.md`, and others, also github documentation in `.github/` directory.

## 2. Read before changing code

- `README.md`: supported modes, controls, commands, privacy and deployment.
- `docs/DESIGN.md`: product intent, state machine, deterministic simulation and simplifications.
- `CONTRIBUTING.md`: contribution and testing rules.
- `docs/RELEASE_CHECKLIST.md`: release acceptance criteria.
- `CHANGELOG.md`: relevant player-facing changes.

Check the current branch, working tree, and relevant tests first. Do not overwrite unrelated user changes. Follow more specific repository instructions when applicable.

## 3. Architecture and responsibilities

| Path | Responsibility |
| --- | --- |
| `payment_rush/engine.py` | Authoritative simulation, payment lifecycle, virtual time, scoring, incidents, upgrades and mode rules |
| `payment_rush/browser.py` | Nonblocking browser session adapter, UI state, input and serialization |
| `payment_rush/ui.py` | ASCII-safe terminal screens and palettes |
| `payment_rush/terminal.py` | Native terminal input, rendering and teardown |
| `payment_rush/__main__.py` | CLI, orchestration, demo and mode setup |
| `payment_rush/storage.py` | Validated local profile, results, achievements and migration |
| `web/` | Static browser presentation, input and runtime integration |
| `scripts/`, `.github/workflows/` | Packaging, checksums, CI, GitHub Pages and release automation |
| `tests/` | Engine, browser adapter, packaging and terminal/browser smoke checks |

- Keep the Python engine authoritative. Do not duplicate routing, timing, scoring or settlement rules in JavaScript.
- Preserve Python 3.10+ and the dependency-free standalone game. Keep new dependencies small and justified.
- For browser visual enhancements prefer a documented, versioned structured state/event interface alongside the existing terminal frame interface. Avoid parsing rendered ANSI strings to obtain game data.
- Keep game rules independent of rendering, animation frame rate, sound, and wall-clock stalls.
- Do not silently change existing public commands, controls, score format, storage schema, or mode behavior. If a change requires migration, specify and test it.

## 4. Gameplay invariants

- New requests follow the first matching rule: repeat reference -> reject; risk flag -> review; urgent -> instant; otherwise -> standard.
- An UNKNOWN outcome cannot be blindly retried. The status check must confirm NOT SETTLED before retry is allowed. Reuse the same reference.
- A payment request can complete at most once; a settled reference cannot settle twice. Review/reject are dispositions, not settled value.
- Use authoritative integer ticks (10 Hz) and preserve deterministic seeds and independent arrival/event/outcome random streams. Render smoothly between ticks without changing simulation decisions.
- Preserve pause behavior in menus/overlays, hidden browser tabs and undersized terminals. Keep countdown/elapsed time and SLA indicators consistent with simulation time.
- Daily Challenge uses the UTC day and fixed normal difficulty. Sandbox and demos must not record scores. Respect abandoned versus completed runs, career unlocking and local/session record semantics.
- Do not rebalance difficulty, change point values, or introduce banking mechanics unless required by the task; explain and test any intentional changes.
- Use simplified, explicitly fictional banking concepts; never use real internal bank policies, endpoints, credentials, data or proprietary assets.

## 5. UI, motion and accessibility

- Preserve the original retro cover and recognizable command-center identity in the browser unless redesign is explicitly requested.
- Prefer meaningful motion: payment packets moving through lanes, new queue rows, SLA countdowns, confirmed outcomes, incident warnings and recovery feedback.
- Drive every effect from confirmed engine state/events; animation must never predict settlement or reveal hidden outcomes.
- Preserve stable payment IDs and focus; update changed elements rather than rebuilding the whole game DOM every frame. Avoid repeated notifications for the same event.
- Use CSS transitions, transforms, opacity and requestAnimationFrame where appropriate. Separate visual interpolation from the 10 Hz simulation; bound animations and clean them up on pause, exit, reset, replay or tab hiding.
- Keep important controls visible, readable and usable with keyboard, mouse and touch. Maintain focus indicators, semantic labels, sufficient contrast, and a non-color status cue. Avoid rapid flashing; respect prefers-reduced-motion; make optional sound muteable.
- Support mobile, desktop and landscape sizes without clipping essential actions or forcing horizontal scrolling. Retain the native terminal minimum of 78 columns x 25 rows and no-color behavior.
- Keep the results/records as readable tables. Avoid animation or decoration that obscures critical values, SLA, or route actions.

## 6. Privacy, security and distribution

- Do not add logins, analytics, tracking, cookies, browser persistence, upload of player data, remote game servers, or external runtime dependencies without explicit approval.
- The current web profile is memory-only and resets on refresh/close. Keep the existing pinned Pyodide asset-loading approach unless an approved change addresses compatibility and privacy.
- The standalone edition must remain playable offline after download; preserve local profile validation, atomic writes and migration.
- Never embed secrets or execute untrusted remote scripts. Preserve portable launcher SHA-256 verification, cleanup, and release guidance.
- If online features are proposed, describe threat model, data retention and score-integrity implications before implementing.

## 7. Workflow and testing

- Start each task from the latest `main-dev` in the existing isolated checkout. Check for local changes first. Run `git fetch origin main-dev` then `git switch -c codex/issue-<number>-<short-name> FETCH_HEAD`. For unnumbered work use `codex/<short-purpose>`.
- Push only your feature branch. Open a PR with `gh pr create --base main-dev` and include the issue, changes, tests and risks. GitHub defaults to production, so always specify and verify the base.
- Agents have standing owner authorization to merge their in-scope work into `main-dev` after applicable tests and CI pass and review threads are resolved, without asking again, unless asked to stop at review. Complete the merge when eligible. Check the base and head SHA with `gh pr view <number> --json baseRefName,headRefOid` and use `gh pr merge <number> --merge --match-head-commit <sha>` only for a verified development PR. Never bypass protections.
- Only the owner promotes `main-dev` to `main` manually. Never push or merge into `main`, deploy, tag or publish releases. Do not force-push or edit repository settings without explicit owner approval.
- Do not disable tests, relax invariants, or change expected results merely to make CI green.
- Run the baseline regression suite before/after changes when available:

  ```sh
  python -m unittest discover -s tests -v
  python -m payment_rush --headless-demo --seed 42
  ```

- For web changes, build and validate the same portable archive and the browser JS:

  ```sh
  python scripts/build_web.py
  python dist/web/payment-rush.pyz --headless-demo --seed 42
  node --check dist/web/app.js
  ```

  Run the Chromium Playwright smoke test (`node tests/browser_smoke.cjs`) with the Playwright version from the Pages workflow and installed Chromium. For manual checks use `python -m http.server 8000 --directory dist/web` and open http://localhost:8000.

- Add or update tests for relevant changes, especially duplicate prevention, UNKNOWN/check/retry, time chunking, SLA expiry, incidents, scoring, overlays, all modes and deterministic replay. Verify browser keyboard/touch, mobile gameplay (not only landing), hidden-tab pause, reduced motion, result tables and session-only records when relevant.
- Test Windows/macOS/Linux interactive behavior as appropriate; an automated headless demo is not proof of native interactive behavior. Report actual tests run, outcomes, and skipped checks; do not claim unverified success.
- Keep generated build products and temporary patches out of the committed source tree unless explicitly requested. Preserve build and release checksums and CI integrity.

## 8. Definition of done and reporting

1. The requested player-facing behavior is implemented, with clear acceptance criteria.
2. Relevant tests pass, and regression risk is identified. If validation cannot run, say why and give the commands.
3. Browser and terminal share consistent game rules. No regression to keyboard, touch, responsiveness, determinism, score accuracy or privacy.
4. Update affected README/design documentation and CHANGELOG for player-visible or architectural changes.
5. Explain what changed, key files, behavior before/after, testing results, design assumptions, limitations, and remaining work. Provide reproducible PowerShell commands when the owner must apply or run changes.

## Backend regression work
Test-only PRs are allowed. Preserve existing assertions and add meaningful coverage.
Read relevant application code for context. Never edit backend/main.py, security
controls, credentials, deployment or infrastructure. Only automated Linux CI tests
may use the disposable REDIS_TEST_SOCKET Unix socket (from ci_redis import socket_path in CI tests). Never connect to a Redis
host, production service or credentials. Model and QA steps have no Redis access.
Use existing game, browser, incident and tutorial tests under tests/ or new tests/test_ai_<slug>.py. No changes to automation, packaging, security or storage tests.
