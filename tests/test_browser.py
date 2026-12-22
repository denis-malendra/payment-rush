import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from payment_rush.browser import BrowserSession
from payment_rush.engine import MODES, Route


class BrowserSessionTests(unittest.TestCase):
    def frame(self, session):
        return json.loads(session.frame())

    def test_all_modes_and_visible_controls(self):
        for i, mode in enumerate(MODES, 1):
            s = BrowserSession()
            s.key(str(i))
            self.assertEqual(self.frame(s)["state"], "menu")
            s.key("enter")
            self.assertEqual(s.g.mode, mode)
            frame = self.frame(s)
            self.assertEqual(frame["state"], "game")
            self.assertTrue(any("INCOMING PAYMENTS" in line for line in frame["lines"]))
            self.assertTrue({"1","2","3","4","c","r","f","p"} <= {a[0] for a in frame["actions"]})
            s.key("q")
            self.assertEqual(s.state, "results")
            self.assertEqual(s.profile["stats"]["runs"], 0)

    def test_routing_uses_engine(self):
        s = BrowserSession()
        s.key("enter")
        g = s.g
        self.assertIsNotNone(g.selected)
        route = g.selected.route
        s.key({Route.INSTANT:"1", Route.STANDARD:"2", Route.REVIEW:"3", Route.REJECT:"4"}[route])
        for _ in range(20):
            s.tick(.1)
        self.assertGreater(g.correct, 0)
        self.assertEqual(g.wrong, 0)

    def test_pause_and_overlays_freeze_clock(self):
        s = BrowserSession()
        s.key("enter")
        for key in ("p","u","a","?"):
            s.key(key)
            before = s.g.tick
            s.tick(.25)
            self.assertEqual(s.g.tick, before)
            s.key("p" if key == "p" else "enter")
            s.tick(.25)
            self.assertGreater(s.g.tick, before)

    def test_records_and_progress_in_memory_only(self):
        with tempfile.TemporaryDirectory() as path, patch.dict(os.environ, {"PAYMENT_RUSH_DATA_DIR":path}):
            s = BrowserSession()
            s.key("2")
            s.key("enter")
            while s.state == "game":
                s.g.auto_action()
                s.tick(.1)
            self.assertTrue(s.g.won)
            self.assertEqual(s.profile["career_unlocked"], 2)
            self.assertEqual(s.profile["stats"]["runs"], 1)
            self.assertFalse(list(Path(path).iterdir()))
            s.key("enter")
            self.assertEqual(s.stage, 2)
            s.key("l")
            self.assertIn("SESSION ONLY", "".join(self.frame(s)["lines"]))
            self.assertEqual(BrowserSession().profile["stats"]["runs"], 0)

    def test_daily_fixed_and_replay_seed(self):
        s = BrowserSession()
        s.key("d")
        s.key("5")
        s.key("enter")
        self.assertEqual(s.g.difficulty, "normal")
        seed = s.g.seed
        s.key("q")
        s.key("r")
        self.assertEqual(s.g.seed, seed)

    def test_survival_finish_once(self):
        s = BrowserSession()
        s.key("3")
        s.key("enter")
        s.key("x")
        self.assertEqual(s.state, "results")
        self.assertEqual(s.profile["stats"]["runs"], 1)
        s.tick(.25)
        self.assertEqual(s.profile["stats"]["runs"], 1)

    def test_sandbox_does_not_record(self):
        s = BrowserSession()
        s.key("6")
        s.key("enter")
        s.key("q")
        self.assertEqual(s.profile["stats"]["runs"], 0)


if __name__ == "__main__":
    unittest.main()
