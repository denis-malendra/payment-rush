# Release checklist

## Local validation

- [ ] Source tests pass on Python 3.10, 3.12 and 3.13 (CI).
- [ ] Source and frozen executable --version and --headless-demo succeed (CI).
- [ ] Verify all five native archives and portable zipapp against SHA-256 (CI release gate).
- [ ] Verify source launch and manual interactive controls on Windows Terminal, PowerShell and CMD.
- [ ] Verify source launch and packaged control behavior on macOS Terminal (Intel / Apple Silicon as applicable).
- [ ] Verify Linux terminal on x64 and ARM64 where available.
- [ ] At 78x25: start Arcade, route a transaction, pause and wait, resume, open shop, buy upgrade, open audit, resize smaller, restore size, quit, and confirm the prompt/cursor is restored.
- [ ] Try Incident Commander & Career Stage 8 (CTO Boss Wave): gateway down -> failover (`F`) or circuit breaker (`B`), API UNKNOWN -> check (`C`) -> no duplicate, ledger MISMATCH -> reconcile (`C`), DLQ recovery (`E`), liquidity rebalance (`V`); observe SLA expiry and end-of-shift operational report.
- [ ] Browser edition (`dist/web` + Playwright `tests/browser_smoke.cjs`): verify WebP cover loads, Command Center SVG topology & smooth packet animations, SLA bars, muteable Web Audio SFX, Classic ASCII toggle, desktop & mobile (390×844) gameplay with zero horizontal scroll, reduced-motion support, hidden-tab pause, and local browser run history persistence across reload (`localStorage`) plus pause-saving toggle and Clear Saved Data reset.
- [ ] Complete Career mission 1, reopen process, verify next mission, local best, theme and achievements persist.
- [ ] Daily fixed normal difficulty and same UTC-day seed; sandbox/demo do not record scores.
- [ ] Review docs/README and confirm archive names/permissions.
- [ ] Confirm package unsigned/not notarized status is understood. No security bypass required.

## Public release

1. Commit the v1 source to a release branch and review via PR.
2. Wait for Tests/package workflow to be green; complete manual interactive checklist.
3. Merge to main and verify main is up to date.
4. Tag the exact version, e.g.:

```sh
git tag -a v1.0.0 -m "Payment Rush 1.0.0"
git push origin v1.0.0
```

The tag starts CI again. Publishing is gated on successful source tests, native build/smoke tests and checksums, and uses the repository's GitHub Actions token. The publish job checks tag/version equality and creates the GitHub release containing the tested archives, checksum files, portable zipapp and changelog. If the workflow fails, fix the failure before creating a new version/tag. Do not silently overwrite an existing public version.

At development handoff, Linux source and PTY tests plus portable zipapp smoke are locally verified. Native packaging and Windows/macOS manual checks are pending until the workflow and tester run.
