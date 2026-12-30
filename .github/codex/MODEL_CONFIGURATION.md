# AI Developer model settings

Set optional repository variables under **Settings → Secrets and variables → Actions → Variables**. Defaults apply when a variable is absent or empty; no secrets or repository-setting changes are required.

| Variable | Default | Meaning |
| --- | --- | --- |
| AI_DEV_MODEL | gpt-6.2-sol | Existing developer model selection |
| AI_DEV_MAX_OUTPUT_TOKENS | 12000 | Initial output budget (1,000–32,000) |
| AI_DEV_RETRY_OUTPUT_TOKENS | 16000 | One token-limit escalation (at least initial; max 32,000) |
| AI_MODEL_TIMEOUT_SECONDS | 240 | Maximum socket wait per model request (30–600 seconds), clamped to remaining retry deadline |
| AI_MODEL_MAX_ATTEMPTS | 3 | Total attempts per logical model request, including the first request and token-limit retry (1–5) |
| AI_MODEL_JOB_TIMEOUT_MINUTES | 12 | Developer model jobs only (3–30, integer) |
| AI_MODEL_TOTAL_DEADLINE_SECONDS | 600 | Per-request retry window (30–1800 seconds), capped at job timeout minus one minute |
| AI_DEV_REASONING_EFFORT | medium | low, medium or high |

Only transient model errors (transport, timeout, 429 and server errors) are retried, with bounded exponential backoff; a token-cap result escalates once. Authentication/authorization, content-filter and validation errors are not retried. No GitHub writes are retried by this policy. A failed logical request is reported with a sanitized cause, never a request body or credential. The Actions job timeout remains the overall hard execution bound; socket timeouts are inactivity timeouts and the retry window is checked between requests and at response completion.

QA retains its existing model, output budgets, job timeout and no transient retry behavior. Schedules, ticket selection, claims, validation, sandbox file restrictions, QA gates, promotion and human merge rules are unchanged. Requeue a blocked issue only after investigating the failure; start a fresh run rather than re-running failed jobs with stale claim artifacts.

The defaults are proposed starting values, not a guarantee of implementation success. Larger output budgets and retries can increase API cost. Tune repository variables independently, monitor the reported token usage, and keep the acceptance criteria focused.

Offline regression: `python -m unittest discover -s .github/codex -p 'test_*.py' -v`.

The Codex Action uses a root-owned loopback relay; the model prompt directs Codex to read task-relevant files and avoid broad source dumps. The per-request budget is applied by the relay. The developer's entire multi-call session remains bounded by the job timeout. No source-context character cap is imposed on the Codex agent itself.
