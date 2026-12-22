import tempfile
import unittest
from pathlib import Path
from payment_rush.engine import Game, Payment, Route
from payment_rush.storage import load_scores, save_score
from payment_rush.ui import game_screen, menu, results, MIN_COLS, MIN_ROWS


def payment(priority=False, alert=False, duplicate=False):
    return Payment(1, "REF-0001", 100, priority, alert, duplicate, 0, 10)


class EngineTests(unittest.TestCase):
    def test_policy_priority(self):
        for p, expected in [
            (payment(), Route.STANDARD),
            (payment(priority=True), Route.INSTANT),
            (payment(priority=True, alert=True), Route.REVIEW),
            (payment(priority=True, alert=True, duplicate=True), Route.REJECT),
        ]:
            self.assertEqual(p.route, expected)

    def test_scoring_and_combo(self):
        g = Game(seed=1)
        g.queue = [payment(), payment(priority=True)]
        self.assertTrue(g.route(Route.STANDARD))
        self.assertTrue(g.route(Route.INSTANT))
        self.assertEqual(g.combo, 2)
        self.assertEqual(g.correct, 2)
        self.assertGreater(g.score, 200)
        self.assertEqual(g.accuracy, 100)

    def test_failure_costs_health(self):
        g = Game(seed=1)
        g.queue = [payment()]
        self.assertFalse(g.route(Route.REJECT))
        self.assertEqual(g.health, 4)
        self.assertEqual(g.wrong, 1)
        self.assertFalse(g.queue)

    def test_unavailable_lane_preserves_payment(self):
        g = Game(seed=1)
        g.queue = [payment(priority=True)]
        g.outage_route, g.outage_until = Route.INSTANT, 4
        self.assertFalse(g.route(Route.INSTANT))
        self.assertEqual(len(g.queue), 1)
        self.assertEqual(g.health, 5)
        g.advance(4)
        self.assertIsNone(g.outage_route)
        self.assertTrue(g.route(Route.INSTANT))

    def test_expiry_and_overflow(self):
        g = Game(seed=1)
        g.queue = [payment()]
        g.next_arrival = 100
        g.advance(10)
        self.assertEqual(g.missed, 1)
        self.assertEqual(g.health, 4)
        g.queue = [payment()] * g.rules.queue_limit
        g.spawn()
        self.assertEqual(g.missed, 2)
        self.assertEqual(len(g.queue), g.rules.queue_limit)

    def test_selection_and_pause_logic(self):
        g = Game(seed=1)
        g.queue = [payment(), payment(priority=True)]
        g.move(-1)
        self.assertEqual(g.selection, 1)
        g.route(Route.INSTANT)
        self.assertEqual(g.selection, 0)
        self.assertEqual(g.time, 0)

    def test_determinism(self):
        a, b = Game(seed=98), Game(seed=98)
        for _ in range(120):
            a.advance(.2)
            b.advance(.2)
            self.assertEqual(a.queue, b.queue)
            self.assertEqual(a.health, b.health)

    def test_perfect_shift_across_difficulties(self):
        for difficulty in ("easy", "normal", "hard"):
            for seed in range(10):
                g = Game(difficulty, seed)
                while not g.over:
                    for idx, p in enumerate(g.queue):
                        if g.available(p.route):
                            g.selection = idx
                            g.route(p.route)
                            break
                    g.advance(.1)
                self.assertEqual(g.time, 90, (difficulty, seed, g.message))
                self.assertEqual(g.health, g.rules.health, (difficulty, seed))
                self.assertEqual(g.level, 4)
                self.assertGreater(g.score, 0)

    def test_no_progress_after_end(self):
        g = Game(seed=1)
        g.health = 0
        g.advance(100)
        self.assertFalse(g.route(Route.STANDARD))
        self.assertEqual(g.time, 0)

    def test_large_step_matches_small_steps(self):
        a, b = Game(seed=2), Game(seed=2)
        a.advance(20)
        for _ in range(200):
            b.advance(.1)
        self.assertAlmostEqual(a.time, b.time)
        self.assertEqual(a.queue, b.queue)
        self.assertEqual(a.missed, b.missed)


class StorageTests(unittest.TestCase):
    def test_scores_keep_best_per_difficulty(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "scores.json"
            self.assertEqual(load_scores(p), {})
            self.assertTrue(save_score("normal", 200, p))
            self.assertTrue(save_score("normal", 100, p))
            self.assertTrue(save_score("hard", 70, p))
            self.assertEqual(load_scores(p), {"normal": 200, "hard": 70})
            p.write_text("invalid")
            self.assertEqual(load_scores(p), {})


class ScreenTests(unittest.TestCase):
    def test_minimum_size_all_screens(self):
        g = Game(seed=1)
        for _ in range(7):
            g.spawn()
        for screen in (menu("normal", {}, False), game_screen(g, 0, color=False),
                       game_screen(g, 0, paused=True, color=False), results(g, True, False)):
            self.assertLessEqual(len(screen), MIN_ROWS)
            self.assertLess(max(map(len, screen)), MIN_COLS)
