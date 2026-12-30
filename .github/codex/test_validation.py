"""Exercise the same isolated validation command used by all three rounds."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ValidationTests(unittest.TestCase):
    def validate(self, path=None, content="ok"):
        controller = Path(__file__).resolve().with_name("pipeline.py")
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "source"
            subprocess.run(["git", "init", "-q", source], check=True)
            (root / "input").mkdir()
            patch = root / "input/change.patch"
            if path:
                patch.write_text(f"diff --git a/{path} b/{path}\nnew file mode 100644\n"
                                 f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+{content}\n")
            else:
                patch.write_text("invalid diff")
            output = root / "output"
            result = subprocess.run([sys.executable, "-I", controller, "validate"], cwd=root,
                                    env=dict(os.environ, GITHUB_OUTPUT=str(output), PR="0"),
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(path and (source / path).exists())
            return output.read_text()

    def test_bad_diff_and_whitespace(self):
        self.assertIn("patch integrity", self.validate())
        self.assertIn("patch integrity", self.validate("test.txt", "bad "))

    def test_protected_path(self):
        self.assertEqual(self.validate(".github/untrusted.py"),
                         "reason=scope - edit permitted application and test files only\n")
