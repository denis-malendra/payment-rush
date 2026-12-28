import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import promote as p


class Policy(unittest.TestCase):
    def setUp(self):
        self.pr = dict(number=4, title="Implement issue #14", state="open", draft=False,
                       head=dict(ref="codex/ai-issue-14",sha="new",repo=dict(full_name=p.REPO)),
                       base=dict(ref="main-dev",sha="base"),comments=1,changed_files=1,html_url="example")
        self.good = dict(user=dict(login="qa"),body="AI QA new Human review\nVerdict pass. CI success.\n")

    def test_application_scope(self):
        check = p.scope["category"]
        for project, path in (("news-app", "backend-go/internal/app/source_jobs.go"),
                              ("bankplanner", "backend/application/bank_profiles.py"),
                              ("payment-rush", "payment_rush/browser.py")):
            self.assertEqual(check(project, path, "modified"), "app")
            for bad in ("web/../app.js", ".github/actions/run.py", "docs/AGENTS.md",
                        "backend/api/auth.py", "backend/domain/interest_rates.py",
                        "backend-go/internal/app/auth_routes.go", "payment_rush/storage.py"):
                self.assertIsNone(check(project, bad, "added"))
            self.assertIsNone(check(project, path, "removed"))
        with self.assertRaises(ValueError):
            p.scope["budget"]([dict(filename="x", additions=1000, deletions=1)])

    def test_qa(self):
        self.assertTrue(p.verified(self.pr,[self.good],"qa"))
        self.assertFalse(p.verified(self.pr,[self.good],"other"))
        for text in ("AI QA new Rework", "AI QA old Human review\nVerdict pass. CI success.\n"):
            self.assertFalse(p.verified(self.pr,[dict(self.good,body=text)],"qa"))
        self.assertFalse(p.verified(self.pr,[self.good,dict(self.good,body="AI QA new Rework")],"qa"))

    def test_paths(self):
        self.assertFalse(p.allowed(dict(filename=".github/workflows/ci.yml",status="modified")))
        self.assertTrue(p.allowed(dict(filename="tests/test_ai_example.py",status="added")))

    @patch.dict(os.environ, QA_LOGIN="qa")
    def test_release(self):
        run = dict(head_branch="codex/ai-issue-14",head_sha="new",head_repository=dict(full_name=p.REPO),
                   pull_requests=[dict(number=4)],conclusion="success")
        rows = [self.pr,[self.good],dict(state="open",labels=[]),[],dict(workflow_runs=[run]),dict(workflow_runs=[run])]
        for base in ("base","different"):
            with patch.object(p,"api",side_effect=rows+[self.pr,{},dict(number=9,html_url="url"),{}]) as api, \
                 patch.object(p,"files_at",side_effect=[("base",[1]),(base,[1])]):
                if base != "base":
                    with self.assertRaises(ValueError):
                        p.propose(4)
                    self.assertFalse(any(len(c.args)>1 for c in api.call_args_list))
                else:
                    p.propose(4)
                    self.assertEqual(api.call_args_list[-2].args[1]["base"],"main")
                    self.assertEqual(api.call_args_list[-1].args[1]["reviewers"],[p.OWNER])


if __name__ == "__main__":
    unittest.main()
