"""Offline tests for the trusted Actions controller."""

import importlib.util
import json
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


@patch.dict(
    os.environ,
    PROJECT_TOKEN="fake-project",
    REPO_TOKEN="fake-repo",
    OWNER="example",
    NUMBER="4",
)
class ProjectsAPI(unittest.TestCase):
    @patch.object(ai, "urlopen")
    def test_board_queries_and_move(self, urlopen):
        def page(field, node):
            connection = {"nodes": [node], "pageInfo": {"hasNextPage": False}}
            project = {"id": "p", field: connection}
            return {"data": {"repositoryOwner": {"projectV2": project}}}

        status = {
            "id": "s",
            "name": "Status",
            "options": [{"id": name, "name": name} for name in ai.states],
        }
        item = {
            "id": "i",
            "isArchived": False,
            "status": {"name": ai.ready},
            "priority": {"number": 0},
            "content": {
                "__typename": "Issue",
                "number": 5,
                "state": "OPEN",
                "repository": {"nameWithOwner": ai.repo},
            },
        }
        urlopen.return_value.__enter__.return_value.read.side_effect = [
            json.dumps(page("fields", status)),
            json.dumps(page("items", item)),
            "{}",
        ]
        board = ai.Board()
        self.assertEqual(ai.rank((5, board.items[5]))[0], 0)
        board.move(5, ai.active)
        fields, items, move = [
            json.loads(call.args[0].data)["query"] for call in urlopen.call_args_list
        ]
        self.assertIn("ProjectV2SingleSelectField", fields)
        self.assertEqual(items.count("ProjectV2ItemFieldNumberValue{number}"), 2)
        self.assertNotIn("ProjectV2ItemFieldNumber{", items)
        self.assertIn("ProjectV2ItemFieldSingleSelectValue{name}", items)
        self.assertIn("updateProjectV2ItemFieldValue", move)

    @patch.object(ai, "urlopen")
    def test_graphql_error_excludes_untrusted_text(self, urlopen):
        errors = [
            {
                "message": "Bearer fake-project\n::warning::fake-repo",
                "extensions": {"code": "undefinedType"},
                "locations": [{"line": 3, "column": 7}],
            },
            {"type": "fake-repo", "path": ["fake-project"]},
        ]
        urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(
            {"errors": errors, "data": None}
        )
        with self.assertRaises(RuntimeError) as caught:
            list(ai.connection("items", "id"))
        self.assertEqual(
            str(caught.exception),
            "Projects items GraphQL error: undefinedType at line 3, column 7, unknown error",
        )

    @patch.object(ai, "urlopen")
    def test_http_error_omits_reason_and_url(self, urlopen):
        urlopen.side_effect = ai.HTTPError("fake-project", 403, "fake-repo", {}, None)
        with self.assertRaisesRegex(RuntimeError, "^Projects fields HTTP 403$"):
            list(ai.connection("fields", "id"))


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
    @patch.dict(os.environ, BOT="bot")
    @patch.object(ai, "repo", "org/repo")
    @patch.object(ai, "base", "main-dev")
    @patch.object(ai, "latest", return_value="AI implementation head abc — passed")
    @patch.object(ai, "api")
    def test_development_merge(self, api, latest):
        threads = {"nodes": [], "pageInfo": {"hasNextPage": False}}
        review = {"reviewThreads": threads, "reviewDecision": None}
        repository = {"defaultBranchRef": {"name": "main"}, "pullRequest": review}
        query = {"data": {"repository": repository}}
        pull = {
            "base": {"ref": "main-dev"},
            "head": {"repo": {"full_name": "org/repo"}, "ref": ai.branch(1), "sha": "abc"},
            "user": {"login": "bot"},
            "body": "Closes #1\n\nAI implementation abc",
            "state": "open",
            "draft": False,
            "mergeable_state": "clean",
        }
        for obj, change in [
            (pull, {"base": {"ref": "main"}}),
            (pull, {"head": dict(pull["head"], sha="changed")}),
            (pull, {"draft": True}),
            (pull, {"mergeable_state": "blocked"}),
            (pull, {"state": "closed"}),
            (repository, {"defaultBranchRef": {"name": "main-dev"}}),
            (review, {"reviewDecision": "CHANGES_REQUESTED"}),
            (review, {"reviewDecision": "REVIEW_REQUIRED"}),
            (threads, {"nodes": [{"isResolved": False}]}),
            (threads["pageInfo"], {"hasNextPage": True}),
        ]:
            with self.subTest(change=change), patch.dict(obj, change):
                api.side_effect = [query, pull]
                self.assertFalse(ai.merge_development(1, 2, "abc"))
        api.reset_mock()
        with patch.object(ai, "base", "main"):
            self.assertFalse(ai.merge_development(1, 2, "abc"))
        latest.return_value = "AI implementation head old — passed"
        self.assertFalse(ai.merge_development(1, 2, "abc"))
        api.assert_not_called()
        latest.return_value = "AI implementation head abc — passed"
        api.side_effect = [query, pull, {"merged": True}]
        self.assertTrue(ai.merge_development(1, 2, "abc"))
        api.assert_called_with(
            "pulls/2/merge", {"sha": "abc", "merge_method": "merge"}, "PUT"
        )

    @patch.object(ai, "current", return_value=True)
    @patch.object(ai, "attempts", return_value=0)
    @patch.object(ai, "comment")
    @patch.object(ai, "ci")
    @patch.object(ai, "merge_development")
    def test_only_confirmed_merge_completes_review(self, merge, ci, *_):
        b = Mock(items={1: {"state": ai.review}})
        for verdict, checks in [("findings", "success"), ("pass", "pending"), ("pass", "failed")]:
            ci.return_value = checks
            ai.decide(b, 1, 2, "abc", verdict, "evidence")
        merge.assert_not_called()
        ci.return_value = "success"
        for merged, state in [(False, ai.human), (True, ai.done)]:
            merge.return_value = merged
            ai.decide(b, 1, 2, "abc", "pass", "evidence")
            b.move.assert_called_with(1, state)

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
