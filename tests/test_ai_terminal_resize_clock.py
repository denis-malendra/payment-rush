"""Check interactive resize at engine tick resolution on every source-test host."""

import os
import unittest
from unittest.mock import patch

from payment_rush import __main__ as game
from payment_rush.storage import fresh


class TerminalResizeClockTests(unittest.TestCase):
    def test_resize_preserves_live_and_manually_paused_shift_clocks(self):
        for manually_paused in (False, True):
            with self.subTest(manually_paused=manually_paused):
                self.check_resize(manually_paused)

    def check_resize(self, manually_paused):
        full = os.terminal_size((100, 30))
        narrow = os.terminal_size((77, 25))
        short = os.terminal_size((100, 24))
        # Each input batch belongs to the size and timestamp on the same row.
        frames = [
            ("menu", 0, full, []),
            ("start", 0, full, ["\r"]),
            ("before shrink", 0.125, full, ["p"] if manually_paused else []),
            ("too narrow", 0.250, narrow, []),
            ("too short after three seconds", 3.250, short, []),
            ("first restored frame", 6.250, full, []),
            ("next restored frame", 6.375, full, ["p"] if manually_paused else []),
            ("after resume", 6.500, full, []),
            ("quit while undersized", 6.625, narrow, ["q"]),
        ]
        real_make_game = game.make_game
        runs = []
        samples = []
        payment_id = None

        def start_game(*args, **kwargs):
            run = real_make_game(*args, **kwargs)
            runs.append(run)
            return run

        def capture(lines):
            nonlocal payment_id
            screen = "\n".join(lines)
            if not runs:
                samples.append((screen, None, None))
                return
            run = runs[0]
            if payment_id is None:
                self.assertTrue(run.queue, "seeded shift must start with a payment")
                payment_id = run.queue[0].id
            payment = next((item for item in run.queue if item.id == payment_id), None)
            self.assertIsNotNone(payment, f"payment {payment_id} left the queue at tick {run.tick}")
            samples.append((screen, run.tick, run.payment_deadline(payment)["remaining_ticks"]))

        with (
            patch.object(game, "Terminal", autospec=True) as terminal_type,
            patch.object(game, "load_profile", return_value=fresh()),
            patch.object(game, "make_game", side_effect=start_game),
            patch.object(game, "time", autospec=True) as clock,
        ):
            terminal = terminal_type.return_value
            terminal.__enter__.return_value = terminal
            terminal.supports_unicode.return_value = True
            terminal.size.side_effect = [size for _, _, size, _ in frames]
            terminal.keys.side_effect = [keys for _, _, _, keys in frames]
            terminal.draw.side_effect = capture
            clock.monotonic.side_effect = [0] + [timestamp for _, timestamp, _, _ in frames]
            self.assertEqual(game.main(["--seed", "42", "--no-color"]), 0)
            terminal.__exit__.assert_called_once_with(None, None, None)

        self.assertEqual(len(runs), 1)
        self.assertEqual(len(samples), len(frames) - 1, "quit should exit before drawing a frame")
        self.assertIn("GAME MODES", samples[0][0])
        self.assertIn("INCOMING PAYMENTS", samples[1][0])
        self.assertIn("Current: 77x25", samples[3][0])
        self.assertIn("Current: 100x24", samples[4][0])
        self.assertEqual("PAUSED" in samples[5][0], manually_paused, samples[5][0])
        self.assertNotIn("PAUSED", samples[7][0])

        initial_sla = samples[1][2]
        expected_ticks = [0, 1, 1, 1, 1, 1 if manually_paused else 2, 2 if manually_paused else 3]
        for (phase, _, _, _), (screen, tick, sla), expected in zip(frames[1:], samples[1:], expected_ticks):
            with self.subTest(phase=phase):
                self.assertEqual((tick, sla), (expected, initial_sla - expected), screen)
        self.assertEqual(runs[0].tick, expected_ticks[-1], "quitting undersized advanced the shift")
