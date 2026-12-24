"""Offline tests for the trusted Actions controller."""

import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location(
    "controller", Path(__file__).resolve().parents[1] / ".github/codex/pipeline.py"
)
ai = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ai)


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.items = {
            i: {"state": ai.ready, "open": True, "priority": {"name": f"P{i}"}}
            for i in range(1, 7)
        }

    def test_priority_and_eligibility(self):
        self.items[1]["open"] = False
        self.items[2]["state"] = ai.active
        prs = [{"head": {"ref": ai.branch(3)}, "title": "Fix", "body": "Closes #4"}]
        self.items[6]["priority"] = {"name": "P0"}
        self.assertEqual(list(ai.candidates(self.items, prs)), [6, 5])

    @patch.dict(os.environ, GITHUB_EVENT_NAME="workflow_dispatch", DRY="true")
    @patch.object(ai, "api", return_value=[])
    @patch.object(ai, "ref", side_effect=["claimed", None])
    @patch.object(ai, "linked", return_value=False)
    def test_preview_skips_claim_no_writes(self, linked, ref, api):
        b = Mock(items=self.items)
        ai.plan(b, {})
        linked.assert_called_once_with(2)
        api.assert_called_once_with("pulls?state=open&per_page=100&page=1")
        b.move.assert_not_called()

    @patch.dict(os.environ, OWNER="example", NUMBER="4")
    def test_cursor(self):
        def page(cursor):
            return {
                "data": {
                    "repositoryOwner": {
                        "projectV2": {
                            "id": "p",
                            "items": {
                                "nodes": [1],
                                "pageInfo": {
                                    "hasNextPage": bool(cursor),
                                    "endCursor": cursor,
                                },
                            },
                        }
                    }
                }
            }

        with patch.object(ai, "api", side_effect=[page("next"), page(None)]) as api:
            self.assertEqual(len(list(ai.connection("items", "id"))), 2)
            self.assertEqual(api.call_args.args[1]["variables"]["cursor"], "next")

    def test_board_filters(self):
        fields = [
            {
                "name": "Status",
                "id": "s",
                "options": [{"name": s, "id": s} for s in ai.states],
            }
        ]

        def row(i, kind="Issue", repo="local"):
            return {
                "id": i,
                "content": {
                    "__typename": kind,
                    "repository": {"nameWithOwner": repo},
                    "number": i,
                    "state": "OPEN",
                },
                "isArchived": False,
                "status": {"name": ai.ready},
                "priority": None,
            }

        rows = [
            row(1),
            row(2, "PullRequest"),
            row(3, "DraftIssue"),
            row(4, repo="other"),
            dict(row(5), isArchived=True),
        ]
        with (
            patch.object(ai, "repo", "local"),
            patch.object(
                ai, "connection", side_effect=[[("p", fields)], [("p", rows)]]
            ),
        ):
            self.assertEqual(list(ai.Board().items), [1])


class Review(unittest.TestCase):
    def test_gate(self):
        for verdict, ci, auto, count, want in [
            ("pass", "pending", False, 0, ai.review),
            ("pass", "success", False, 0, ai.human),
            ("pass", "failed", False, 0, ai.blocked),
            ("error", "success", False, 0, ai.blocked),
            ("findings", "pending", False, 2, ai.rework),
            ("findings", "success", True, 1, ai.rework),
            ("findings", "success", True, 2, ai.blocked),
        ]:
            self.assertEqual(ai.transition(verdict, ci, auto, count, 2), want)

    @patch.object(ai, "api", return_value={"head": {"ref": "branch"}})
    @patch.object(ai, "pages")
    def test_ci_requires_both_workflows_current_head(self, pages, api):
        good = {
            "head_sha": "new",
            "pull_requests": [{"number": 3}],
            "status": "completed",
            "conclusion": "success",
        }
        pages.side_effect = [[good], [dict(good, head_sha="old")]]
        self.assertEqual(ai.ci(3, "new"), "pending")

    @patch.object(ai, "current", return_value=False)
    @patch.object(ai, "attempts", return_value=0)
    @patch.object(ai, "ci", return_value="success")
    @patch.object(ai, "comment")
    def test_stale_review_discarded(self, comment, *_):
        b = Mock()
        ai.decide(b, 1, 2, "old", "pass", "evidence")
        b.move.assert_not_called()
        comment.assert_not_called()

    @patch.object(ai, "identify", return_value=1)
    def test_merged(self, _):
        b = Mock(items={1: {}})
        ai.inspect_pr(
            b, {"number": 2, "head": {"sha": "a"}, "merged_at": "today"}, False
        )
        b.move.assert_called_once_with(1, ai.done)

    @patch.dict(os.environ, BOT="bot")
    @patch.object(ai, "repo", "org/repo")
    def test_identity(self):
        p = {
            "base": {"ref": ai.base},
            "head": {"repo": {"full_name": "org/repo"}, "ref": ai.branch(1)},
            "user": {"login": "bot"},
            "body": "Closes #1\n\nAI implementation abc",
        }
        self.assertEqual(ai.identify(p), 1)
        p["head"]["repo"]["full_name"] = "fork/repo"
        self.assertIsNone(ai.identify(p))


class Boundary(unittest.TestCase):
    def test_protected(self):
        for path in [
            "AGENTS.md",
            ".github/workflows/ci.yml",
            "tests/test_ai_existing.py",
            "payment_rush/storage.py",
            "scripts/build_web.py",
            "web/../AGENTS.md",
        ]:
            with self.assertRaises(ValueError):
                ai.validate(path, "M", "100644", b"data")
        with self.assertRaises(ValueError):
            ai.validate("web/app.js", "M", "120000", b"target")

    def test_real_patch(self):
        with tempfile.TemporaryDirectory() as d:
            previous = Path.cwd()
            try:
                os.chdir(d)
                Path("input").mkdir()
                Path("source/tests").mkdir(parents=True)

                def git(*args):
                    return subprocess.check_output(["git", "-C", "source", *args])

                git("init", "-q")
                git(
                    "-c",
                    "user.name=test",
                    "-c",
                    "user.email=test@example.org",
                    "commit",
                    "-qm",
                    "init",
                    "--allow-empty",
                )
                path = Path("source/tests/test_ai_example.py")
                path.write_text("pass\n")
                git("add", "-N", ".")
                Path("input/change.patch").write_bytes(git("diff", "HEAD"))
                git("restore", "--staged", str(path.relative_to("source")))
                path.unlink()
                ai.main("validate")
                self.assertEqual(path.read_text(), "pass\n")
            finally:
                os.chdir(previous)
