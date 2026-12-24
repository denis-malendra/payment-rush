import json
from pathlib import Path
import tempfile
import unittest

from payment_rush.browser import BrowserSession
from payment_rush.storage import HISTORY_LIMIT, load_profile, validate_profile


class ProfileValidationTests(unittest.TestCase):
    def test_partial_corruption_preserves_progress_on_disk_and_in_browser(self):
        row = {"mode": "arcade", "difficulty": "normal", "score": 123}
        progress = {
            "career_completed": [1], "career_unlocked": 2,
            "achievements": ["first_shift"], "best": {"arcade:normal": 456},
        }
        for bad in (10**350, "oversized", None, [], {}, True, "99", float("inf"), float("nan")):
            with self.subTest(value=bad), tempfile.TemporaryDirectory() as directory:
                history = [
                    dict(row, accuracy=bad, availability=bad, duration_seconds=bad),
                    None, dict(row, difficulty=[]), dict(row, difficulty={}),
                    dict(row, accuracy=100, availability=0, duration_seconds=86400),
                ]
                raw = json.dumps(dict(progress, history=history))
                if bad == "oversized":
                    raw = raw.replace('"oversized"', '9' * 5000)
                (Path(directory) / "profile.json").write_text(raw, encoding="utf-8")
                profile = load_profile(directory)
                session = BrowserSession()
                self.assertTrue(session.import_profile(raw))
                self.assertEqual(json.loads(session.export_profile()), profile)
                for key, value in progress.items():
                    self.assertEqual(profile[key], value)
                repaired, valid = profile["history"]
                self.assertEqual(repaired["score"], 123)
                for key, default, boundary in (("accuracy", 0, 100),
                                               ("availability", 100, 0),
                                               ("duration_seconds", 0, 86400)):
                    self.assertEqual(repaired[key], default)
                    self.assertEqual(valid[key], boundary)

    def test_invalid_rows_do_not_displace_valid_history(self):
        row = {"mode": "arcade", "difficulty": "normal"}
        history = [None] + [dict(row, score=i) for i in range(HISTORY_LIMIT + 1)]
        profile = validate_profile({"history": history})
        self.assertEqual([r["score"] for r in profile["history"]], list(range(HISTORY_LIMIT)))
