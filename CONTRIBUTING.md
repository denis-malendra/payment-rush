# Contributing to Payment Rush

Bug reports, balance feedback, scenario JSON, accessibility improvements and new arcade mechanics are welcome.

1. Fork the repo and create a feature branch.
2. Run `python -m unittest discover -s tests -v`.
3. Include tests for gameplay rule changes and verify a minimum 78x25 terminal.
4. Open a PR describing the problem, the player-facing result, and your test environment.

Keep runtime dependencies minimal. Never use real banking data, credentials, personal information, internal bank rules, real integration endpoints or proprietary assets. New rules must be generic, fictional and understandable to casual players. No hidden telemetry or external network access.

For technical security issues use GitHub's private security reporting if enabled; do not post secrets publicly.

By contributing you agree to the repository's MIT license.
