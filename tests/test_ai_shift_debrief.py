"""Regression coverage for the shared shift debrief and its results controls."""

from io import StringIO
import json
import os
import unittest
from unittest.mock import patch

from payment_rush import __main__ as cli, ui
from payment_rush.browser import BrowserSession
from payment_rush.engine import DEBRIEF_EVENT_CAP, Game, Route
from payment_rush.payment_details import format_payment_id, format_tick_time
from payment_rush.storage import fresh
from payment_rush.terminal import Terminal


def seeded_shift():
    game = Game(seed=42)
    game.next_arrival = game.next_incident = 10_000
    return game


class ShiftDebriefTests(unittest.TestCase):
    def test_confirmed_events_follow_seeded_trace(self):
        game = seeded_shift()
        wrong = game.selected
        self.assertFalse(game.route(Route.REVIEW))
        game.start_event("timeout", duration=70)
        retry = game.inject_payment("API", 1500, urgent=True, force_timeout=True, outcome_settled=False)
        self.assertTrue(game.route(Route.INSTANT))
        game.advance(1.2)
        self.assertEqual(game.selected.state, "UNKNOWN")
        self.assertFalse(game.retry())
        self.assertTrue(game.check())
        game.advance(1)
        self.assertEqual(game.selected.state, "RETRY")
        self.assertTrue(game.retry())
        game.advance(1.2)

        settled = game.inject_payment("API", 1700, urgent=True, force_timeout=True, outcome_settled=True)
        self.assertTrue(game.route(Route.INSTANT))
        game.advance(1.2)
        self.assertEqual(game.selected.state, "UNKNOWN")
        self.assertTrue(game.check())
        game.advance(1)

        expired = game.inject_payment("WEB", 2000, sla_ticks=1)
        game.advance(.1)
        self.assertTrue(game.recover_dlq())
        self.assertEqual(game.selected.id, expired.id)
        self.assertFalse(game.debrief_available)
        self.assertEqual(game.debrief(), ((), 0))
        game.advance(3)
        game.start_event("gateway", duration=5, down_lane=Route.STANDARD)
        self.assertTrue(game.failover())
        game.advance(.5)
        game.duration = game.tick + 1
        game.advance(.1)

        rows, omitted = game.debrief()
        self.assertEqual(omitted, 0)
        self.assertEqual([tick for tick, _ in rows], sorted(tick for tick, _ in rows))

        def for_payment(payment):
            prefix = format_payment_id(payment.id) + " "
            return [(tick, text[len(prefix):]) for tick, text in rows if text.startswith(prefix)]

        self.assertEqual(for_payment(wrong), [
            (0, f"Incorrect route: chose REVIEW, expected {wrong.route.value}."),
        ])
        summaries = {
            "unknown": "Acknowledgement timed out. Settlement unconfirmed.",
            "check_started": "Status check started.",
            "retry_ready": "Check confirmed NOT SETTLED. Ready to retry.",
            "settled": "Settled via INSTANT.",
        }
        expected = []
        for event in game.events:
            if event.get("payment_id") != retry.id or event["kind"] == "arrival":
                continue
            if event["kind"] == "dispatched":
                summary = "Retry sent via INSTANT." if event["retry"] else "Routed via INSTANT."
            else:
                summary = summaries[event["kind"]]
            expected.append((event["tick"], summary))
        self.assertEqual([tick for tick, _ in expected], [0, 12, 12, 22, 22, 34])
        self.assertEqual(for_payment(retry), expected)
        self.assertEqual(for_payment(settled), [
            (34, "Routed via INSTANT."),
            (46, "Acknowledgement timed out. Settlement unconfirmed."),
            (46, "Status check started."),
            (56, "Check confirmed settlement."),
            (56, "Settled via INSTANT."),
        ])
        self.assertEqual(for_payment(expired), [
            (57, "SLA expired in queue."),
            (57, "Returned from the recovery queue."),
        ])
        self.assertEqual(rows[-3:], (
            (87, "Gateway outage started."),
            (87, "Backup activated for STANDARD."),
            (92, "Gateway outage ended."),
        ))

    def test_in_flight_expiry_leaves_settlement_unconfirmed(self):
        game = seeded_shift()
        self.assertFalse(game.route(Route.REVIEW))
        payment = game.inject_payment("WEB", 2000, sla_ticks=1)
        self.assertTrue(game.route(Route.STANDARD))
        game.duration = 1
        game.advance(.1)

        prefix = format_payment_id(payment.id) + " "
        rows, _ = game.debrief()
        self.assertEqual([row for row in rows if row[1].startswith(prefix)], [
            (0, prefix + "Routed via STANDARD."),
            (1, prefix + "SLA expired in transit."),
        ])
        self.assertEqual((game.correct, game.missed), (0, 1))

    def long_shift(self):
        game = seeded_shift()
        game.duration = 1300
        expected = []
        for index in range(64):
            payment = game.selected if index == 0 else game.inject_payment("WEB", 2500)
            lane = payment.route
            self.assertTrue(game.route(lane))
            pid = format_payment_id(payment.id)
            expected.append((game.tick, f"{pid} Routed via {lane.value}."))
            expected.append((game.flights[0].due, f"{pid} Settled via {lane.value}."))
            game.advance(2)
        game.advance(3)
        self.assertTrue(game.won)
        self.assertEqual(game.correct, 64)
        self.assertEqual(DEBRIEF_EVENT_CAP, 80)
        self.assertEqual(game.debrief(), (tuple(expected[-80:]), 48))
        return game, expected[-80:]

    def test_browser_pages_are_read_only_and_replay_has_no_previous_review(self):
        game, expected = self.long_shift()
        session = BrowserSession()
        with patch("payment_rush.browser.make_game", autospec=True, return_value=game):
            session.start()
        session.tick(0)
        results = json.loads(session.frame())
        profile = session.export_profile()
        revision = session.profile_revision
        self.assertTrue(results["view"]["debrief_available"])
        self.assertIn(["d", "Shift debrief", False], results["actions"])

        session.key("d")
        session.key("up")
        observed = []
        for page in range(1, 6):
            frame = json.loads(session.frame())
            self.assertEqual(frame["state"], "debrief")
            self.assertEqual((frame["view"]["page"], frame["view"]["pages"]), (page, 5))
            self.assertEqual(frame["view"]["omitted"], 48)
            self.assertIn("48 earlier events omitted.", "\n".join(frame["lines"]))
            self.assertLessEqual(len(frame["lines"]), 25)
            self.assertTrue(all(ui.cell_width(line) < 78 for line in frame["lines"]))
            observed.extend((row["time"], row["summary"]) for row in frame["view"]["rows"])
            session.key("down")
        self.assertEqual(observed, [(format_tick_time(tick), text) for tick, text in expected])
        self.assertEqual(json.loads(session.frame())["view"]["page"], 5)

        for key in ("1", "c", "e", "r", "enter"):
            session.key(key)
        session.tick(.25)
        self.assertIs(session.g, game)
        self.assertEqual(game.tick, 1300)
        session.key("escape")
        returned = json.loads(session.frame())
        self.assertEqual(returned["state"], "results")
        self.assertEqual(returned["view"], results["view"])
        self.assertEqual((session.export_profile(), session.profile_revision), (profile, revision))

        session.key("r")
        self.assertIsNot(session.g, game)
        self.assertEqual(session.g.debrief(), ((), 0))
        session.key("q")
        session.key("d")
        aborted = json.loads(session.frame())
        self.assertEqual(aborted["state"], "results")
        self.assertFalse(aborted["view"]["debrief_available"])

    def test_native_results_review_at_minimum_size(self):
        game, expected = self.long_shift()
        keys = [["\r"], [], ["d"], ["down"], ["\x1b", "r", "q"], ["q"]]
        output = StringIO()
        terminal = Terminal()
        original_draw = terminal.draw
        frames = []

        def capture(lines):
            output.seek(0)
            output.truncate()
            original_draw(lines)
            frames.append(ui.plain(output.getvalue()))

        with (
            patch.object(Terminal, "__enter__", autospec=True, return_value=terminal),
            patch.object(Terminal, "__exit__", autospec=True),
            patch.object(terminal, "supports_unicode", autospec=True, return_value=False),
            patch.object(terminal, "size", autospec=True, return_value=os.terminal_size((78, 25))),
            patch.object(terminal, "_read_keys", autospec=True, side_effect=keys),
            patch.object(terminal, "draw", autospec=True, side_effect=capture),
            patch("payment_rush.terminal.sys.stdout", output),
            patch.object(cli, "load_profile", autospec=True, return_value=fresh()),
            patch.object(cli, "save_profile", autospec=True, return_value=True) as save_profile,
            patch.object(cli, "make_game", autospec=True, return_value=game) as make_game,
            patch.object(cli, "time", autospec=True) as clock,
        ):
            clock.monotonic.side_effect = [0] * (len(keys) + 1)
            self.assertEqual(cli.main(["--seed", "42", "--no-color"]), 0)
        save_profile.assert_called_once()
        make_game.assert_called_once()
        _, results, first, second, returned = frames
        self.assertEqual(results, returned)
        self.assertIn("[D] Debrief", results)
        for page, frame in enumerate((first, second), 1):
            lines = frame.splitlines()
            self.assertLessEqual(len(lines), 25)
            self.assertTrue(all(ui.cell_width(line) < 78 for line in lines))
            self.assertIn(f"Page {page} of 5", frame)
            self.assertIn("48 earlier events omitted.", frame)
            tick, text = expected[(page - 1) * 16]
            self.assertIn(f"{format_tick_time(tick)}  {text}", frame)

    def test_career_integrity_loss_offers_review_and_sandbox_results_do_not(self):
        career = BrowserSession()
        career.mode = "career"
        career.start()
        career.g.health = 1
        wrong = Route.REVIEW if career.g.selected.route != Route.REVIEW else Route.INSTANT
        self.assertFalse(career.g.route(wrong))
        career.tick(0)
        self.assertTrue(json.loads(career.frame())["view"]["debrief_available"])
        career.key("d")
        self.assertEqual(career.state, "debrief")

        sandbox = BrowserSession()
        sandbox.mode = "sandbox"
        sandbox.start()
        sandbox.key("q")
        self.assertFalse(json.loads(sandbox.frame())["view"]["debrief_available"])
        sandbox.key("d")
        self.assertEqual(sandbox.state, "results")
