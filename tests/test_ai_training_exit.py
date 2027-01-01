"""Training regressions for terminal resizing and historical Daily records."""

from contextlib import redirect_stderr
from io import StringIO
import json
from os import terminal_size
import unittest
from unittest.mock import patch

from payment_rush import __main__ as cli, ui
from payment_rush.browser import BrowserSession
from payment_rush.storage import fresh
from payment_rush.terminal import Terminal
from payment_rush.tutorial import TrainingSession


class TrainingExitTests(unittest.TestCase):
    def test_engine_refusal_keeps_step_open_and_repeat_restores_fixture(self):
        training = TrainingSession()
        training.handle_key("6")
        starting_view = training.snapshot()
        game = training.game
        game.budget = 0
        tick = game.tick
        liquidity = game.liquidity

        self.assertEqual(training.handle_key("v"), "stay")
        refused = training.snapshot()
        self.assertEqual(refused["feedback_kind"], "warn")
        self.assertIn("Not enough credits", refused["feedback"])
        self.assertEqual(refused["prompt"], starting_view["prompt"])
        self.assertEqual((game.tick, game.liquidity, game.liquidity_rebalances), (tick, liquidity, 0))

        training.handle_key("x")
        self.assertEqual(training.snapshot(), starting_view)
        training.handle_key("v")
        self.assertEqual(training.snapshot()["feedback_kind"], "good")

    def test_terminal_pauses_training_and_can_exit_while_undersized(self):
        full = terminal_size((78, 25))
        small = terminal_size((77, 24))
        for exit_key in ("\x1b", "q"):
            with self.subTest(exit_key=exit_key):
                terminal = Terminal()
                profile = fresh()
                output = StringIO()
                frame_size = full
                frames = iter([
                    (full, []), (full, ["h"]), (full, ["n"]), (full, ["2"]),
                    (small, ["b"]), (full, []),
                    (small, [exit_key]), (full, []),
                    (full, ["n"]), (full, ["q"]), (full, ["q"]),
                ])

                def read_keys():
                    nonlocal pending_frame
                    keys = pending_frame[1]
                    pending_frame = next(frames, (full, ["q"]))
                    return keys

                def clock():
                    nonlocal frame_size
                    frame_size = pending_frame[0]
                    return 0

                pending_frame = next(frames)
                with (
                    patch.object(Terminal, "__enter__", autospec=True, return_value=terminal),
                    patch.object(Terminal, "__exit__", autospec=True),
                    patch.object(terminal, "_read_keys", autospec=True, side_effect=read_keys),
                    patch("payment_rush.terminal.shutil", autospec=True) as terminal_os,
                    patch("payment_rush.terminal.sys.stdout", output),
                    patch.object(cli, "load_profile", autospec=True, return_value=profile),
                    patch.object(cli, "save_profile", autospec=True) as save,
                    patch.object(cli, "time", autospec=True) as time,
                ):
                    terminal_os.get_terminal_size.side_effect = lambda fallback: frame_size
                    time.monotonic.side_effect = clock
                    self.assertEqual(cli.main(["--seed", "42", "--no-color"]), 0)
                    save.assert_not_called()

                screens = [ui.plain(frame) for frame in output.getvalue().split("\x1b[J")[:-1]]
                self.assertEqual(len(screens), 10)
                self.assertIn("GATEWAY OUTAGE", screens[3])
                self.assertIn("Esc / Q: main menu", screens[4])
                self.assertEqual(screens[3], screens[5].replace("\x1b[2J", "", 1))
                self.assertIn("Game paused.", screens[6])
                self.assertIn("GAME MODES", screens[7])
                self.assertIn("TRAINING EXERCISES", screens[8])
                self.assertIn("GAME MODES", screens[9])
                self.assertEqual(profile, fresh())

    def test_training_preserves_retired_daily_records_and_play_rejection(self):
        day = "2026-12-23"
        date_score = 900
        profile = fresh()
        profile["daily"][day] = date_score
        profile["best"]["daily:normal"] = date_score
        profile["legacy_achievements"].append("daily")
        profile["history"].append({
            "timestamp": day + "T10:00:00Z", "mode": "daily", "difficulty": "normal",
            "stage": 1, "score": date_score, "seed": cli.daily_seed(day),
        })
        session = BrowserSession()
        session.import_profile(json.dumps(profile))
        before = json.loads(session.export_profile())
        self.assertEqual(before["daily"], {day: date_score})
        self.assertEqual(before["legacy_achievements"], ["daily"])
        self.assertEqual(len(before["history"]), 1)

        for key in ("n", "2", "b", "f", "2", "escape", "5", "6"):
            session.key(key)
        menu = json.loads(session.frame())
        self.assertEqual(menu["state"], "menu")
        self.assertEqual(menu["view"]["selected_entry"], "arcade")
        session.key("l")
        records = json.loads(session.frame())["view"]
        self.assertFalse(records["rows"])
        self.assertEqual([(row["key"], row["score"]) for row in records["legacy_rows"]],
                         [("daily:normal", date_score)])
        self.assertEqual([(run["mode"], run["score"], run["legacy"]) for run in records["history"]],
                         [("daily", date_score, True)])
        self.assertEqual(json.loads(session.export_profile()), before)

        error = StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as raised:
            cli.main(["--mode", "daily", "--headless-demo"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("invalid choice: 'daily'", error.getvalue())
