"""Path policy loaded only from the trusted controller checkout."""
import re

RULES = {
    "news-app": (r"frontend/(?:index\.html|src/.+\.(?:jsx?|tsx?|css))|backend-go/internal/(?:app|services|models|auth|httpapi)/.+\.go",
                 r"frontend/tests/.+\.test\.mjs|backend-go/internal/(?:app|services|models|auth|httpapi)/.+_test\.go"),
    "bankplanner": (r"frontend/(?:index\.html|src/.+\.(?:jsx?|tsx?|css)|assets/css/.+\.css)|backend/(?:api|application|domain|modules|shared|countries)/.+\.py|(?:crawler|normalizers|parsers)/.+\.py",
                    r"tests/(?:unit|integration)/(.+/)?test_\w+\.py|e2e/tests/.+\.spec\.ts"),
    "payment-rush": (r"payment_rush/.+\.py|web/.+\.(?:js|css|html)", r"tests/(?:.+/)?test_\w+\.py"),
}
DENY = re.compile(
    r"(?i)(?:^|[/_.-])(?:auth\w*|oauth\w*|login|sessions?|permissions?|roles?|"
    r"security|safe_network|"
    r"secrets?|credentials?|passwords?|config\w*|settings|env|db|database|migrations?|"
    r"deploy\w*|storage|infrastructure|billing|financial|calculat\w*|interest|eligibility|"
    r"regulat\w*|thresholds?|rates?|polic\w*|country|countries|rules?|"
    r"conftest|"
    r"test_controller|test_ai_automation|node_modules|agents|scripts|workflows?|"
    r"dependencies|vendor|setup|service.worker|sw)(?:$|[/_.-])"
)


def category(project, path, status):
    if (status not in ("added", "modified") or not isinstance(path, str)
            or len(path) > 200
            or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*(?:\.[a-zA-Z0-9_-]+)*", p)
                       for p in path.split("/"))):
        return None
    if project == "bankplanner" and status == "modified" and (
            path == "backend/infrastructure/storage.py" or re.fullmatch(
                r"backend/infrastructure/db/repositories/[a-z][a-z0-9_]*\.py", path)):
        # Existing application persistence adapters only; connections, schema and migrations remain protected.
        if not re.search(r"(?i)credential|secret|config|migration|token|password", path):
            return "app"
    if project == "payment-rush":
        if path in {"tests/test_profile_validation.py", "tests/test_packaging.py", "tests/test_terminal_pty.py"}:
            return None
        if status == "modified" and re.fullmatch(
            r"tests/test_ai_(?:incident_(?:followup|inspection|recovery)|keyboard_motion|browser_storage|profile_migration)\.py", path
        ):
            return "test"
    if DENY.search(path) or path == "backend-go/internal/httpapi/legacy_proxy.go":
        return None
    app, test = RULES[project]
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

# Application proposals are review-only. Credential and execution boundaries
# remain protected even when a ticket explicitly asks for a sensitive change.
LARGE_EXISTING = {
    "bankplanner": {"crawler/runtime.py": 600000, "frontend/src/app.js": 400000},
    "news-app": {"frontend/src/App.jsx": 450000},
    "payment-rush": {},
}
CREDENTIAL_ACCESS = re.compile(
    r"(?i)OPENAI_API_KEY|AI_(?:SOURCE_REPO|REPO|PROJECT)_TOKEN|github_token|"
    r"\bos\s*\.\s*(?:environ|getenv|lookupenv|readfile|open|system|popen)\b|"
    r"\b(?:getenv|lookupenv)\s*\(|\bprocess\s*\.\s*env\b|"
    r"\b(?:subprocess|child_process|exec\.Command)\b|"
    r"(?:\.env\b|/run/secrets/|\.ssh/|\.aws/)"
)
# Detect common literal secret formats as well as private keys.
LITERAL_SECRET = re.compile(
    r"(?i)(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_-]{18,}|"
    r"BEGIN [A-Z ]*PRIVATE KEY|AKIA[A-Z0-9]{16}"
)


def existing_limit(project, path, normal):
    return LARGE_EXISTING[project].get(path, normal)


def validate_content(project, path, status, before, after, normal=200000):
    if not category(project, path, status):
        raise ValueError("Protected path")
    limit = normal
    if status == "modified" and before and path in LARGE_EXISTING[project]:
        # Only named existing monoliths; cap growth and total size.
        limit = min(existing_limit(project, path, normal), max(normal, len(before) + 20000))
    if len(after) > limit or b"\0" in after:
        raise ValueError("Invalid blob")
    old, new = before.decode(), after.decode()
    if LITERAL_SECRET.search(new):
        raise ValueError("Possible literal credential")
    import difflib
    old_lines, new_lines = old.splitlines(), new.splitlines()
    delta = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, a, b, c, d in delta.get_opcodes():
        if tag != "equal" and any(CREDENTIAL_ACCESS.search(line)
                                  for line in old_lines[a:b] + new_lines[c:d]):
            raise ValueError("Credential access")
