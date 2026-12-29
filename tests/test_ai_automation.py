"""Offline tests for the trusted Actions controller."""

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch, call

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
        for query in (fields, items):
            self.assertIn("... on ProjectV2Owner {projectV2(", query)
            depth = 0
            for char in query:
                depth += (char == "{") - (char == "}")
                self.assertGreaterEqual(depth, 0)
            self.assertEqual(depth, 0)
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


@patch.object(ai, "repo", "org/repo")
class Dispatch(unittest.TestCase):
    def setUp(self):
        self.items = {
            i: {
                "state": ai.ready,
                "open": True,
                "priority": {"name": f"P{i}"},
                "estimate": 1,
            }
            for i in range(1, 7)
        }

    def test_write_sizing(self):
        board = object.__new__(ai.Board)
        board.id, board.sizing, board.sizes = "p", {"Estimate": "e", "Size": "s"}, {"M": "m"}
        board.items = {1: {"id": "i", "size": "M"}, 2: {"id": "j", "estimate": 3}}
        responses = [{"data": {"updateProjectV2ItemFieldValue": {"projectV2Item": {"id": i}}}}
                     for i in ("i", "j")]
        with patch.object(ai, "Board", return_value=board), patch.object(
            ai, "api", side_effect=responses
        ) as send:
            board.fill(1, "estimate", 3)
            board.fill(2, "size", "M")
            self.assertEqual([c.args[1]["variables"]["v"] for c in send.call_args_list],
                             [{"number": 3}, {"singleSelectOptionId": "m"}])
            with self.assertRaises(ValueError):
                board.fill(1, "estimate", 5)

    def test_ready_sizing(self):
        with patch.object(ai, "selection_note") as note, patch.object(
            ai, "api", return_value=[{"name": "ai-blocked"}]
        ):
            for size, points in [("XS", 1), ("S", 2), ("M", 3), ("L", 5), ("XL", 8)]:
                for key, value in [("size", size), ("estimate", points)]:
                    row = dict(size=size, estimate=points)
                    row[key] = None
                    board = Mock(items={1: row})
                    self.assertEqual(ai.prepare_size(board, 1, False), points <= 5)
                    board.fill.assert_not_called()
                    board.move.assert_not_called()
                    self.assertEqual(ai.prepare_size(board, 1, True), points <= 5)
                    board.fill.assert_called_once_with(1, key, value)
                    if points == 8:
                        note.assert_called_with(1, "Pickup blocked. " + ai.SPLIT, True)
                        board.move.assert_called_once_with(1, "Blocked")
                    else:
                        board.move.assert_not_called()
            for row in [{}, dict(size="S", estimate=3), dict(estimate=4), dict(estimate=True)]:
                board = Mock(items={1: row})
                self.assertFalse(ai.prepare_size(board, 1, True))
                board.fill.assert_not_called()
                board.move.assert_called_once_with(1, "Blocked")

    def test_priority_and_eligibility(self):
        self.items[1]["open"] = False
        self.items[2]["state"] = ai.active
        prs = [{"head": {"ref": ai.branch(3)}, "title": "Fix", "body": "Closes #4"}]
        self.items[6]["priority"] = {"name": "P0"}
        self.assertEqual(list(ai.candidates(self.items, prs)), [6, 5])

    @patch.dict(os.environ, GITHUB_EVENT_NAME="workflow_dispatch", DRY="true")
    @patch.object(ai, "api")
    @patch.object(ai, "ref", side_effect=["claimed", None])
    @patch.object(ai, "comment")
    def test_preview_skips_claim_no_writes(self, comment, ref, api):
        api.side_effect = [[], [], [], {"state": "open", "title": "Play", "body": ""}]
        b = Mock(items={1: self.items[1], 2: dict(self.items[2], size="M", estimate=None)})
        ai.plan(b, {})
        b.fill.assert_not_called()
        self.assertEqual(api.call_args.args, ("issues/2",))
        self.assertTrue(all(len(c.args) == 1 for c in api.call_args_list))
        b.move.assert_not_called()
        comment.assert_not_called()

    @staticmethod
    def evidence():
        return {
            "event": "cross-referenced",
            "created_at": "2026-01-01",
            "source": {"issue": {
                "number": 45, "state": "closed", "body": "Closes #1\r\n\r\nChanges",
                "repository_url": "https://api.github.com/repos/org/repo",
                "pull_request": {"merged_at": "2026-01-02", "html_url": "https://github.com/org/repo/pull/45"},
            }},
        }

    def test_timeline_requires_pr_and_accepts_closed_unmerged(self):
        event = self.evidence()
        source = event["source"]["issue"]
        source["pull_request"]["merged_at"] = None
        self.assertEqual(ai.timeline_pr([event]), "https://github.com/org/repo/pull/45")
        self.assertIsNone(ai.timeline_pr(["unexpected timeline data"]))
        del source["pull_request"]
        self.assertIsNone(ai.timeline_pr([event]))

    @patch.object(ai, "repo", "org/repo")
    @patch.object(ai, "latest", return_value="")
    @patch.object(ai, "comment")
    @patch.object(ai, "api")
    def test_completion_and_preview(self, api, comment, latest):
        b = Mock(items={1: self.items[1]})
        for live in (False, True):
            api.side_effect = [[], [self.evidence()], {
                "merged_at": "2026-01-02", "base": {"ref": ai.base}
            }]
            self.assertIsNone(ai.select_ready(b, live))
            if not live:
                comment.assert_not_called()
                b.move.assert_not_called()
        b.move.assert_called_once_with(1, ai.done)
        comment.assert_called_once_with(
            1, "The issue was treated in https://github.com/org/repo/pull/45."
        )

    @patch.object(ai, "latest", return_value="")
    @patch.object(ai, "comment")
    @patch.object(ai, "ref", side_effect=["claimed", None, None, None])
    @patch.object(ai, "api")
    @patch.object(ai, "pages")
    def test_skip_reasons_and_one_selection(self, pages, api, ref, comment, latest):
        pr = {"number": 7, "head": {"ref": "feature"}, "title": "Fix #1", "body": ""}
        event = self.evidence()
        event["source"]["issue"]["state"] = "open"
        issue = {"title": "Play", "state": "open", "body": ""}
        def page_response(path):
            if path == "pulls?state=all":
                return iter([pr])
            if path == "issues/2/timeline":
                return iter([event])
            return iter([])
        pages.side_effect = page_response
        def api_response(path, data=None, method=None, project=None):
            if path.endswith("/labels"):
                return [{"name": "ai-blocked"}]
            if path == "issues/4":
                return dict(issue, body=".github/codex/pipeline.py")
            return issue
        api.side_effect = api_response
        b = Mock(items=self.items)
        self.assertEqual(ai.select_ready(b, True), 5)
        notes = dict(c.args for c in comment.call_args_list)
        for n, reason in [(1, "/pull/7."), (2, "/pull/45."), (3, "claim branch"),
                          (4, "protected"), (6, "Waiting")]:
            self.assertIn(reason, notes[n])
        self.assertNotIn(5, notes)
        self.assertEqual(
            b.move.call_args_list,
            [
                call(1, ai.done),
                call(2, ai.done),
                call(3, "Blocked"),
                call(4, "Blocked"),
            ],
        )
        latest.return_value = notes[6] + "\n\n[Run evidence](url)"
        comment.reset_mock()
        ai.selection_note(6, notes[6].split(" — ")[1], True)
        comment.assert_not_called()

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
    @patch.dict(ai.env, AUTO="false", MAXIMUM="2")
    @patch.dict(ai.env, PROMOTION_FIRST_PR="")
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

    @patch.dict(ai.env, PROMOTION_FIRST_PR="20", AUTO="false", MAXIMUM="2")
    @patch.object(ai, "current", return_value=True)
    @patch.object(ai, "attempts", return_value=0)
    @patch.object(ai, "comment")
    @patch.object(ai, "ci", return_value="success")
    @patch.object(ai, "merge_development")
    def test_direct_review_keeps_development_open(self, merge, *_):
        self.assertFalse(ai.direct_review(19))
        board = Mock(items={1: {"state": ai.review}})
        ai.decide(board, 1, 20, "abc", "pass", "evidence")
        merge.assert_not_called()
        board.move.assert_called_once_with(1, ai.human)

    @patch.dict(ai.env, AUTO="true", MAXIMUM="2")
    @patch.object(ai, "current", return_value=True)
    @patch.object(ai, "attempts", return_value=0)
    @patch.object(ai, "comment")
    @patch.object(ai, "api")
    def test_automatic_rework_dispatch(self, api, *_):
        board = Mock(items={1: {"state": ai.review}})
        ai.decide(board, 1, 2, "abc", "findings", "evidence")
        board.move.assert_called_once_with(1, ai.rework)
        api.assert_called_once_with(
            "dispatches",
            {"event_type": "ai-rework", "client_payload": {"pr": 2, "sha": "abc"}},
        )

    @patch.dict(ai.env, MODEL="success", TESTS="failure")
    @patch.object(ai, "patch")
    @patch.object(ai, "comment")
    def test_failed_checks_block_publication(self, comment, read_patch):
        board = Mock()
        ai.publish(board, 14, 0, "abc")
        read_patch.assert_not_called()
        board.move.assert_called_once_with(14, ai.blocked)
        self.assertIn("tests=failure", comment.call_args.args[1])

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
    def test_existing_game_tests(self):
        ai.validate("tests/test_ai_keyboard_motion.py", "M", "100644", b"assert True")
        ai.validate("tests/test_game.py", "M", "100644", b"assert True")
        for path in ("tests/test_ai_automation.py", "tests/test_profile_validation.py", "backend/main.py"):
            with self.assertRaises(ValueError):
                ai.validate(path, "M", "100644", b"data")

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
