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

    def test_replay_seed_preserves_difficulty_and_seed(self):
        s = BrowserSession()
        s.key("d")
        self.assertEqual(s.diff, "hard")
        s.key("1")
        s.key("enter")
        self.assertEqual(s.g.mode, "arcade")
        self.assertEqual(s.g.difficulty, "hard")
        seed = s.g.seed
        s.key("q")
        s.key("r")
        self.assertEqual(s.g.seed, seed)
        self.assertEqual(s.g.difficulty, "hard")

    def test_menu_ignores_five_and_six_and_completes_timed_run_once(self):
        s = BrowserSession()
        s.key("5")
        s.key("6")
        self.assertEqual(s.menu_entry, "arcade")
        s.key("enter")
        s.g.tick = s.g.duration - 1
        s.tick(.1)
        self.assertEqual(s.state, "results")
        self.assertEqual(s.profile["stats"]["runs"], 1)
        s.tick(.25)
        self.assertEqual(s.profile["stats"]["runs"], 1)

    def test_sandbox_does_not_record(self):
        s = BrowserSession()
        s.key("3")
        s.key("enter")
        self.assertEqual(s.g.mode, "sandbox")
        s.key("q")
        self.assertEqual(s.profile["stats"]["runs"], 0)

    def test_structured_schema_v2_and_no_hidden_outcome_leak(self):
        s = BrowserSession()
        menu = self.frame(s)
        self.assertEqual(menu["schema_version"], 2)
        self.assertEqual(menu["view"]["mode"], "arcade")
        s.key("enter")
        g = s.g
        g.start_event("timeout")
        # Force an UNKNOWN payment and an in-flight payment
        p = g.queue[0]
        p.state, p.route_used, p.outcome_settled = "UNKNOWN", Route.STANDARD, True
        g.spawn()
        frame = self.frame(s)
        self.assertEqual(frame["schema_version"], 2)
        view = frame["view"]
        self.assertIn("broker", view)
        self.assertIn("liquidity", view)
        self.assertIn("lanes", view)
        self.assertIn("objectives", view)
        for q in view["queue"]:
            self.assertNotIn("outcome_settled", q)
        for f in view["flights"]:
            self.assertNotIn("unknown", f)
            self.assertNotIn("outcome_settled", f)

    def test_event_stream_drains_once_without_duplicates(self):
        s = BrowserSession()
        s.key("enter")
        first = self.frame(s)
        self.assertTrue(any(e["kind"] == "arrival" for e in first["events"]))
        second = self.frame(s)
        self.assertEqual(second["events"], [])

    def test_select_payment_by_stable_id(self):
        s = BrowserSession()
        s.key("enter")
        s.g.spawn()
        s.g.spawn()
        target = s.g.queue[-1]
        self.assertTrue(s.select_payment(target.id))
        self.assertEqual(s.g.selected.id, target.id)
        self.assertFalse(s.select_payment(999999))

    def test_browser_ops_keys_and_results_report(self):
        s = BrowserSession()
        s.key("enter")
        s.g.start_event("gateway")
        s.key("b")
        self.assertIsNotNone(s.g.breaker_lane)
        s.g.liquidity = 40
        s.key("v")
        self.assertEqual(s.g.liquidity, 100)
        s.key("q")
        res = self.frame(s)
        self.assertEqual(res["state"], "results")
        self.assertIn("report", res["view"])
        self.assertIn("grade", res["view"]["report"])
        self.assertEqual(len(res["view"]["table_rows"]), 10)

    def test_browser_profile_export_import_and_clear_history(self):
        s = BrowserSession()
        s.set_persistence(True)
        rev0 = s.profile_revision
        s.key("1")  # Arcade
        s.key("enter")
        s.g.queue = []
        s.g.score = 420
        s.g.tick = s.g.duration - 1
        s.tick(.1)  # Complete & record
        self.assertEqual(s.state, "results")
        self.assertGreater(s.profile_revision, rev0)
        self.assertIn("Saved locally in this browser", s.save_status)
        exported = s.export_profile()

        # Import into a fresh session (simulating page reload)
        s2 = BrowserSession()
        s2.set_persistence(True)
        self.assertTrue(s2.import_profile(exported))
        self.assertFalse(s2.import_profile("not valid json"))
        s2.key("l")
        rec = self.frame(s2)
        self.assertEqual(len(rec["view"]["history"]), 1)
        self.assertEqual(rec["view"]["history"][0]["score"], 420)
        self.assertEqual(rec["view"]["rows"][0]["score"], 420)
        self.assertIn("THIS BROWSER", "".join(rec["lines"]))

        # Clear saved data
        s2.clear_profile()
        rec_after = self.frame(s2)
        self.assertEqual(rec_after["view"]["history"], [])
        self.assertEqual(rec_after["view"]["rows"], [])

    def test_ascii_menu_sections_and_viewport_sizing(self):
        from payment_rush import ui
        s = BrowserSession()
        compact = [ui.plain(ln) for ln in self.frame(s)["lines"]]
        self.assertLessEqual(len(compact), ui.MIN_ROWS)
        self.assertIn("  GAME MODES", compact)
        self.assertIn("  GAME SETTINGS", compact)
        self.assertIn("  DISCLAIMER", compact)
        self.assertIn("  All payments are fictional. No connection to banking systems.", compact)
        self.assertIn("  DEVELOPED BY: Denis Malendra", compact)
        self.assertFalse(any("[Q] Quit" in ln for ln in compact))

        s.set_ascii_viewport(100, 30)
        spacious = [ui.plain(ln) for ln in self.frame(s)["lines"]]
        self.assertLessEqual(len(spacious), 30)
        self.assertIn("  GAME MODES", spacious)
        self.assertIn("  [A]     Achievements: 0/10", spacious)
        self.assertIn("  [T]     Theme: classic", spacious)
        self.assertIn("  [V]     Display: AUTO", spacious)
        self.assertFalse(any("[Q] Quit" in ln for ln in spacious))


if __name__ == "__main__":
    unittest.main()
