import json
import unittest

from payment_rush.browser import BrowserSession
from payment_rush.engine import TICKS, Game, Route
from payment_rush.payment_details import MAX_CLOSED_RECORDS, MAX_VISIBLE_EVENTS


class ExtendedShiftTests(unittest.TestCase):
    def test_seeded_sandbox_keeps_settlement_and_retry_history_beyond_archive(self):
        session = BrowserSession()
        session.g = game = Game("sandbox", seed=42)
        session.state = "game"
        session.run_id = 1
        original = game.selected
        self.assertTrue(session.open_payment(original.id))

        last_seq = 0
        references_by_id = {}
        settled = set()
        retries = 0
        for checkpoint in (30 * 60 * TICKS, 2 * 60 * 60 * TICKS):
            while game.tick < checkpoint:
                for _ in range(2 * TICKS):
                    game.auto_action()
                    session.tick(1 / TICKS)
                frame = json.loads(session.frame())
                for event in frame["events"]:
                    last_seq += 1
                    self.assertEqual(event["seq"], last_seq)
                    if event["kind"] == "dispatched":
                        pid, reference = event["payment_id"], event["reference"]
                        if event["retry"]:
                            self.assertEqual(references_by_id[pid], reference)
                            retries += 1
                        else:
                            references_by_id[pid] = reference
                    elif event["kind"] == "settled":
                        reference = event["reference"]
                        self.assertNotIn(reference, settled)
                        settled.add(reference)

            self.assertEqual(game.tick, checkpoint)
            self.assertEqual(last_seq, game.event_seq)
            self.assertEqual(json.loads(session.frame())["events"], [])
            self.assertEqual(game.approved, len(settled))
            self.assertEqual(game.retries, retries)
            self.assertGreater(retries, 0)
            self.assertGreater(game.rejected, 0)
            self.assertEqual(frame["view"]["detail"]["id"], original.id)
            self.assertEqual(frame["view"]["detail"]["closed_kind"], "settled")
            store = game.record_store
            self.assertEqual(len(store.closed_order), MAX_CLOSED_RECORDS + 1)
            self.assertEqual(store.closed_order[0], original.id)
            self.assertEqual(set(store.records), game._live_record_ids() | set(store.closed_order))

        self.assertTrue(session.close_payment())
        self.assertIsNone(game.get_record(original.id))
        self.assertEqual(len(store.closed_order), MAX_CLOSED_RECORDS)
        totals = game.correct, game.approved, game.completed_value
        game.finish(original, Route.INSTANT)
        self.assertEqual((game.correct, game.approved, game.completed_value), totals)
        self.assertIsNone(game.get_record(original.id))

        repeat = game.inject_payment("MOB", original.cents, duplicate=True, reference=original.reference)
        self.assertTrue(session.open_payment(repeat.id))
        detail = json.loads(session.frame())["view"]["detail"]
        self.assertEqual(detail["prior_match"]["original_id"], original.id)
        self.assertEqual(detail["prior_match"]["prior_status"], "Previously settled")
        # Exercise the final settlement guard independently of repeat routing.
        game.queue.remove(repeat)
        game.finish(repeat, Route.STANDARD)
        self.assertEqual((game.correct, game.approved, game.completed_value), totals)
        self.assertEqual(game.get_record(repeat.id).closed_kind, "duplicate_prevented")

    def test_repeated_recovery_bounds_pinned_timeline_and_keeps_same_tick_order(self):
        session = BrowserSession()
        session.g = game = Game("sandbox", seed=73, sandbox={
            "initial_spawn": False,
            "suppress_random_arrivals": True,
            "suppress_random_incidents": True,
        })
        session.state = "game"
        payment = game.inject_payment("API", 2500, sla_ticks=1)
        self.assertTrue(session.open_payment(payment.id))
        record = game.get_record(payment.id)
        for _ in range(15):
            game.advance((payment.deadline - game.tick) / TICKS)
            self.assertTrue(game.recover_dlq())
            self.assertIs(game.selected, payment)
        self.assertEqual(len(record.events), MAX_VISIBLE_EVENTS)

        detail = json.loads(session.frame())["view"]["detail"]
        self.assertEqual(detail["omitted_events"], 11)
        self.assertEqual([event["kind"] for event in detail["events"]], ["expired", "recovered"] * 10)
        for expired, recovered in zip(detail["events"][::2], detail["events"][1::2]):
            self.assertEqual(expired["tick"], recovered["tick"])
            self.assertEqual((expired["seq"], recovered["seq"]), (0, 1))

        same_tick_events = [record.add_event(game.tick, "test") for _ in range(25)]
        self.assertEqual([event.seq for event in same_tick_events], list(range(2, 27)))
        self.assertEqual(len(record.events), MAX_VISIBLE_EVENTS)
        self.assertEqual(record.omitted_events, 36)


if __name__ == "__main__":
    unittest.main()
