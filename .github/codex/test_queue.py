"""Run with python .github/codex/test_queue.py."""
import runpy
from datetime import datetime, timezone
from pathlib import Path

controller = runpy.run_path(str(Path(__file__).with_name("pipeline.py")))
now = datetime(2026, 6, 1, tzinfo=timezone.utc)


def key(n, p, due=None, points=None):
    row = dict(priority={"name": p}, deadline=due, estimate=points)
    if "ranked" in controller:
        row["priority"] = p
        return controller["rank"](n, row, now)
    return controller["rank"]((n, row), now)


assert key(8, "P0") < key(1, "P1", "2026-05-01")
assert key(8, "P3", "2026-05-31") < key(2, "P1", "2026-06-02")
assert key(8, "P2", "2026-06-04T00:00:00Z") < key(1, "P1")
assert key(8, "P2", "2026-06-04T00:00:01Z") > key(1, "P1")
assert key(8, "P2", points=1) < key(1, "P2", points=3)
assert key(1, "P1", points=8) < key(2, "P1", points=8) < key(1, "P1")
assert key(1, "P1") < key(2, "P1") < key(1, "P2") < key(1, "P3")
assert controller["assessment"]({})
assert controller["assessment"]({"estimate": 8})
assert not controller["assessment"]({"estimate": 5})


# Controller scope regression: sensitive application proposals are permitted;
# privileged paths, secret-bearing edits and oversized new files remain denied.
project = controller["PROJECT_NAME"]
scope = controller["scope"]
category = scope["category"]
allowed = {
    "bankplanner": ["backend/application/financial_engine.py", "backend/application/google_auth.py",
                    "backend/infrastructure/storage.py", "backend/infrastructure/db/repositories/products.py",
                    "crawler/runtime.py", "frontend/src/app.js"],
    "news-app": ["backend-go/internal/app/auth_routes.go", "backend-go/internal/auth/jwt.go",
                 "backend-go/internal/app/sources_feed.go", "frontend/src/App.jsx"],
    "payment-rush": ["payment_rush/engine.py", "web/app.js"],
}[project]
for path in allowed:
    assert category(project, path, "modified") == "app", path
for path in (".github/app_scope.py", "AGENTS.md", "backend/main.py", "crawler/safe_network.py",
             "backend/infrastructure/db/config.py", "backend-go/internal/config/config.go",
             "backend-go/internal/db/pool.go", "backend/infrastructure/db/migrations/env.py",
             "payment_rush/storage.py", "scripts/build_web.py", "tests/test_ai_automation.py",
             "web/../AGENTS.md"):
    assert category(project, path, "modified") is None, path

def denies(path, status, old, new, normal=200000):
    try:
        scope["validate_content"](project, path, status, old, new, normal)
    except ValueError:
        return
    raise AssertionError(f"Unexpectedly permitted {path}")

target = allowed[0]
scope["validate_content"](project, target, "modified", b"x = 1\n", b"x = 2\n")
denies(target, "modified", b"x = 1\n", b"x = os.environ['OPENAI_API_KEY']\n")
denies(target, "modified", b"x = os.environ['OPENAI_API_KEY']\n", b"x = 1\n")
denies(target, "modified", b"x = 1\n", b"x = 'ghp_" + b"A" * 36 + b"'\n")
denies(target, "added", b"", b"x" * 200001)
for path in scope["LARGE_EXISTING"][project]:
    original = b"# existing large file\n" * 10000
    scope["validate_content"](project, path, "modified", original, original + b"# refactor\n")
    denies(path, "added", b"", original)
