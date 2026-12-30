"""Trusted controller. Run with python -I from a clean default-branch checkout."""

import html
import json
from datetime import datetime, timedelta, timezone
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import runpy

scope = runpy.run_path(str(Path(__file__).resolve().parents[1] / "app_scope.py"))
category = scope["category"]
PROJECT_NAME = "payment-rush"

env = os.environ
repo = env.get("GITHUB_REPOSITORY")
base = env.get("BASE") or "main-dev"
ready, active, review, human, rework, blocked, done = states = (
    "Ready for AI",
    "In progress",
    "QA review",
    "Human review",
    "Rework",
    "Blocked",
    "Done",
)


def graphql_detail(error):
    # Messages, paths and arbitrary extension values may echo private input.
    if not isinstance(error, dict):
        return "unknown error"
    extensions = error.get("extensions")
    code = extensions.get("code") if isinstance(extensions, dict) else None
    code = code or error.get("type")
    if code not in (
        "undefinedType",
        "undefinedField",
        "selectionMismatch",
        "variableMismatch",
        "FORBIDDEN",
        "NOT_FOUND",
        "RATE_LIMITED",
        "UNAUTHORIZED",
        "INTERNAL",
    ):
        code = "unknown error"
    locations = error.get("locations")
    if isinstance(locations, list) and locations and isinstance(locations[0], dict):
        line, column = locations[0].get("line"), locations[0].get("column")
        if type(line) is int and type(column) is int:
            return f"{code} at line {line}, column {column}"
    return code


def api(path, data=None, method=None, project=None):
    url = "https://api.github.com/" + (
        "graphql" if project or path == "graphql" else "repos/" + repo + ("/" + path if path else "")
    )
    token = env["PROJECT_TOKEN" if project else "REPO_TOKEN"]
    req = Request(
        url,
        json.dumps(data).encode() if data is not None else None,
        {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method=method,
    )
    operation = f"Projects {project}" if project else "GitHub REST"
    try:
        with urlopen(req, timeout=30) as r:
            result = json.loads(r.read() or b"null")
    except HTTPError as exc:
        # ref() handles missing branches.
        if not project and exc.code == 404 and path.startswith("git/ref/heads/"):
            raise
        raise RuntimeError(f"{operation} HTTP {exc.code}") from None
    if (project or path == "graphql") and result.get("errors"):
        errors = result["errors"]
        if not isinstance(errors, list):
            errors = [errors]
        details = ", ".join(graphql_detail(e) for e in errors[:3])
        raise RuntimeError(f"{operation} GraphQL error: {details}")
    return result


def pages(path, key=None):
    for n in range(1, 1001):
        r = api(path + ("&" if "?" in path else "?") + f"per_page=100&page={n}")
        rows = r[key] if key else r
        yield from rows
        if len(rows) < 100:
            return
    raise RuntimeError("Pagination limit")


def connection(field, selection):
    cursor = None
    while True:
        query = (
            "query($owner:String!,$number:Int!,$cursor:String){repositoryOwner(login:$owner)"
            "{... on ProjectV2Owner {projectV2(number:$number){id "
            + field
            + "(first:50,after:$cursor){pageInfo{hasNextPage endCursor} nodes{"
            + selection
            + "}}}}}}"
        )
        p = api(
            "",
            {
                "query": query,
                "variables": {
                    "owner": env["OWNER"],
                    "number": int(env["NUMBER"]),
                    "cursor": cursor,
                },
            },
            project=field,
        )["data"]["repositoryOwner"]["projectV2"]
        yield p["id"], p[field]["nodes"]
        info = p[field]["pageInfo"]
        if not info["hasNextPage"]:
            return
        cursor = info["endCursor"]


class Board:
    def __init__(self):
        fields = {
            f["name"]: f
            for self.id, rows in connection(
                "fields", "... on ProjectV2Field{id name} ... on ProjectV2SingleSelectField{id name options{id name}}"
            )
            for f in rows
            if f
        }
        self.sizing = {k: fields.get(k, {}).get("id") for k in ("Size", "Estimate")}
        self.sizes = {o["name"]: o["id"] for o in fields.get("Size", {}).get("options", [])}
        self.field = fields["Status"]["id"]
        self.options = {o["name"]: o["id"] for o in fields["Status"]["options"]}
        if not set(states) <= self.options.keys():
            raise ValueError("Missing Status options")
        self.items = {}
        for _, rows in connection(
            "items",
            """id isArchived
            size:fieldValueByName(name:"Size"){... on ProjectV2ItemFieldSingleSelectValue{name}}
            status:fieldValueByName(name:"Status"){... on ProjectV2ItemFieldSingleSelectValue{name}}
            deadline:fieldValueByName(name:"Deadline"){... on ProjectV2ItemFieldDateValue{date}}
            estimate:fieldValueByName(name:"Estimate"){... on ProjectV2ItemFieldNumberValue{number}}
            priority:fieldValueByName(name:"Priority"){... on ProjectV2ItemFieldSingleSelectValue{name} ... on ProjectV2ItemFieldNumberValue{number}}
            content{__typename ... on Issue{number state repository{nameWithOwner}}}""",
        ):
            for row in rows:
                issue = row["content"] or {}
                if (
                    row["isArchived"]
                    or issue.get("__typename") != "Issue"
                    or issue["repository"]["nameWithOwner"] != repo
                ):
                    continue
                row["state"] = (row["status"] or {}).get("name")
                row["deadline"] = (row.get("deadline") or {}).get("date")
                row["size"] = (row.get("size") or {}).get("name")
                row["estimate"] = (row.get("estimate") or {}).get("number")
                row["open"] = issue["state"] == "OPEN"
                self.items[issue["number"]] = row

    def fill(self, n, key, value):
        row = self.items[n]
        fresh = Board()
        if (row.get(key) is not None or fresh.id != self.id or fresh.items.get(n) != row
                or self.sizing != fresh.sizing or self.sizes != fresh.sizes):
            raise ValueError("Board changed")
        field = self.sizing[key.title()]
        if not field:
            raise ValueError("Missing sizing field")
        payload = {"number": value} if key == "estimate" else {"singleSelectOptionId": self.sizes[value]}
        result = api("", {
            "query": """mutation($p:ID!,$i:ID!,$f:ID!,$v:ProjectV2FieldValue!){
                updateProjectV2ItemFieldValue(input:{projectId:$p,itemId:$i,fieldId:$f,value:$v}){
                projectV2Item{id}}}""",
            "variables": {"p": self.id, "i": row["id"], "f": field, "v": payload},
        }, project="sizing")
        if result["data"]["updateProjectV2ItemFieldValue"]["projectV2Item"]["id"] != row["id"]:
            raise ValueError("Sizing update failed")
        row[key] = value

    def move(self, n, state):
        row = self.items[n]
        if state == row["state"]:
            return
        api(
            "",
            {
                "query": """mutation($p:ID!,$i:ID!,$f:ID!,$o:String!){
        updateProjectV2ItemFieldValue(input:{projectId:$p,itemId:$i,fieldId:$f,value:{singleSelectOptionId:$o}}){projectV2Item{id}}}""",
                "variables": {
                    "p": self.id,
                    "i": row["id"],
                    "f": self.field,
                    "o": self.options[state],
                },
            },
            project="status update",
        )
        print(f"#{n}: {row['state']} -> {state}")
        row["state"] = state


POINTS = {"XS": 1, "S": 2, "M": 3, "L": 5, "XL": 8}
SIZES = {points: size for size, points in POINTS.items()}
SPLIT = ("Decomposition required. Size XL or Estimate above 5. "
         "Split into smaller tickets of at most 5 points each before returning to Ready for AI.")


def estimate(row):
    points = row.get("estimate")
    if points is None:
        return POINTS.get(row.get("size"), float("inf"))
    if type(points) in (float, int) and 0 <= points < float("inf"):
        return points
    return float("inf")


def assessment(row):
    size, points = row.get("size"), estimate(row)
    if size == "XL" or 5 < points < float("inf"):
        return SPLIT
    if size is None and row.get("estimate") is None:
        return "Set Size or Estimate before pickup. The other field will be filled automatically."
    if points not in SIZES or (size is not None and SIZES[points] != size):
        return "Check Size and Estimate. Expected XS=1, S=2, M=3, L=5 or XL=8."


def prepare_size(board, n, live):
    row = board.items[n]
    reason = assessment(row)
    if row.get("estimate") is None and row.get("size") in POINTS:
        change = ("estimate", POINTS[row["size"]])
    elif row.get("size") is None and estimate(row) in SIZES:
        change = ("size", SIZES[estimate(row)])
    else:
        change = None
    if change:
        key, value = change
        print(f"#{n}: {'Fill' if live else 'Would fill'} {key.title()} = {value}")
        if live:
            board.fill(n, key, value)
    if reason:
        selection_note(n, reason, live)
        if live and reason == SPLIT:
            board.move(n, "Blocked")
        return False
    return True


def queue_key(n, row, priority, now):
    # GitHub date-only deadlines expire at the end of the UTC day.
    raw = row.get("deadline")
    try:
        due = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if len(raw) == 10:
            due += timedelta(days=1, microseconds=-1)
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
    except (AttributeError, TypeError, ValueError, OverflowError):
        due = None
    tier = 0 if priority == 0 else 1 if due and due < now else (
        2 if due and due <= now + timedelta(hours=72) else 3
    )
    return tier, priority, estimate(row), n


def rank(pair, now=None):
    priority, n = priority_key(pair)
    return queue_key(n, pair[1], priority, now or datetime.now(timezone.utc))


def priority_key(pair):
    n, row = pair
    p = row["priority"] or {}
    name = p.get("name", "").lower().split()
    label = name[0] if name else ""
    return (
        p.get(
            "number",
            int(label[1:])
            if re.fullmatch("p[0-9]+", label)
            else {"critical": 0, "urgent": 0, "high": 1, "medium": 2, "low": 3}.get(
                label, 999
            ),
        ),
        n,
    )


def branch(n):
    return f"codex/ai-issue-{n}"


def open_reference(n, prs):
    for p in prs:
        if not isinstance(p, dict):
            continue
        head = p.get("head")
        title = p.get("title")
        body = p.get("body")
        if (
            isinstance(head, dict)
            and head.get("ref") == branch(n)
        ) or re.search(
            rf'(?:(?<![\w/.-])#|{re.escape(repo)}#|https://github.com/{re.escape(repo)}/issues/){n}\b',
            (title if isinstance(title, str) else "")
            + " "
            + (body if isinstance(body, str) else ""),
        ):
            return p


def ready_items(items, *, include_closed=False):
    now = datetime.now(timezone.utc)
    for n, row in sorted(items.items(), key=lambda pair: rank(pair, now)):
        if (include_closed or row["open"]) and row["state"] == ready:
            yield n


def candidates(items, prs):
    for n in ready_items(items):
        if not open_reference(n, prs):
            yield n


def failure_stage():
    value = env.get("FAILURE_STAGE", "")
    return value if value in {
        "model output token limit", "model content filter", "model server error",
        "model rate limit", "model response did not complete",
        "no changes", "patch validation", "regression suite", "passed",
        "API mismatch - check test doubles and method names",
        "assertion failure - verify behavior against existing tests",
        "compile or import error - check source syntax and dependencies",
    } else "model or infrastructure"


def selection_note(n, reason, live):
    print(f"#{n}: {reason}")
    if not live:
        return
    text = "AI selection — " + reason
    if latest(n, "selection").split("\n\n", 1)[0] != text:
        comment(n, text)


def resolves_issue(pr, n, repository):
    issue = rf"(?:#|{re.escape(repository)}#|https://github\.com/{re.escape(repository)}/issues/){n}"
    # Require an explicit closing instruction, rather than a mention or a claim-branch name.
    return re.search(
        rf"(?im)^[ \t]*(?:[-*][ \t]+)?(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)[ \t]+{issue}(?![\w/])",
        pr.get("body") or "",
    )


def timeline_pr(events):
    for event in events:
        if not isinstance(event, dict):
            continue
        source = event.get("source")
        if not isinstance(source, dict):
            continue
        issue = source.get("issue")
        if not isinstance(issue, dict):
            continue
        pull = issue.get("pull_request")
        if not isinstance(pull, dict):
            continue
        url = pull.get("html_url") or issue.get("html_url", "")
        if pull and re.fullmatch(
            r"https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9][0-9]*",
            url,
        ):
            return url


def delivered_pr(n, prs):
    repository = repo
    prefix = f"https://github.com/{repository}/pull/"

    def read(path):
        return api(path)

    numbers = {
        p["number"]
        for p in prs
        if isinstance(p, dict)
        and isinstance(p.get("number"), int)
        and resolves_issue(p, n, repository)
    }
    for event in pages(f"issues/{n}/timeline"):
        if not isinstance(event, dict):
            continue
        source = event.get("source")
        if not isinstance(source, dict):
            continue
        issue = source.get("issue")
        if not isinstance(issue, dict):
            continue
        pull = issue.get("pull_request")
        if not isinstance(pull, dict):
            continue
        url = pull.get("html_url") or issue.get("html_url", "")
        match = re.fullmatch(re.escape(prefix) + r"([1-9][0-9]*)", url)
        if pull and match:
            numbers.add(int(match[1]))
    if not numbers:
        return

    default = read("")["default_branch"]
    for number in sorted(numbers, reverse=True):
        pr = read(f"pulls/{number}")
        sha = pr.get("merge_commit_sha") or ""
        if (pr.get("html_url") != prefix + str(number) or not pr.get("merged_at")
                or not resolves_issue(pr, n, repository) or not re.fullmatch(r"[0-9a-f]{40}", sha)):
            continue
        comparison = read(f"compare/{sha}...{quote(default, safe='')}")
        if comparison.get("status") in {"ahead", "identical"} and comparison.get("behind_by") == 0:
            return pr["html_url"]


def close_delivered_issue(n):
    api(f"issues/{n}", {"state": "closed", "state_reason": "completed"}, "PATCH")


def block_pickup(b, n, reason, live):
    selection_note(n, reason, live)


def select_ready(b, live):
    queue = list(ready_items(b.items, include_closed=True))
    if not queue:
        return
    prs = list(pages("pulls?state=all"))
    selected = None
    for n in queue:
        pr = open_reference(n, (p for p in prs if isinstance(p, dict)))
        url = pr and f"https://github.com/{repo}/pull/{pr['number']}"
        if not url:
            url = timeline_pr(pages(f"issues/{n}/timeline"))
        if url:
            message = f"The issue was treated in {url}."
            print(f"#{n}: {message}")
            if live:
                if latest(n, "treated").split("\n\n", 1)[0] != message:
                    comment(n, message)
                b.move(n, done)
            continue
        if ref(branch(n)):
            block_pickup(b, n, f"The claim branch `{branch(n)}` exists. Check for an unfinished run.", live)
            continue
        issue = api(f"issues/{n}")
        if not isinstance(issue, dict):
            block_pickup(b, n, "The issue response was invalid.", live)
            continue
        if issue.get("state") != "open" or "pull_request" in issue:
            block_pickup(b, n, "Only open issues can be selected.", live)
            continue
        labels = {
            label["name"].casefold()
            for label in issue.get("labels", [])
            if isinstance(label, dict) and isinstance(label.get("name"), str)
        }
        title = issue.get("title")
        body = issue.get("body")
        if labels.intersection({"manual-only", "ai-needs-approval"}) or re.search(
            r"\.github/(?:codex|workflows)/|\bAGENTS\.md\b",
            (title if isinstance(title, str) else "")
            + "\n"
            + (body if isinstance(body, str) else ""),
            re.I,
        ):
            reason = (
                "a manual-only or ai-needs-approval label requires maintainer review"
                if labels.intersection({"manual-only", "ai-needs-approval"})
                else "the request mentions protected automation files"
            )
            selection_note(n, f"Skipped because {reason}. Review manually.", live)
            continue
        if not prepare_size(b, n, live):
            continue
        if selected is None:
            selected = n
        else:
            selection_note(
                n, "Waiting because another ticket ranked first. Each run takes one ticket.", live
            )
    return selected


def ref(name):
    try:
        return api("git/ref/heads/" + name)["object"]["sha"]
    except HTTPError as e:
        if e.code != 404:
            raise
        return None


def output(**values):
    with open(env["GITHUB_OUTPUT"], "a") as out:
        for k, v in values.items():
            if not re.fullmatch("[a-zA-Z0-9_.-]+", str(v)):
                raise ValueError(k)
            print(f"{k}={v}", file=out)


def comment(n, text):
    link = f"https://github.com/{repo}/actions/runs/" + env["GITHUB_RUN_ID"]
    api(f"issues/{n}/comments", {"body": text + "\n\n[Run evidence](" + link + ")"})


def identify(p):
    m = re.fullmatch(r"codex/ai-issue-([1-9][0-9]*)", p["head"]["ref"])
    if (
        not m
        or (p["head"]["repo"] or {}).get("full_name") != repo
        or p["base"]["ref"] != base
    ):
        return
    n = int(m[1])
    if p["user"]["login"] == env["BOT"] and (p["body"] or "").startswith(
        f"Closes #{n}\n\nAI implementation "
    ):
        return n


def latest(pr, kind):
    prefix = "The issue was treated in " if kind == "treated" else "AI " + kind + " "
    return next(
        (
            c["body"]
            for c in reversed(list(pages(f"issues/{pr}/comments")))
            if c["user"]["login"] == env["BOT"] and c["body"].startswith(prefix)
        ),
        "",
    )


def automatic():
    return env.get("AUTO", "").lower() == "true"


def limit():
    return max(0, min(2, int(env.get("MAXIMUM") or "2")))


def plan(b, event):
    pr = 0
    attempt = 0
    feedback = ""
    if env["GITHUB_EVENT_NAME"] == "repository_dispatch":
        if not automatic():
            return
        payload = event["client_payload"]
        pr = int(payload["pr"])
        p = api(f"pulls/{pr}")
        n = identify(p)
        sha = p["head"]["sha"]
        if (
            not n
            or p["state"] != "open"
            or p.get("draft") is not True
            or sha != payload["sha"]
            or b.items[n]["state"] != rework
            or not b.items[n]["open"]
        ):
            return
        feedback = latest(pr, "QA")
        if not feedback.startswith(f"AI QA {sha} Rework\n"):
            return
        attempt = attempts(pr) + 1
        if attempt > limit():
            b.move(n, blocked)
            return
    else:
        n = select_ready(b, env.get("DRY") == "false")
        print("Selected", n)
        if not n or env.get("DRY") != "false":
            return
        sha = ref(base)
        if not sha:
            raise ValueError("Unknown base")
    issue = api(f"issues/{n}")
    if issue["state"] != "open" or "pull_request" in issue:
        return
    Path("task.txt").write_text(json.dumps([issue["title"], issue["body"], feedback]))
    if not pr:
        api("git/refs", {"ref": "refs/heads/" + branch(n), "sha": sha})
    try:
        b.move(n, active)
        output(
            issue=n,
            sha=sha,
            pr=pr,
            attempt=attempt,
            parent=p["base"]["sha"] if pr else sha,
        )
    except Exception:
        b.move(n, blocked)
        comment(pr or n, "Claim failed")
        raise


def linked(n):
    return has_open_link(pages(f"issues/{n}/timeline"))


def has_open_link(events):
    for e in events:
        obj = (e.get("source") or {}).get("issue", {})
        if obj.get("pull_request") and obj.get("state") == "open":
            return True
    return False


def attempts(pr):
    return sum(
        c["user"]["login"] == env["BOT"] and c["body"].startswith("AI rework commit ")
        for c in pages(f"issues/{pr}/comments")
    )


def git(*args):
    return subprocess.check_output(["git", "-C", "source", *args])


def validate(path, status, mode, data, before=b""):
    if mode != "100644":
        raise ValueError("Invalid blob mode")
    scope["validate_content"](PROJECT_NAME, path,
                              {"A": "added", "M": "modified"}.get(status),
                              before, data)

def check_budget(*args):
    rows = []
    for line in git("diff", "--numstat", "--no-renames", *args).decode().splitlines():
        added, removed, path = line.split("\t")
        rows.append(dict(filename=path, additions=int(added), deletions=int(removed)))
    scope["budget"](rows)


def patch():
    f = Path("input/change.patch")
    if f.is_symlink() or f.stat().st_size > 250000:
        raise ValueError("Invalid patch")
    git("apply", "--cached", "--whitespace=error", "../input/change.patch")
    check_budget("--cached")
    entries = []
    for line in (
        git("diff", "--cached", "--raw", "--no-abbrev", "--no-renames")
        .decode()
        .splitlines()
    ):
        meta, path = line.split("\t")
        old, mode, old_oid, oid, status = meta.split()
        if old not in (":100644", ":000000"):
            raise ValueError("Mode change")
        data = git("cat-file", "blob", oid)
        validate(path, status, mode, data, git("cat-file", "blob", old_oid) if status == "M" else b"")
        entries.append(
            {"path": path, "mode": mode, "type": "blob", "content": data.decode()}
        )
    if not entries or len(entries) > 15:
        raise ValueError("Unexpected patch size")
    return entries


def publish(b, n, pr, sha):
    if env["TESTS"] != "success" or env["MODEL"] != "success":
        # A failed prerequisite is already red. Report it without publishing.
        b.move(n, blocked)
        comment(
            pr or n,
            f"Publication blocked for {sha}. Model={env['MODEL']}, tests={env['TESTS']}. "
            f"Last check: {failure_stage()}. No patch published. Inspect the failed job before retrying.",
        )
        return
    entries = patch()
    if not pr and not any(category(PROJECT_NAME, e["path"], "added") == "test" for e in entries):
        raise ValueError("Missing regression test")
    ticket = api(f"issues/{n}")
    if any(label["name"].casefold() in ("manual-only", "ai-needs-approval")
           for label in ticket.get("labels", [])):
        raise ValueError("Approval required")
    if ref(branch(n)) != sha or ticket["state"] != "open":
        raise ValueError("Stale claim")
    if pr:
        p = api(f"pulls/{pr}")
        if identify(p) != n or p["state"] != "open" or p.get("draft") is not True or attempts(pr) >= limit():
            raise ValueError("Invalid rework")
    elif linked(n) or n not in candidates(
        {n: dict(b.items[n], state=ready)}, list(pages("pulls?state=open"))
    ):
        raise ValueError("Competing PR")
    tree = api(
        "git/trees",
        {"base_tree": api("git/commits/" + sha)["tree"]["sha"], "tree": entries},
    )
    head = api(
        "git/commits",
        {
            "message": f"Implement #{n} (attempt {env['ATTEMPT']})",
            "tree": tree["sha"],
            "parents": [sha],
        },
    )["sha"]
    if pr:
        if api(f"pulls/{pr}").get("draft") is not True:
            raise ValueError("Rework requires a draft PR")
        comment(pr, "AI rework commit " + head)
    b.move(n, review)
    api("git/refs/heads/" + branch(n), {"sha": head, "force": False}, "PATCH")
    if not pr:
        pr = api(
            "pulls",
            {
                "title": f"Implement issue #{n}",
                "head": branch(n),
                "base": base,
                "draft": True,
                "body": f"Closes #{n}\n\nAI implementation {head}",
            },
        )["number"]
    comment(
        pr, "AI implementation head " + head + " — regression and build checks passed"
    )


def ci(pr, sha):
    # Require both repository workflows for the PR, including Pages browser smoke.
    head_branch = api(f"pulls/{pr}")["head"]["ref"]
    for file in ("ci.yml", "pages.yml"):
        runs = pages(
            f"actions/workflows/{file}/runs?event=pull_request&head_sha={sha}",
            "workflow_runs",
        )
        run = next(
            (
                r
                for r in runs
                if r["head_sha"] == sha
                and (
                    any(p["number"] == pr for p in r["pull_requests"])
                    or (
                        not r["pull_requests"]
                        and r["head_branch"] == head_branch
                        and (r["head_repository"] or {}).get("full_name") == repo
                    )
                )
            ),
            None,
        )
        if not run or run["status"] != "completed":
            return "pending"
        if run["conclusion"] != "success":
            return "failed"
    required = {
        (c.strip(), None) for c in env.get("REQUIRED", "").split(",") if c.strip()
    }
    for rule in pages("rules/branches/" + base):
        if rule["type"] == "required_status_checks":
            for check in rule["parameters"]["required_status_checks"]:
                required.add((check["context"], check.get("integration_id")))
    for context, app in required:
        checks = [
            c
            for c in pages(f"commits/{sha}/check-runs", "check_runs")
            if c["name"] == context and (not app or c["app"]["id"] == app)
        ]
        statuses = [
            s
            for s in pages(f"commits/{sha}/statuses")
            if not app and s["context"] == context
        ]
        if not checks and not statuses:
            return "pending"
        if (
            any(c["status"] != "completed" for c in checks)
            or statuses
            and statuses[0]["state"] == "pending"
        ):
            return "pending"
        if (
            any(c["conclusion"] != "success" for c in checks)
            or statuses
            and statuses[0]["state"] != "success"
        ):
            return "failed"
    return "success"


def transition(verdict, checks, auto, count, maximum):
    if verdict == "error" or checks == "failed":
        return blocked
    if verdict == "findings":
        return blocked if auto and count >= maximum else rework
    if verdict == "pass":
        return human if checks == "success" else review
    return blocked


def current(pr, n, sha):
    p = api(f"pulls/{pr}")
    return identify(p) == n and p["state"] == "open" and p["head"]["sha"] == sha


def merge_development(n, pr, sha):
    # All AI application proposals require a human merge, even into main-dev.
    return False

def direct_review(pr):
    floor = env.get("PROMOTION_FIRST_PR", "")
    if not floor:
        return False
    if not re.fullmatch(r"[1-9][0-9]*", floor):
        raise ValueError("Invalid promotion threshold")
    return int(pr) >= int(floor)


def decide(b, n, pr, sha, verdict, evidence):
    checks = ci(pr, sha) if verdict == "pass" else "not evaluated"
    state = transition(verdict, checks, automatic(), attempts(pr), limit())
    if not current(pr, n, sha) or b.items[n]["state"] != review:
        return
    comment(
        pr,
        f"AI QA {sha} {state}\nVerdict {verdict}. CI {checks}.\n<pre>"
        + html.escape(evidence[:6000]).replace("@", "&#64;")
        + "</pre>",
    )
    b.move(n, state)
    if state == rework and automatic():
        api(
            "dispatches",
            {"event_type": "ai-rework", "client_payload": {"pr": pr, "sha": sha}},
        )


def inspect_pr(b, p, scheduled, automatic_signal=False):
    n = identify(p)
    if not n or n not in b.items:
        return
    pr = p["number"]
    sha = p["head"]["sha"]
    row = b.items[n]
    if p.get("merged_at"):
        if not direct_review(pr):
            b.move(n, done)
        return
    if (
        p["state"] != "open"
        or not row["open"]
        or row["state"] not in (review, human, rework)
    ):
        return
    previous = latest(pr, "QA")
    if scheduled:
        if (
            row["state"] == review
            and previous.startswith(f"AI QA {sha} QA review\nVerdict pass.")
            and ci(pr, sha) != "pending"
        ):
            decide(
                b,
                n,
                pr,
                sha,
                "pass",
                "Reconciled prior QA pass for this head. See earlier run for tests and review.",
            )
        if (row["state"] != review or previous.startswith(f"AI QA {sha} ")
                or ci(pr, sha) != "success"):
            return
    if row["state"] == rework and previous.startswith(f"AI QA {sha} "):
        return
    if not current(pr, n, sha):
        return
    b.move(n, review)
    if automatic_signal:
        # Leave competing heads to scheduled selection, which checks live CI.
        now = datetime.now(timezone.utc)
        key = rank((n, row), now)
        if any(other["open"] and other["state"] == review
               and rank((number, other), now) < key
               for number, other in b.items.items()):
            return
    issue = api(f"issues/{n}")
    Path("task.txt").write_text(json.dumps([issue["title"], issue["body"]]))
    output(issue=n, pr=pr, sha=sha, parent=p["base"]["sha"])
    return True


def prepare(b, event):
    scheduled = env["GITHUB_EVENT_NAME"] == "schedule"
    if scheduled:
        pulls = pages("pulls?state=open")
    else:
        run = event["workflow_run"]
        match = re.fullmatch(r"AI QA PR ([1-9][0-9]*)", run["display_title"])
        if not match or run["event"] not in ("workflow_dispatch", "pull_request"):
            return
        if (
            run["event"] == "workflow_dispatch"
            and run["head_branch"] != event["repository"]["default_branch"]
        ):
            return
        pulls = [api("pulls/" + match[1])]
    if scheduled:
        now = datetime.now(timezone.utc)

        def qa_key(p):
            n = identify(p)
            row = b.items.get(n)
            if row and row["open"] and row["state"] == review:
                return rank((n, row), now)
            return (4,)

        pulls = sorted(pulls, key=qa_key)
    for p in pulls:
        if (
            not scheduled
            and run["event"] == "pull_request"
            and not p.get("merged_at")
            and (
                p["head"]["sha"] != run["head_sha"]
                or p["head"]["ref"] != run["head_branch"]
            )
        ):
            continue
        if not identify(p):
            continue
        try:
            if inspect_pr(b, p, scheduled, not scheduled and run["event"] == "pull_request"):
                return
        except Exception:
            n = identify(p)
            if (
                n in b.items
                and b.items[n]["state"] == review
                and current(p["number"], n, p["head"]["sha"])
            ):
                b.move(n, blocked)
                comment(p["number"], "QA preparation failed")
            raise
        if not scheduled:
            return


def finish(b, n, pr, sha):
    if env["MODEL"] != "success":
        return decide(
            b,
            n,
            pr,
            sha,
            "error",
            f"Review job {env['MODEL']}, checks {env['TESTS']}. "
            f"Last check: {failure_stage()}. Inspect logs before retry.",
        )
    f = Path("input/result.json")
    if f.stat().st_size > 32000:
        raise ValueError("Oversized result")
    result = json.loads(f.read_text())
    if (
        result["verdict"] not in ("pass", "findings", "error")
        or not isinstance(result["evidence"], str)
        or not result["evidence"].strip()
    ):
        raise ValueError("Invalid review")
    if env["TESTS"] != "success" and result["verdict"] != "findings":
        result["verdict"] = "error"
    decide(
        b,
        n,
        pr,
        sha,
        result["verdict"],
        f"Regression suite, demos, web build and Chromium job: {env['TESTS']}.\n"
        + result["evidence"],
    )


def main(cmd):
    if cmd == "validate":
        entries = patch()
        if env.get("PR") == "0" and not any(
                category(PROJECT_NAME, e["path"], "added") == "test" for e in entries):
            raise ValueError("Missing regression test")
        git("checkout-index", "-af")
        return
    if cmd == "guard":
        check_budget(env["PARENT"] + "...HEAD")
        for line in (
            git("diff", "--raw", "--no-abbrev", "--no-renames", env["PARENT"] + "...HEAD")
            .decode()
            .splitlines()
        ):
            meta, path = line.split("\t")
            old, mode, old_oid, oid, status = meta.split()
            if old not in (":100644", ":000000"):
                raise ValueError("Mode change")
            validate(path, status, mode, git("cat-file", "blob", oid),
                     git("cat-file", "blob", old_oid) if status == "M" else b"")
        return
    env["BOT"] = json.load(
        urlopen(
            Request(
                "https://api.github.com/user",
                headers={"Authorization": "Bearer " + env["REPO_TOKEN"]},
            ),
            timeout=30,
        )
    )["login"]
    b = Board()
    event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
    if cmd == "plan":
        return plan(b, event)
    if cmd == "prepare":
        return prepare(b, event)
    n, pr, sha = int(env["ISSUE"]), int(env["PR"]), env["SHA"]
    if b.items[n]["state"] != (active if cmd == "publish" else review):
        return
    try:
        if cmd == "publish":
            publish(b, n, pr, sha)
        else:
            finish(b, n, pr, sha)
    except Exception:
        if not pr or current(pr, n, sha) or cmd == "publish":
            b.move(n, blocked)
            comment(
                pr or n, f"Automation failed during {cmd} for {sha}. Check job logs."
            )
        raise


if __name__ == "__main__":
    main(sys.argv[1])
