"""Open one production review PR per QA-approved AI change. Never merge."""
import json
import os
import re
import subprocess
from urllib.parse import urlencode

REPO = "denis-malendra/payment-rush"
OWNER = "denis-malendra"


def api(path, body=None):
    cmd = ["gh", "api", "repos/" + REPO + "/" + path]
    if body:
        cmd += ["-X", "POST", "--input", "-"]
    result = subprocess.run(cmd, input=json.dumps(body).encode() if body else None,
                            stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def allowed(file):
    if file["status"] == "added":
        return bool(re.fullmatch(r"tests/test_ai_[a-z0-9_]+[.]py", file["filename"]))
    return file["status"] == "modified" and bool(re.fullmatch(
        r"payment_rush/(engine|browser|ui|demo|tutorial|payment_details)[.]py|"
        r"web/(app[.]js|style[.]css)|docs/DESIGN[.]md", file["filename"]))


def verified(pr, comments, actor):
    sha = pr["head"]["sha"]
    prefix = f"AI QA {sha} "
    reports = [c["body"] for c in comments if c["user"]["login"] == actor
               and c["body"].startswith(prefix)]
    return bool(actor and reports and reports[-1].startswith(
        prefix + "Human review\nVerdict pass. CI success.\n"))


def files_at(base, head):
    diff = api(f"compare/{base}...{head}")
    files = diff["files"]
    require(diff["ahead_by"] and 0 < len(files) < 300 and all(map(allowed, files)),
            "No change, incomplete comparison or unsafe file")
    return (diff["merge_base_commit"]["sha"],
            sorted((f["filename"], f["status"], f["sha"]) for f in files))


def propose(n):
    pr = api(f"pulls/{n}")
    branch = pr["head"]["ref"]
    match = re.fullmatch(r"codex/ai-issue-([1-9][0-9]*)", branch)
    require(match and pr["base"]["ref"] == "main-dev" and pr["state"] == "open"
            and not pr["draft"] and pr["head"]["repo"]["full_name"] == REPO,
            "Expected an open internal AI PR")
    issue = int(match[1])
    require(pr["title"] == f"Implement issue #{issue}", "Unexpected AI title")
    sha = pr["head"]["sha"]
    comments = api(f"issues/{n}/comments?per_page=100")
    require(len(comments) == pr["comments"], "Incomplete QA history")
    if not verified(pr, comments, os.environ["QA_LOGIN"]):
        print(f"Holding PR {n} for QA")
        return
    ticket = api(f"issues/{issue}")
    if ticket["state"] != "open" or "pull_request" in ticket or any(
            x["name"].lower() == "manual-only" for x in ticket["labels"]):
        return
    ref = f"promotion/ai-{n}"
    prior = api("pulls?" + urlencode({"state": "all", "head": OWNER + ":" + ref}))
    if prior:
        old = prior[0]
        require(len(prior) == 1 and old["base"]["ref"] == "main" and old["head"]["sha"] == sha
                and old["user"]["login"] == os.environ["BOT"], "Check prior proposal")
        if old["state"] == "open" and OWNER not in [r["login"] for r in old["requested_reviewers"]]:
            reviews = api(f"pulls/{old['number']}/reviews?per_page=100")
            if not any(r["user"]["login"] == OWNER and r["commit_id"] == sha for r in reviews):
                api(f"pulls/{old['number']}/requested_reviewers", {"reviewers": [OWNER]})
        return
    for workflow in ("ci.yml", "pages.yml"):
        runs = api(f"actions/workflows/{workflow}/runs?event=pull_request&head_sha={sha}")["workflow_runs"]
        run = next((r for r in runs if r["head_branch"] == branch and r["head_sha"] == sha
                    and r["head_repository"]["full_name"] == REPO
                    and (not r["pull_requests"] or any(x["number"] == n for x in r["pull_requests"]))), None)
        require(run and run["conclusion"] == "success", f"Missing green {workflow} for PR {n}")
    dev = files_at(pr["base"]["sha"], sha)
    require(len(dev[1]) == pr["changed_files"] and files_at("main", sha) == dev,
            "Development and production comparisons differ. Refresh development first.")
    current = api(f"pulls/{n}")
    require(current["state"] == "open" and current["head"]["sha"] == sha
            and not current["draft"] and current["base"]["ref"] == "main-dev", "Stale QA")
    api("git/refs", {"ref": "refs/heads/" + ref, "sha": sha})
    release = api("pulls", {"head": ref, "base": "main", "title": f"Release AI change for #{issue}",
                  "body": f"Closes #{issue}\n\nQA source {pr['html_url']} at {sha}. "
                          "Review production checks, diff and Pages impact before manual merge."})
    print(release["html_url"])
    api(f"pulls/{release['number']}/requested_reviewers", {"reviewers": [OWNER]})


def main():
    require(os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main",
            "Wrong release repository or ref")
    floor = int(os.environ["FIRST_PR"])
    require(floor > 0 and os.environ["BOT"].endswith("[bot]"), "Check setup")
    if os.getenv("NUMBER"):
        numbers = [int(os.environ["NUMBER"])]
    else:
        rows = api("pulls?state=open&base=main-dev&per_page=100")
        require(len(rows) < 100, "Use manual dispatch for large queues")
        numbers = [p["number"] for p in rows if p["number"] >= floor and not p["draft"]
                   and p["head"]["ref"].startswith("codex/ai-issue-")]
    failed = False
    for n in numbers:
        try:
            require(n >= floor, "Older than activation")
            propose(n)
        except (ValueError, subprocess.CalledProcessError) as error:
            failed = True
            print(f"::error::Inspect AI PR {n}. {error}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
