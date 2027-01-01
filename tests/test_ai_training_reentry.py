"""Training refusal and subsequent seeded shift regressions."""

from copy import deepcopy
from functools import partial
from io import StringIO
from itertools import count
from os import terminal_size
import unittest
from unittest.mock import patch

from payment_rush import __main__ as cli, ui
from payment_rush.browser import BrowserSession
from payment_rush.engine import Route
from payment_rush.storage import fresh
from payment_rush.terminal import Terminal
from payment_rush.tutorial import TrainingSession

from test_ai_training_exercises import EXERCISES


DAY = "2026-12-23"
SEED = cli.daily_seed(DAY)
EXERCISE_KEYS = [
    key for number, _, steps, _, _ in EXERCISES for key in (number, *steps, "n")
]
ROUTE_KEYS = {route: key for key, route in cli.ROUTES.items()}
SHIFT_POLLS = 74


def player_profile():
    profile = fresh()
    profile["career_unlocked"] = 6
    profile["best"]["arcade:normal"] = 1200
    profile["daily"][DAY] = 900
    return profile


def shift_state(game):
    return (
        game.mode, game.stage, game.seed, game.tick, game.events, game.queue, game.flights,
        game.settled_refs, game.score, game.rng.getstate(), game.event_rng.getstate(),
    )


def payment_keys(game):
    payment = game.selected
    if payment is not None and payment.state == "NEW":
        return [ROUTE_KEYS[payment.route]]
    return []


def block_lane(lane, game):
    game.cooldowns[lane] = game.tick + 10


class TrainingReentryTests(unittest.TestCase):
    def test_every_exercise_reports_engine_refusal_and_can_reset(self):
        block_instant = partial(block_lane, Route.INSTANT)
        block_standard = partial(block_lane, Route.STANDARD)
        not_checkable = lambda game: setattr(game.selected, "state", "NEW")
        no_credits = lambda game: setattr(game, "budget", 0)
        cases = (
            ("1", "", "1", block_instant, "INSTANT unavailable"),
            ("1", "1", "c", not_checkable, "Select an UNKNOWN or MISMATCH payment"),
            ("1", "1c", "r", block_instant, "Retry lane unavailable"),
            ("2", "", "b", lambda game: setattr(game, "breaker_cooldown_until", 10), "cooling down"),
            ("2", "b", "f", no_credits, "Not enough credits for backup"),
            ("2", "bf", "2", block_standard, "STANDARD unavailable"),
            ("3", "", "c", not_checkable, "Select an UNKNOWN or MISMATCH payment"),
            ("4", "", "2", block_standard, "STANDARD unavailable"),
            ("5", "", "e", lambda game: game.dlq.clear(), "Dead-letter queue is empty"),
            ("5", "e", "1", block_instant, "INSTANT unavailable"),
            ("6", "", "v", no_credits, "Not enough credits to rebalance liquidity"),
        )
        for number, prefix, key, block, message in cases:
            with self.subTest(exercise=number, action=key):
                training = TrainingSession()
                training.handle_key(number)
                initial = training.snapshot()
                for accepted in prefix:
                    training.handle_key(accepted)
                    self.assertEqual(training.snapshot()["feedback_kind"], "good")

                game = training.game
                block(game)
                before = training.snapshot()
                tick = game.tick
                self.assertEqual(training.handle_key(key), "stay")
                refused = training.snapshot()
                self.assertEqual(refused["feedback_kind"], "warn")
                self.assertIn(message, refused["feedback"])
                self.assertEqual(refused["prompt"], before["prompt"])
                self.assertEqual(refused["status"], before["status"])
                self.assertEqual(game.tick, tick)

                training.handle_key("x")
                self.assertEqual(training.snapshot(), initial)
                _, _, steps, _, success = EXERCISES[int(number) - 1]
                for accepted in steps:
                    training.handle_key(accepted)
                self.assertIn(success, training.snapshot()["feedback"])

    def play_browser_shift(self, mode, stage, practice_keys):
        browser = BrowserSession()
        browser.profile = player_profile()
        browser.set_persistence(True)
        profile = deepcopy(browser.profile)
        revision = browser.profile_revision
        with patch("payment_rush.engine.random.SystemRandom.randrange", autospec=True,
                   return_value=SEED) as live_seed:
            for key in practice_keys:
                browser.key(key)
            self.assertEqual(browser.state, "menu")
            self.assertIsNone(browser.training)
            live_seed.assert_not_called()
            browser.key("2" if mode == "career" else "3")
            for _ in range(stage - 1):
                browser.key("j")
            browser.key("enter")
            live_seed.assert_called_once()

        for poll in range(SHIFT_POLLS):
            batch = payment_keys(browser.g) if poll % 4 == 0 else []
            browser.tick(.25)
            for key in batch:
                browser.key(key)
        self.assertEqual(browser.state, "game")
        browser.key("q")
        self.assertEqual(browser.state, "results")
        self.assertEqual(browser.profile, profile)
        self.assertEqual(browser.profile_revision, revision)
        return browser.g

    def play_terminal_shift(self, mode, stage, practice_batches):
        terminal = Terminal()
        profile = player_profile()
        output = StringIO()
        keys = iter([[], *practice_batches, ["\r"],
                     *[None if poll % 4 == 0 else [] for poll in range(SHIFT_POLLS)],
                     ["q"], ["q"]])

        def read_keys():
            batch = next(keys)
            if batch is None:
                game = game_screen.call_args.args[0]
                return payment_keys(game)
            return batch

        with (
            patch.object(Terminal, "__enter__", autospec=True, return_value=terminal),
            patch.object(Terminal, "__exit__", autospec=True),
            patch.object(terminal, "_read_keys", autospec=True, side_effect=read_keys),
            patch("payment_rush.terminal.shutil.get_terminal_size", return_value=terminal_size((78, 25))),
            patch("sys.stdout", output),
            patch.object(cli, "load_profile", autospec=True, return_value=profile),
            patch.object(cli, "save_profile", autospec=True) as save,
            patch.object(cli, "time", autospec=True) as clock,
            patch.object(ui, "game_screen", wraps=ui.game_screen) as game_screen,
            patch.object(ui, "results", wraps=ui.results) as results,
        ):
            clock.monotonic.side_effect = count(0, .25)
            self.assertEqual(cli.main([
                "--mode", mode, "--stage", str(stage), "--seed", str(SEED), "--no-color",
            ]), 0)
            results.assert_called_once()
            save.assert_not_called()
            game = results.call_args.args[0]
        self.assertEqual(profile, player_profile())
        return game, output.getvalue()

    def test_seeded_shifts_match_in_both_editions_after_training(self):
        browser_training = ["h", "n", *EXERCISE_KEYS, "escape"]
        terminal_training = [["h", "n"], *[[key] for key in EXERCISE_KEYS], ["\x1b"]]
        for mode, stage in (("career", 6), ("sandbox", 1)):
            with self.subTest(mode=mode, edition="browser"):
                baseline = self.play_browser_shift(mode, stage, [])
                trained = self.play_browser_shift(mode, stage, browser_training)
                self.assertEqual((trained.mode, trained.stage, trained.seed), (mode, stage, SEED))
                self.assertGreater(trained.incidents, 0)
                self.assertEqual(shift_state(trained), shift_state(baseline))
            with self.subTest(mode=mode, edition="terminal"):
                baseline, _ = self.play_terminal_shift(mode, stage, [])
                trained, rendered = self.play_terminal_shift(mode, stage, terminal_training)
                rendered_text = " ".join(ui.plain(rendered).replace("\x1b[K", "").split())
                self.assertIn("TRAINING EXERCISES", rendered_text)
                for _, _, _, _, success in EXERCISES:
                    self.assertIn(success, rendered_text)
                self.assertEqual((trained.mode, trained.stage, trained.seed), (mode, stage, SEED))
                self.assertGreater(trained.incidents, 0)
                self.assertEqual(shift_state(trained), shift_state(baseline))

    def test_terminal_opens_training_after_down_in_the_same_menu_poll(self):
        _, rendered = self.play_terminal_shift("sandbox", 1, [["down", "n"], ["\x1b"]])
        self.assertIn("TRAINING EXERCISES", rendered)
