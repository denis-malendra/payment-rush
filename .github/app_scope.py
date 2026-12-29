"""Path policy loaded only from the trusted controller checkout."""
import re

RULES = {
    "news-app": (r"frontend/src/.+\.(?:jsx?|tsx?|css)|backend-go/internal/(?:app|services|models)/.+\.go",
                 r"frontend/tests/.+\.test\.mjs|backend-go/internal/(?:app|services|models)/.+_test\.go"),
    "bankplanner": (r"frontend/(?:src/.+\.(?:jsx?|tsx?|css)|assets/css/.+\.css)|backend/(?:api|application|domain)/.+\.py",
                    r"tests/(?:unit|integration)/(.+/)?test_\w+\.py|e2e/tests/.+\.spec\.ts"),
    "payment-rush": (r"payment_rush/.+\.py|web/.+\.(?:js|css|html)", r"tests/(?:.+/)?test_\w+\.py"),
}
DENY = re.compile(
    r"(?i)(?:^|[/_.-])(?:auth\w*|oauth\w*|login|sessions?|security|permissions?|roles?|"
    r"secrets?|tokens?|credentials?|passwords?|config\w*|settings|env|db|database|migrations?|"
    r"deploy\w*|storage|infrastructure|billing|financial|calculat\w*|interest|eligibility|"
    r"regulat\w*|thresholds?|rates?|polic\w*|country|countries|rules?|conftest|"
    r"test_controller|test_ai_automation|node_modules|agents|scripts|workflows?|"
    r"dependencies|vendor|setup|service.worker|sw|admin|middleware)(?:$|[/_.-])"
)


def category(project, path, status):
    if (status not in ("added", "modified") or not isinstance(path, str)
            or len(path) > 200 or DENY.search(path)
            or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*(?:\.[a-zA-Z0-9_-]+)*", p)
                       for p in path.split("/"))):
        return None
    app, test = RULES[project]
    if project == "payment-rush":
        if path in {"tests/test_profile_validation.py", "tests/test_packaging.py", "tests/test_terminal_pty.py"}:
            return None
        if status == "modified" and re.fullmatch(
            r"tests/test_ai_(?:incident_(?:followup|inspection|recovery)|keyboard_motion)\.py", path
        ):
            return "test"
    if re.fullmatch(r"tests/test_ai_[a-z0-9_]+\.py", path):
        return "test" if status == "added" and project != "news-app" else None
    if re.fullmatch(test, path):
        return "test"
    if re.fullmatch(r"docs/.+\.md", path):
        return "doc"
    if re.fullmatch(app, path):
        return "app"
    return None


def budget(files):
    if not 1 <= len(files) <= 15 or len({f["filename"].lower() for f in files}) != len(files):
        raise ValueError("Expected 1-15 distinct files")
    if sum(f["additions"] + f["deletions"] for f in files) > 1000:
        raise ValueError("Change exceeds 1000 lines")
