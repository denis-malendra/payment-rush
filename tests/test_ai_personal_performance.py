import io
import json
import os
import unittest
from unittest.mock import patch

from payment_rush import __main__ as game, ui
from payment_rush.browser import BrowserSession
from payment_rush.engine import DIFFICULTIES
from payment_rush.performance import summarize_performance
from payment_rush.storage import HISTORY_LIMIT, validate_profile
from payment_rush.terminal import Terminal


def run(**fields):
    return {"mode": "arcade", "difficulty": "normal", **fields}


class PersonalPerformanceTests(unittest.TestCase):
    def test_validated_history_groups_comparable_runs(self):
        profile = validate_profile({"history": [
            run(score=170, accuracy=95, availability=99, best_combo=5, grade="B"),
            run(mode="career", stage=2, score=900),
            run(ruleset="operations", score=310, accuracy=90, availability=98, best_combo=8, grade="A"),
            run(difficulty="hard", score=55),
            run(mode="career", stage=1, score=500),
            run(score=110, accuracy=75, availability=97, best_combo=6, grade="S"),
            run(ruleset="operations", score=350, accuracy=70, availability=94, best_combo=10, grade="D"),
            run(difficulty="easy", score="bad", availability=None, grade="bogus"),
            run(mode="daily", score=999),
            run(difficulty="invalid", score=999),
            {"mode": "arcade"},
            None,
        ]})
        summary = summarize_performance(profile["history"])
        self.assertEqual(summary["history_note"], "8 summarized / 9 retained shifts (limit 50).")
        groups = {group["label"]: group for group in summary["groups"]}
        self.assertEqual(groups["Arcade / Standard play / Normal"], {
            "label": "Arcade / Standard play / Normal", "samples": 2, "accuracy": "85.0%",
            "availability": "98.0%", "best_combo": 6, "best_grade": "S", "score_change": "+60",
        })
        self.assertEqual(groups["Arcade / Operations / Normal"], {
            "label": "Arcade / Operations / Normal", "samples": 2, "accuracy": "80.0%",
            "availability": "96.0%", "best_combo": 10, "best_grade": "A", "score_change": "-40",
        })
        self.assertEqual(groups["Arcade / Standard play / Easy"], {
            "label": "Arcade / Standard play / Easy", "samples": 1, "accuracy": "0.0%",
            "availability": "100.0%", "best_combo": 0, "best_grade": "C", "score_change": None,
        })
        for label in ("Arcade / Standard play / Hard", "Career 1 / Standard play / Normal",
                      "Career 2 / Standard play / Normal"):
            self.assertEqual(groups[label]["samples"], 1)
            self.assertIsNone(groups[label]["score_change"])

    def test_retention_and_clear_while_browser_saving_is_paused(self):
        session = BrowserSession()
        session.set_persistence(False)
        self.assertTrue(session.import_profile({"history": [run(score=i) for i in range(HISTORY_LIMIT, 0, -1)]}))
        session.key("enter")
        session.g.queue = []
        session.g.score = 90
        session.g.tick = session.g.duration - 1
        session.tick(0.1)
        session.key("enter")
        session.key("l")
        view = json.loads(session.frame())["view"]
        self.assertFalse(view["persistence_enabled"])
        self.assertEqual(view["performance"]["history_note"], "50 summarized / 50 retained shifts (limit 50).")
        self.assertEqual(view["performance"]["groups"][0]["samples"], HISTORY_LIMIT)
        self.assertEqual(view["performance"]["groups"][0]["score_change"], "+88")
        session.key("p")
        session.clear_profile()
        frame = json.loads(session.frame())
        self.assertEqual(frame["view"]["performance"], {
            "history_note": "0 summarized / 0 retained shifts (limit 50).", "groups": [],
        })
        self.assertIn("No Arcade or Career shifts", "\n".join(frame["lines"]))

    def test_compact_terminal_navigation_matches_browser_ascii(self):
        raw = {"history": [
            run(mode="career", stage=stage, difficulty=difficulty, best_combo=12, grade="A")
            for difficulty in DIFFICULTIES for stage in range(1, 9)
        ]}
        session = BrowserSession()
        session.set_persistence(True)
        session.import_profile(raw)
        session.key("l")
        session.key("p")
        first_page = json.loads(session.frame())
        session.key("down")
        second_page = json.loads(session.frame())

        output = io.StringIO()
        terminal = Terminal()
        with (
            patch.object(game, "load_profile", return_value=validate_profile(raw)),
            patch.object(game, "Terminal", autospec=True) as terminal_type,
            patch.object(game, "time", autospec=True),
            patch.object(terminal, "size", return_value=os.terminal_size((78, 25))),
            patch.object(terminal, "_read_keys", side_effect=[["l"], ["p"], ["down"], ["p"], ["\r"], ["q"]]),
            patch("sys.stdout", output),
        ):
            terminal_type.return_value.__enter__.return_value = terminal
            self.assertEqual(game.main(["--no-color"]), 0)

        _, first, second, records, menu = [
            ui.plain(frame.replace("\x1b[K", "").removesuffix("\x1b[J")).splitlines()
            for frame in output.getvalue().split("\x1b[H")[1:]
        ]
        for native, browser, page in ((first, first_page, 1), (second, second_page, 2)):
            expected = [ui.plain(line).replace("THIS BROWSER", "LOCAL ONLY") for line in browser["lines"]]
            self.assertEqual(native, expected)
            self.assertLessEqual(len(native), 25)
            self.assertTrue(all(len(line) <= 77 for line in native))
            self.assertIn(f"Page {page}/2", "\n".join(native))
        self.assertIn("Career 8 / Standard play / Hard", "\n".join(second))
        self.assertIn("PERSONAL RECORDS", "\n".join(records))
        self.assertIn("GAME MODES", "\n".join(menu))
