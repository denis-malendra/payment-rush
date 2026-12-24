import json
from pathlib import Path
import tempfile
import unittest

from payment_rush.browser import BrowserSession
from payment_rush.storage import load_profile


class ProfileMigrationTests(unittest.TestCase):
    def test_migration_with_mixed_history_survives_browser_round_trip(self):
        row = {"mode": "arcade", "difficulty": "normal"}
        raw = json.dumps({
            "best": {"arcade:normal": 450},
            "achievements": ["daily", None, "first_shift"],
            "career_completed": [1, {}, 2],
            "career_unlocked": 3,
            "history": [
                dict(row, score=12, accuracy=99.9),
                None,
                dict(row, score=13, accuracy=10**350, availability=-0.1,
                     duration_seconds=86400.1),
                dict(row, score=14, accuracy=100, availability=0),
            ],
        })
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "profile.json").write_text(raw, encoding="utf-8")
            (root / "scores.json").write_text('{"normal": 500}', encoding="utf-8")
            disk = load_profile(root)

        self.assertEqual(disk["best"], {"arcade:normal": 500})
        session = BrowserSession()
        self.assertTrue(session.import_profile(raw))
        browser = json.loads(session.export_profile())
        self.assertEqual(browser["best"], {"arcade:normal": 450})
        for profile in (disk, browser):
            self.assertEqual(profile["career_completed"], [1, 2])
            self.assertEqual(profile["career_unlocked"], 3)
            self.assertEqual(profile["achievements"], ["first_shift"])
            self.assertEqual(profile["legacy_achievements"], ["daily"])
            rows = profile["history"]
            self.assertEqual([(r["score"], r["accuracy"]) for r in rows],
                             [(12, 99.9), (13, 0), (14, 100)])
            self.assertEqual(rows[1]["availability"], 100)
            self.assertEqual(rows[1]["duration_seconds"], 0)
            self.assertEqual(rows[2]["availability"], 0)

        self.assertTrue(session.import_profile(json.dumps(disk)))
        self.assertEqual(json.loads(session.export_profile()), disk)
