"""Regression coverage for shared, unscored recovery exercises."""

from copy import deepcopy
from io import StringIO
import json
from os import terminal_size
import unittest
from unittest.mock import patch

from payment_rush import __main__ as terminal_app, ui
from payment_rush.browser import BrowserSession
from payment_rush.engine import Game, Route
from payment_rush.storage import fresh
from payment_rush.tutorial import TrainingSession


EXERCISES = (
    ("1", "Timeout", "1cr", ("UNKNOWN", "RETRY"), "retry settled once"),
    ("2", "Gateway outage", "bf2", ("ISOLATED", "BACKUP"), "payment settled"),
    ("3", "Reconciliation", "c", (), "without sending it again"),
    ("4", "Queue pressure", "2", (), "room for another arrival"),
    ("5", "Dead-letter recovery", "e1", ("DLQ 0",), "original reference"),
    ("6", "Liquidity", "v", (), "full capacity"),
)


class TrainingExerciseTests(unittest.TestCase):
    def test_every_step_rejects_wrong_actions_and_runs_real_recovery(self):
        for number, title, keys, states, result in EXERCISES:
            with self.subTest(exercise=title):
                training = TrainingSession()
                training.handle_key(number)
                game = training.game
                initial = training.snapshot()
                self.assertEqual(initial["title"], title)
                self.assertTrue(initial["objective"])
                self.assertTrue(initial["prompt"])
                for step, expected in enumerate(keys):
                    before = training.snapshot()
                    tick = game.tick
                    for wrong, _ in before["actions"]:
                        if wrong in (expected, "x", "n", "escape"):
                            continue
                        self.assertEqual(training.handle_key(wrong), "stay")
                        rejected = training.snapshot()
                        self.assertEqual(rejected["feedback_kind"], "warn")
                        self.assertIn(before["prompt"], rejected["feedback"])
                        self.assertEqual(rejected["status"], before["status"])
                        self.assertEqual(game.tick, tick)
                    training.handle_key(expected)
                    if step < len(states):
                        self.assertIn(states[step], " ".join(training.snapshot()["status"]))
                completed = training.snapshot()
                self.assertEqual(completed["feedback_kind"], "good")
                self.assertIn(result, completed["feedback"])
                self.assertEqual(completed["prompt"], "")
                self.assertEqual([key for key, _ in completed["actions"]], ["x", "n", "escape"])
                if number == "6":
                    self.assertEqual(game.liquidity, game.max_liquidity)
                    self.assertEqual(game.budget, 100 - game.liquidity_rebalance_cost)
                    self.assertEqual(game.liquidity_rebalances, 1)
                else:
                    payment = game.get_record(1)
                    self.assertEqual(game.settled_refs, {payment.reference})
                    self.assertEqual(game.approved, 1)
                    self.assertEqual(payment.attempts, 2 if number == "1" else 1)
                if number == "1":
                    self.assertEqual((game.checked, game.retries), (1, 1))
                elif number == "2":
                    self.assertEqual((game.breakers_tripped, game.failovers), (1, 1))
                    self.assertEqual(game.lane_state(Route.STANDARD), "BACKUP")
                elif number == "3":
                    self.assertEqual(game.reconciled, 1)
                    self.assertEqual(game.retries, 0)
                elif number == "4":
                    self.assertEqual(len(game.queue), game.queue_limit - 1)
                    self.assertEqual(game.error_counts["overflow"], 0)
                elif number == "5":
                    self.assertEqual(game.dlq_recovered, 1)
                    self.assertFalse(game.dlq)
                training.handle_key("x")
                self.assertIsNot(training.game, game)
                self.assertEqual(training.snapshot(), initial)

    def test_browser_catalog_reset_and_exit_leave_profile_and_shift_intact(self):
        for persistence in (False, True):
            with self.subTest(persistence=persistence):
                session = BrowserSession()
                session.set_persistence(persistence)
                session.profile["best"]["arcade:normal"] = 1200
                session.profile["career_unlocked"] = 4
                session.profile["daily"]["2026-12-23"] = 900
                session.g = Game("career", seed=581, stage=3)
                profile = deepcopy(session.profile)
                revision = session.profile_revision
                game = session.g
                rng = game.rng.getstate(), game.event_rng.getstate()

                session.key("h")
                session.key("n")
                catalog = json.loads(session.frame())
                self.assertEqual(catalog["state"], "training")
                self.assertEqual(catalog["view"]["actions"][:-1], [[n, title] for n, title, *_ in EXERCISES])
                for number, _, keys, _, _ in EXERCISES:
                    session.key(number)
                    initial = json.loads(session.frame())["view"]
                    training_tick = session.training.game.tick
                    session.tick(10)
                    self.assertEqual(session.training.game.tick, training_tick)
                    session.key(keys[0])
                    session.key("x")
                    self.assertEqual(json.loads(session.frame())["view"], initial)
                    for key in keys:
                        session.key(key)
                    frame = json.loads(session.frame())
                    self.assertEqual(frame["view"]["feedback_kind"], "good")
                    self.assertEqual(frame["events"], [])
                    session.key("n")
                    self.assertEqual(json.loads(session.frame())["view"], catalog["view"])
                session.key("1")
                session.key("1")
                session.key("escape")
                self.assertEqual(session.state, "menu")
                self.assertIsNone(session.training)
                session.key("n")
                session.key("q")
                self.assertEqual(session.state, "menu")
                self.assertEqual(session.profile, profile)
                self.assertEqual(session.profile_revision, revision)
                self.assertIs(session.g, game)
                self.assertEqual(game.tick, 0)
                self.assertEqual((game.rng.getstate(), game.event_rng.getstate()), rng)

    def test_seeded_modes_replay_identically_after_training(self):
        day = "2026-12-23"
        seed = terminal_app.daily_seed(day)

        def play(mode, stage):
            game = terminal_app.make_game(mode, "normal", stage, seed, {}, day)
            for _ in range(350):
                game.auto_action()
                game.step()
            return game.events, game.queue, game.settled_refs, game.score

        modes = (("arcade", 1), ("career", 6), ("sandbox", 1))
        baseline = [play(*mode) for mode in modes]
        training = TrainingSession()
        for number, _, keys, _, _ in EXERCISES:
            training.handle_key(number)
            for key in keys:
                training.handle_key(key)
            training.handle_key("n")
        self.assertEqual(terminal_app.daily_seed(day), seed)
        self.assertEqual([play(*mode) for mode in modes], baseline)

    def test_terminal_menu_guide_and_compact_exercise_flow(self):
        profile = fresh()
        terminal = terminal_app.Terminal()
        output = StringIO()
        keys = [[], ["n"], ["\x1b"], ["h"], ["n"], ["1"], ["1"], ["r"],
                ["x"], ["1"], ["c"], ["r"], ["n"], ["6"], ["q"], ["q"]]
        with (
            patch.object(terminal_app.Terminal, "__enter__", autospec=True, return_value=terminal),
            patch.object(terminal_app.Terminal, "__exit__", autospec=True),
            patch.object(terminal, "_read_keys", autospec=True, side_effect=keys),
            patch("payment_rush.terminal.shutil.get_terminal_size", return_value=terminal_size((78, 25))),
            patch("sys.stdout", output),
            patch.object(terminal_app, "load_profile", return_value=profile),
            patch.object(terminal_app, "save_profile") as save,
            patch.object(terminal_app, "time", autospec=True),
        ):
            self.assertEqual(terminal_app.main(["--seed", "42", "--no-color"]), 0)
            save.assert_not_called()

        rendered = output.getvalue()
        for control in ("\x1b[H", "\x1b[2J", "\x1b[0m", "\x1b[K"):
            rendered = rendered.replace(control, "")
        screens = [frame.splitlines() for frame in rendered.split("\x1b[J")[:-1]]
        self.assertEqual(profile, fresh())
        for lines in screens:
            self.assertLessEqual(len(lines), ui.MIN_ROWS)
            self.assertTrue(all(len(line) < ui.MIN_COLS and "\x1b" not in line for line in lines))
        self.assertIn("[N] Training exercises", "\n".join(screens[0]))
        for number, title, *_ in EXERCISES:
            self.assertIn(f"[{number}] {title}", "\n".join(screens[1]))
        self.assertIn("[N] Training exercises", "\n".join(screens[3]))
        self.assertIn("Retry is out of sequence", "\n".join(screens[7]))
        self.assertEqual(screens[8], screens[5])
        self.assertIn("retry settled once", "\n".join(screens[11]))
        self.assertIn("GAME MODES", "\n".join(screens[14]))
