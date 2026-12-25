# AI development and QA

## Before first use

Land the workflows through normal review and owner promotion. Dispatch, cron,
repository dispatch and the privileged workflow_run controller need the files
on the default branch. Keep development on main-dev. Use GitHub-hosted
ephemeral Ubuntu runners. Restrict write access, default-branch changes and
changes to Actions, AGENTS.md and .github/codex to trusted maintainers.
Anyone able to push arbitrary workflows in this repository could request
repository secrets. Prefer protected default-branch environments for sensitive
credentials when adapting this setup. Keep production credentials outside CI.

Check existing Actions variables under Settings → Secrets and variables → Actions.

| Variable | Meaning |
| --- | --- |
| AI_PROJECT_OWNER | GitHub user or organization login |
| AI_PROJECT_NUMBER | Project v2 number from its URL |
| AI_DEV_MODEL | Optional AI Developer model ID. Defaults to `gpt-6.2-sol` |
| AI_QA_MODEL | Optional AI QA Controller model ID. Defaults to `gpt-6.2-sol` |
| AI_BASE_BRANCH | Development branch, defaults to main-dev |
| AI_AUTOMATION_MODE | manual by default. Only scheduled permits development every 30 minutes |
| AI_AUTO_REWORK | false by default. true opts into event-driven fixes even in manual mode |
| AI_MAX_REWORK_ATTEMPTS | Total additional commits per PR, default 2, clamped to 0–10 |
| AI_REQUIRED_CHECKS | Optional comma-separated exact extra check or status names. Include all classic branch protection contexts here |

Set either repository variable independently or leave it empty to use the default.
Both workflows set reasoning effort to `medium` because GPT-6.2 Sol does not
support `none`. Choose models that support `medium`.

The controller always requires successful pull_request runs of ci.yml and
pages.yml for the same head, plus required status checks from branch rulesets.
Classic branch protection configuration requires administrative access to read.
Verify the context list against it before enabling live runs. Keep branch
protection and required human approvals in place. Board state grants no merge authority.

| Actions secret | Minimum intended access |
| --- | --- |
| OPENAI_API_KEY | Dedicated, budget-limited OpenAI project key for the pinned Codex action |
| AI_REPO_TOKEN | Dedicated bot user fine-grained PAT scoped to this repo. Contents, issues and pull requests read/write. Actions, checks, statuses and metadata read. No workflow write, admin or bypass |
| AI_PROJECT_TOKEN | Projects v2 read/write for the owner and read visibility for project issues. For personal projects verify user Projects GraphQL scope and any SSO requirements |

The bot token must support GET /user. Keep its identity stable. A PAT allows
push and PR events to trigger normal CI and QA. GitHub's built-in token
suppresses most follow-up events. Never paste secrets into prompts or tickets.
Allow only non-sensitive issues approved for disclosure to the model.
Issue material, code and review text can appear in Actions logs, model inputs
and PR comments. Task, patch and review artifacts expire after one day.

Create or verify the single-select Status options exactly as follows.

* Ready for AI
* In progress
* QA review
* Rework
* Human review
* Blocked
* Done

Optional Priority sorts ascending by numeric value or P0, P1, P2 etc.
Critical and Urgent rank 0, High 1, Medium 2 and Low 3. Unknowns come
last in the normal range. Lower issue numbers win ties.

## Selection and skipped tickets

On a live selection run, AI Developer checks open Ready for AI issues before
claiming one. It looks for a same-repository PR that referenced the issue
before merging into the development base. Put a closing instruction such as
`Closes #36`, `Fixes #36` or `Resolves #36` on its own line in the PR body.
The controller verifies merge metadata and ignores merges predating a reopen.
It comments “Already implemented in” with the PR link and moves the project
item to Done without closing the GitHub issue or requesting model work for it.
This checks PR history only. Unlinked implementations need manual review.

An open PR reference takes precedence over completion. Open PRs, existing
claim branches and requests mentioning `.github/workflows/`, `.github/codex/`
or `AGENTS.md` receive a skip explanation. Apply the optional `manual-only`
label for other work requiring a maintainer. A skipped ticket stays Ready
until the blocker is removed or a maintainer moves it. The next eligible
ticket can still run. Lower-ranked eligible tickets receive a waiting note.
Repeated identical reasons are suppressed. Preview logs decisions through
the first eligible issue without writing comments, claims or project changes.
If GitHub never starts a run, the controller cannot post an explanation.

## Check scheduled runs

AI Developer requests two runs per hour at :07 and :37 UTC (`7,37 * * * *`)
to avoid peak scheduling times. GitHub may delay or drop events under load.
The new times take effect only after the owner promotes the workflow from
`main-dev` to the default branch (`main`).

After promotion, check `gh run list --workflow ai-developer.yml --event schedule`.
If no runs appear, verify that the workflow is active and contains the cron on
the default branch. If a run appears with `select` skipped, check the ref and
the Actions variable `AI_AUTOMATION_MODE`. All triggers require the default
branch, and only scheduled events require the value `scheduled`. An unset
variable skips scheduled selection. Manual dispatch and `ai-rework` retain
their own controls. The model job requires a selected issue.

## Operate

1. Put an open repository issue with explicit acceptance criteria in Ready for AI.
2. Run AI Developer on the default branch with dry_run checked. Inspect
   Selected in the select log. This only reads GitHub and never runs Codex.
3. For one live run uncheck dry_run. The workflow serializes development,
   ignores archived items, claims, open PR references and linked open PRs,
   then creates codex/ai-issue-N at the base SHA as an atomic claim.
   It moves the ticket to In progress. A separate runner tests the patch.
   Trusted code reapplies it to the original SHA, creates a fast-forward
   commit and opens a PR with Closes #N. Preserve its opening lines.
4. AI QA is a secret-free PR signal. AI QA controller uses the default branch,
   verifies the bot, repository, branch, issue, base and SHA via GitHub,
   and runs independent read-only review and clean tests. Manual review uses
   AI QA → Run workflow on the default branch with the PR number.
5. Read the PR evidence and linked logs. Pending CI stays in QA review.
   At minutes 13 and 43 UTC a metadata-only pass checks cached passes on
   open PRs without model calls, including in manual mode. Successful checks
   allow the controller to attempt a development merge. Findings request Rework. Automatic fixes require
   a matching bot verdict, same head and remaining budget. They append to
   the same PR via repository_dispatch. Exhaustion, failed CI or infrastructure
   errors block the issue. Inspect failures before resetting it.
6. After QA and CI pass, including during scheduled reconciliation, the
   controller merges only a verified AI Developer PR targeting `main-dev`.
   It checks the bot publication comment for the reviewed SHA, review
   decisions, resolved threads (up to 100), and clean merge status. It uses
   the existing repository token and pins the merge to that SHA. Keep this
   token free of branch protection bypass privileges. Drafts, pending reviews
   and other ineligible PRs go to Human review. Resolve blockers and rerun
   AI QA. API failures require investigation. Only a confirmed merge or a
   closed event with merged_at moves the ticket to Done. Closing unmerged never marks Done. For merges into main-dev,
   verify issue closure separately since GitHub closing keywords normally
   apply to the default branch. Only the owner manually promotes main-dev to main.

## Trust boundaries and recovery

Controllers use isolated Python and never run generated code. The agent has
no persisted checkout credentials, repo PAT or project token. Development
uses workspace-write, QA read-only, both with dropped sudo. Tests run without
Actions secrets. Only small regular UTF-8 changes in selected game modules,
web/app.js, web/style.css and docs/DESIGN.md and new tests/test_ai_*.py
are accepted. Existing tests, workflow files, agent instructions, config,
storage, dependencies, packaging, permissions and infrastructure are excluded.
The path policy and credential pattern scan cannot prove arbitrary application
code safe. Inspect network access, obfuscation, test behavior and privacy
before merging. Treat even passing model output as untrusted.

* **No selection** — Check owner, number, item type, Status spelling, priority,
  PR mentions and existing refs. 403 or GraphQL errors usually require token
  scopes, project membership, organization approval or SSO.
* **Stuck claim** — Cancellation, API outages and runner timeouts can interrupt
  multi-step writes. Inspect logs, refs and PRs before recovery. Never delete
  work blindly. For an abandoned claim, preserve commits, retire the unused
  branch manually and return the issue to Ready for AI. For an existing PR,
  restore QA review and dispatch AI QA. GitHub concurrency may replace a
  pending run, so check Rework tickets for missed dispatches.
* **Pending or blocked** — Verify both PR workflows ran on the recorded SHA,
  check for merge conflicts, missing contexts, stale bot identity or edited
  markers. Inspect model and test logs, Chromium installation and Pyodide CDN
  access. After fixing infrastructure restore QA review and run manual QA.
  For a missed merge event run manual QA on the merged PR.
* **Stop** — Disable the workflows in Actions to stop all processing.
  Switching to manual only stops scheduled development. Turn off automatic
  rework separately. Review in-flight jobs before cancelling.

## Verification

Run the following from the repository root in PowerShell.

```powershell
python -m unittest discover -s tests -v
python -m payment_rush --headless-demo --seed 42
actionlint .github/workflows/ai-developer.yml .github/workflows/ai-qa.yml .github/workflows/ai-qa-controller.yml
```

On Linux with Playwright 1.62.1 and Chromium installed run
`bash .github/codex/checks.sh`. Before rollout use a disposable project and
repository to verify dry-run immutability, claim contention, denied paths,
event delivery, stale SHA rejection, pending checks, rework exhaustion and
human merge reconciliation. Confirm pinned Codex CLI/proxy installation and
sandbox support on the hosted runner. Never exercise live writes on production
as a smoke test.
