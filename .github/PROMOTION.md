# Owner-reviewed production proposals

Keep the AI issue PR open on main-dev for the test and QA workflows. After
a passing AI QA comment on its exact head and successful PR CI and Pages runs,
the scheduled controller on main creates a separate promotion branch pointing
to that commit. It requires identical development and production merge bases
and file lists. It requests denis-malendra on the resulting production PR.
No workflow step approves, merges, advances main-dev or deploys.
Review the production diff, current QA, checks and Pages impact before
merging. Close superseded proposals if the AI head changes. Close the original
work PR after delivery and refresh main-dev via a separate reviewed sync PR.

Keep PROMOTION_FIRST_PR absent until configuration is complete. Restrict
the promotion environment to main. Store PROMOTION_APP_KEY there for a
dedicated GitHub App installed only on payment-rush. Grant Contents and
Pull requests read/write plus Actions and Issues read. Set PROMOTION_APP_ID
and PROMOTION_QA_LOGIN to the App ID and verified AI QA comment author.
Opt in with a positive PROMOTION_FIRST_PR for fresh AI PRs only. Run the
workflow manually with a PR number or wait for the next 15-minute scan.
Require owner reviews on main where supported. The workflow never grants
branch protection. Test offline with python3 -I .github/test_promote.py.

For enrolled PRs the QA controller leaves development open in Human review.
Older PRs keep their existing behavior. To pause proposals disable the
promotion workflow while keeping the threshold in place. Removing the
threshold restores the old development auto-merge behavior.
