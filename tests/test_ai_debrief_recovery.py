"""Confirm that debrief timestamps match actual breaker transitions."""

import unittest

from payment_rush.engine import Game, Route


class DebriefRecoveryTests(unittest.TestCase):
    def test_breaker_releases_once_at_failover_or_expiry(self):
        for use_backup in (False, True):
            with self.subTest(use_backup=use_backup):
                game = Game(seed=42)
                game.next_arrival = 1000
                game.duration = 40
                game.start_event("gateway", duration=39, down_lane=Route.STANDARD)
                self.assertTrue(game.trip_breaker())
                buffered = game.inject_payment("WEB", 2000)
                self.assertTrue(game.is_deadline_held(buffered))
                game.advance(.7)

                if use_backup:
                    self.assertTrue(game.failover())
                    self.assertIsNone(game.breaker_lane)
                    self.assertFalse(game.is_deadline_held(buffered))
                while not game.over:
                    game.advance(.1)

                expected = [(0, "breaker_tripped"), (7 if use_backup else 30, "breaker_reset")]
                if use_backup:
                    expected.append((7, "failover_activated"))
                self.assertEqual([
                    (event["tick"], event["kind"]) for event in game.events
                    if event.get("lane") == "STANDARD" and event["kind"] in {
                        "breaker_tripped", "breaker_reset", "failover_activated",
                    }
                ], expected)

                summaries = {
                    "breaker_tripped": "Circuit breaker isolated STANDARD.",
                    "breaker_reset": "Circuit breaker released STANDARD.",
                    "failover_activated": "Backup activated for STANDARD.",
                }
                rows, omitted = game.debrief()
                self.assertEqual(omitted, 0)
                self.assertEqual([row for row in rows if row[1] in summaries.values()], [
                    (tick, summaries[kind]) for tick, kind in expected
                ])
