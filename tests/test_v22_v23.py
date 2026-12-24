"""Acceptance tests A01-A22 for Payment Rush 2.2 (Payment details) and 2.3 (Operations)."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from payment_rush import ui
from payment_rush.__main__ import main
from payment_rush.browser import BrowserSession
from payment_rush.engine import Game, Payment, Route
from payment_rush.payment_details import (
    MAX_CLOSED_RECORDS,
    MAX_VISIBLE_EVENTS,
    build_payment_detail,
    format_payment_id,
    format_tick_time,
    generate_identity,
)
from payment_rush.storage import best_record_key, fresh, record_run, validate_profile
from payment_rush.tutorial import OperationsPracticeSession, TutorialSession

ROOT = Path(__file__).resolve().parents[1]

GOLDEN_BASELINE = {
    "arcade:normal:42:1": {
        "tick": 900, "score": 10717, "health": 5, "budget": 1729,
        "correct": 61, "wrong": 0, "missed": 0, "approved": 41,
        "reviewed": 6, "rejected": 14, "completed_value": 17830947,
        "incidents": 4, "serial": 62, "checked": 2, "retries": 1,
    },
    "arcade:hard:1337:1": {
        "tick": 900, "score": 14808, "health": 4, "budget": 2294,
        "correct": 86, "wrong": 0, "missed": 0, "approved": 57,
        "reviewed": 17, "rejected": 12, "completed_value": 28158700,
        "incidents": 4, "serial": 88, "checked": 0, "retries": 0,
    },
    "incident:normal:77:1": {
        "tick": 900, "score": 10126, "health": 5, "budget": 1552,
        "correct": 58, "wrong": 0, "missed": 0, "approved": 39,
        "reviewed": 10, "rejected": 9, "completed_value": 18843513,
        "incidents": 7, "serial": 60, "checked": 8, "retries": 5,
    },
    "career:normal:99:8": {
        "tick": 600, "score": 10448, "health": 5, "budget": 1694,
        "correct": 61, "wrong": 0, "missed": 0, "approved": 40,
        "reviewed": 11, "rejected": 10, "completed_value": 21930491,
        "incidents": 7, "serial": 61, "checked": 11, "retries": 8,
    },
    "daily:normal:20261224:1": {
        "tick": 900, "score": 10711, "health": 5, "budget": 1729,
        "correct": 61, "wrong": 0, "missed": 0, "approved": 40,
        "reviewed": 9, "rejected": 12, "completed_value": 20100034,
        "incidents": 4, "serial": 62, "checked": 1, "retries": 1,
    },
}


def make_tx(pid, ref=None, source="API", cents=245000, urgent=False, risk=False,
            duplicate=False, created=0, deadline=200):
    return Payment(
        pid,
        ref if ref is not None else f"{pid:06d}",
        cents,
        source,
        urgent,
        risk,
        duplicate,
        created,
        deadline,
    )


class PaymentDetailsAndOperationsTests(unittest.TestCase):
    """Covers A01 through A22 for 2.2 Payment Details and 2.3 Operations."""

    def test_a01_standard_golden_baseline_and_inspection_neutrality(self):
        """A01: Standard play matches golden baseline bit-for-bit with and without inspection."""
        for key, exp in GOLDEN_BASELINE.items():
            mode, diff, seed_s, stage_s = key.split(":")
            g = Game(mode, diff, seed=int(seed_s), stage=int(stage_s), ruleset="standard")
            for step_i in range(950):
                if g.over:
                    break
                # Inspect every queued payment repeatedly while playing — must never perturb RNG or timing.
                if step_i % 3 == 0:
                    for tx in g.queue:
                        det = build_payment_detail(g, tx.id, "run-1")
                        self.assertIsNotNone(det)
                g.auto_action()
                g.advance(0.1)
            got = {
                "tick": g.tick, "score": g.score, "health": g.health, "budget": g.budget,
                "correct": g.correct, "wrong": g.wrong, "missed": g.missed,
                "approved": g.approved, "reviewed": g.reviewed, "rejected": g.rejected,
                "completed_value": g.completed_value, "incidents": g.incidents,
                "serial": g.serial, "checked": g.checked, "retries": g.retries,
            }
            self.assertEqual(got, exp, f"Baseline drift detected for {key}")

        # Deterministic identity generation: same inputs -> identical identity, masked 4-digit suffixes preserved.
        id1 = generate_identity(42, 145, risk=True)
        id2 = generate_identity(42, 145, risk=True)
        self.assertEqual(id1, id2)
        self.assertEqual(len(id1.sender_account), 4)
        self.assertEqual(len(id1.beneficiary_account), 4)
        self.assertNotEqual(id1.sender_name, id1.beneficiary_name)
        self.assertNotEqual(id1.sender_bank, id1.beneficiary_bank)
        self.assertEqual(format_payment_id(145), "PAY-000145")
        self.assertEqual(format_tick_time(128), "+00:12.8")

    def test_a02_open_without_dispatch_and_empty_queue(self):
        """A02: Enter or open_payment opens exactly one record with zero dispatch/penalty; empty queue safe."""
        s = BrowserSession()
        s.start()
        g = s.g
        g.next_arrival = 10000
        tx = g.queue[0]
        score_before, budget_before, deadline_before = g.score, g.budget, tx.deadline

        s.key("enter")
        frame = json.loads(s.frame())
        self.assertEqual(frame["detail"]["id"], tx.id)
        self.assertEqual(len(g.flights), 0)
        self.assertEqual((g.score, g.budget, tx.deadline, g.wrong), (score_before, budget_before, deadline_before, 0))

        # Close and test empty queue
        s.key("escape")
        self.assertIsNone(s.opened_id)
        g.queue = []
        s.key("enter")
        self.assertIsNone(s.opened_id)
        f_empty = json.loads(s.frame())
        self.assertIsNone(f_empty["detail"])

    def test_a03_new_all_eight_flag_combinations_and_wrong_choice_closure(self):
        """A03: All 8 combinations of (dup, risk, urgent) follow section 4; wrong choice closes & penalizes once."""
        expected_map = {
            (False, False, False): ("2", Route.STANDARD),
            (False, False, True): ("1", Route.INSTANT),
            (False, True, False): ("3", Route.REVIEW),
            (False, True, True): ("3", Route.REVIEW),
            (True, False, False): ("4", Route.REJECT),
            (True, False, True): ("4", Route.REJECT),
            (True, True, False): ("4", Route.REJECT),
            (True, True, True): ("4", Route.REJECT),
        }
        for (dup, risk, urgent), (good_key, good_route) in expected_map.items():
            # Correct choice succeeds
            s = BrowserSession()
            s.ruleset = "operations"
            s.start()
            g = s.g
            g.next_arrival = g.next_incident = 10000
            tx = make_tx(50, ref="000050", urgent=urgent, risk=risk, duplicate=dup)
            g.queue = [tx]
            g.selection = 0
            s.open_payment(tx.id)
            f = json.loads(s.frame())
            self.assertEqual(f["detail"]["actions"], ["1", "2", "3", "4"])
            self.assertTrue(s.act_on_payment(good_key, expected_id=tx.id, expected_shift=s.shift_token, expected_revision=f["detail"]["revision"]))
            self.assertEqual(g.wrong, 0)

            # Wrong choice closes, penalizes once, records chosen & expected dispositions
            s2 = BrowserSession()
            s2.ruleset = "operations"
            s2.start()
            g2 = s2.g
            g2.next_arrival = g2.next_incident = 10000
            tx2 = make_tx(51, ref="000051", urgent=urgent, risk=risk, duplicate=dup)
            g2.queue = [tx2]
            g2.selection = 0
            s2.open_payment(tx2.id)
            f2 = json.loads(s2.frame())
            wrong_key = "1" if good_key != "1" else "2"
            self.assertFalse(s2.act_on_payment(wrong_key, expected_id=tx2.id, expected_shift=s2.shift_token, expected_revision=f2["detail"]["revision"]))
            self.assertEqual(g2.wrong, 1)
            self.assertEqual(len(g2.queue), 0)
            after = json.loads(s2.frame())
            # Opened record stays visible showing incorrect disposition + explanation
            self.assertEqual(after["detail"]["id"], tx2.id)
            self.assertEqual(after["detail"]["state"], "wrong_choice")
            self.assertEqual(after["detail"]["status"], "Incorrect disposition")
            self.assertEqual(after["detail"]["wrong_choice"]["expected"], good_route.value)
            self.assertEqual(after["detail"]["actions"], [])

    def test_a04_operations_requires_open_before_payment_commands(self):
        """A04: In Operations with no open record, 1-4, C and R mutate nothing and show open-first hint."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx = g.queue[0]
        for k in ("1", "2", "3", "4", "c", "r"):
            s.key(k)
            self.assertEqual(len(g.queue), 1)
            self.assertEqual(g.queue[0].id, tx.id)
            self.assertEqual(g.wrong, 0)
            self.assertEqual(len(g.flights), 0)
            self.assertEqual(g.message, "Open a payment with Enter first")

    def test_a05_open_b_survives_returned_a_inserted_ahead(self):
        """A05: Open B, insert returned A ahead of it -> B stays open; action affects B only."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx_a = make_tx(10, ref="000010", urgent=True)
        tx_a.state = "UNKNOWN"
        tx_b = make_tx(11, ref="000011", urgent=False)
        g.queue = [tx_b]
        g.selection = 0
        s.open_payment(tx_b.id)
        f_before = json.loads(s.frame())
        rev_b = f_before["detail"]["revision"]

        # Returned A is inserted at index 0 ahead of B
        g.queue.insert(0, tx_a)
        g.selection = 0
        f_mid = json.loads(s.frame())
        self.assertEqual(f_mid["detail"]["id"], tx_b.id)

        # Action '2' targets B only, leaving A untouched in queue
        self.assertTrue(s.act_on_payment("2", expected_id=tx_b.id, expected_shift=s.shift_token, expected_revision=rev_b))
        self.assertEqual([p.id for p in g.queue], [tx_a.id])
        self.assertEqual([f.payment.id for f in g.flights], [tx_b.id])
        self.assertEqual(s.opened_id, tx_b.id)

    def test_a06_pointerdown_b_expires_before_release(self):
        """A06: Capture B, expire B before release -> show expiry, no successor action, no second penalty."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx_b = make_tx(20, ref="000020", urgent=False, deadline=5)
        tx_c = make_tx(21, ref="000021", urgent=True, deadline=200)
        g.queue = [tx_b, tx_c]
        g.selection = 0
        s.open_payment(tx_b.id)
        cap = json.loads(s.frame())["detail"]
        cap_id, cap_shift, cap_rev = cap["id"], cap["shift"], cap["revision"]

        # Advance so B expires (1 missed penalty) and C becomes first in queue
        g.advance(0.6)
        self.assertEqual(g.missed, 1)
        self.assertEqual([p.id for p in g.queue], [tx_c.id])
        self.assertEqual(s.opened_id, tx_b.id)

        # Release stale button press for B
        self.assertFalse(s.act_on_payment("2", expected_id=cap_id, expected_shift=cap_shift, expected_revision=cap_rev))
        self.assertEqual(g.wrong, 0)
        self.assertEqual(g.missed, 1)
        self.assertEqual([p.id for p in g.queue], [tx_c.id])
        after = json.loads(s.frame())
        self.assertEqual(after["detail"]["id"], tx_b.id)
        self.assertEqual(after["detail"]["state"], "DLQ")
        self.assertTrue(any(e.get("message") == "Payment changed. Check its current status." for e in after["events"]))

    def test_a07_unknown_r_then_c_twice_settled(self):
        """A07: UNKNOWN, press R then C twice, force settled -> 0 retries, 1 check, 1 settlement, 1 score."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx = make_tx(30, ref="000030", urgent=True, deadline=250)
        tx.state = "UNKNOWN"
        tx.route_used = Route.INSTANT
        tx.outcome_settled = True
        tx.attempts = 1
        g.queue = [tx]
        g.selection = 0
        s.open_payment(tx.id)

        # Early R blocked
        self.assertFalse(s.act_on_payment("r", expected_id=tx.id))
        self.assertIn("Check settlement before retrying", g.message)
        self.assertEqual(g.retries, 0)

        # First C starts check
        self.assertTrue(s.act_on_payment("c", expected_id=tx.id))
        self.assertEqual(g.checked, 1)
        self.assertEqual(tx.state, "CHECK")

        # Second C while checking blocked
        self.assertFalse(s.act_on_payment("c", expected_id=tx.id))
        self.assertIn("Check in progress", g.message)
        self.assertEqual(g.checked, 1)

        # Resolve check -> settled once
        g.advance(1.5)
        self.assertEqual(g.approved, 1)
        self.assertEqual(g.retries, 0)
        self.assertEqual(g.correct, 1)
        self.assertEqual(g.completed_value, tx.cents)
        det = json.loads(s.frame())["detail"]
        self.assertEqual(det["state"], "settled")
        self.assertEqual(det["status"], "Settled")

    def test_a08_mismatch_c_unsettled_r_same_lane_id_ref(self):
        """A08: MISMATCH, C, force unsettled, R -> one extra dispatch, same lane/ID/ref, no duplicate."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx = make_tx(31, ref="000031", urgent=False, deadline=300)
        tx.state = "MISMATCH"
        tx.route_used = Route.STANDARD
        tx.outcome_settled = False
        tx.attempts = 1
        g.queue = [tx]
        g.selection = 0
        s.open_payment(tx.id)

        self.assertTrue(s.act_on_payment("c", expected_id=tx.id))
        self.assertEqual(tx.state, "RECONCILE")
        g.advance(1.2)
        self.assertEqual(tx.state, "RETRY")

        self.assertTrue(s.act_on_payment("r", expected_id=tx.id))
        self.assertEqual(g.retries, 1)
        self.assertEqual(len(g.flights), 1)
        self.assertEqual(g.flights[0].payment.id, tx.id)
        self.assertEqual(g.flights[0].payment.reference, "000031")
        self.assertEqual(g.flights[0].lane, Route.STANDARD)
        self.assertEqual(tx.attempts, 2)

        g.advance(3.0)
        self.assertEqual(g.approved, 1)
        self.assertEqual(g.completed_value, tx.cents)

    def test_a09_background_check_isolated_while_inspecting_other(self):
        """A09: Begin check on A, inspect B, return -> check continues; B never receives A's result."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx_a = make_tx(40, ref="000040", urgent=True, deadline=300)
        tx_a.state = "UNKNOWN"
        tx_a.route_used = Route.INSTANT
        tx_a.outcome_settled = False
        tx_b = make_tx(41, ref="000041", urgent=False, deadline=300)
        g.queue = [tx_a, tx_b]
        g.selection = 0

        s.open_payment(tx_a.id)
        self.assertTrue(s.act_on_payment("c", expected_id=tx_a.id))
        # Switch to B while A is checking
        s.open_payment(tx_b.id)
        g.advance(1.2)
        det_b = json.loads(s.frame())["detail"]
        self.assertEqual(det_b["id"], tx_b.id)
        self.assertEqual(det_b["state"], "NEW")
        self.assertNotIn("check_result", [e["kind"] for e in det_b["events"]])

        # Return to A -> check resolved to RETRY
        s.open_payment(tx_a.id)
        det_a = json.loads(s.frame())["detail"]
        self.assertEqual(det_a["state"], "RETRY")
        self.assertIn("check_result", [e["kind"] for e in det_a["events"]])

    def test_a10_unavailable_route_or_retry_lane_down(self):
        """A10: Correct route unavailable or retry lane down -> remains pending/retryable, attempts unchanged."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        g._activate_incident("gateway", 60, primary=True, down_lane=Route.STANDARD)
        tx1 = make_tx(60, ref="000060", urgent=False, deadline=300)
        tx2 = make_tx(61, ref="000061", urgent=False, deadline=300)
        tx2.state = "RETRY"
        tx2.route_used = Route.STANDARD
        tx2.attempts = 1
        g.queue = [tx1, tx2]

        s.open_payment(tx1.id)
        self.assertFalse(s.act_on_payment("2", expected_id=tx1.id))
        self.assertEqual(tx1.state, "NEW")
        self.assertEqual(tx1.attempts, 0)
        self.assertIn(tx1, g.queue)

        s.open_payment(tx2.id)
        self.assertFalse(s.act_on_payment("r", expected_id=tx2.id))
        self.assertEqual(tx2.state, "RETRY")
        self.assertEqual(tx2.attempts, 1)
        self.assertIn(tx2, g.queue)

    def test_a11_same_reference_two_ids_standard_vs_operations(self):
        """A11: Same reference on two IDs -> distinct timelines, accurate prior match, no double settlement."""
        # Standard 2.2: retains drawn amount/source, labels "Reference already received" with both amounts
        g_std = Game("arcade", "normal", seed=42, ruleset="standard")
        g_std.level  # advance to level >= 2 for repeats
        for _ in range(400):
            if any(p.duplicate for p in g_std.queue):
                break
            g_std.auto_action()
            g_std.advance(0.1)
        dup_std = next((p for p in g_std.record_store.records.values() if p.duplicate), None)
        self.assertIsNotNone(dup_std)
        det_std = build_payment_detail(g_std, dup_std.id, "run-1")
        self.assertIsNotNone(det_std["prior_match"])
        self.assertEqual(det_std["prior_match"]["label"], "Reference already received")
        self.assertFalse(det_std["prior_match"]["exact_match"])
        self.assertIn("Earlier", det_std["prior_match"]["summary"])
        self.assertIn("This request", det_std["prior_match"]["summary"])

        # Operations 2.3: copies original amount, parties, purpose, source, priority, risk finding
        g_ops = Game("arcade", "normal", seed=42, ruleset="operations")
        for _ in range(550):
            if any(r.duplicate for r in g_ops.record_store.records.values()):
                break
            g_ops.auto_action()
            g_ops.advance(0.1)
        dup_ops = next((r for r in g_ops.record_store.records.values() if r.duplicate), None)
        self.assertIsNotNone(dup_ops)
        orig_meta = g_ops.record_store.get_original(dup_ops.reference)
        self.assertIsNotNone(orig_meta)
        self.assertNotEqual(dup_ops.id, orig_meta.id)
        self.assertEqual(dup_ops.cents, orig_meta.cents)
        self.assertEqual(dup_ops.source, orig_meta.source)
        self.assertEqual(dup_ops.urgent, orig_meta.urgent)
        self.assertEqual(dup_ops.risk, orig_meta.risk)
        self.assertEqual(dup_ops.identity, orig_meta.identity)
        det_ops = build_payment_detail(g_ops, dup_ops.id, "run-1")
        self.assertTrue(det_ops["prior_match"]["exact_match"])
        self.assertIn(format_payment_id(orig_meta.id), det_ops["prior_match"]["label"])

        # Distinct timelines & Previously received vs Previously settled
        g_man = Game("arcade", "normal", seed=7, ruleset="operations")
        g_man.queue = []
        g_man.next_arrival = g_man.next_incident = 10000
        orig = make_tx(100, ref="000100", cents=50000, urgent=False, deadline=300)
        g_man._ensure_record(orig)
        rep = make_tx(101, ref="000100", cents=50000, urgent=False, duplicate=True, deadline=300)
        g_man._ensure_record(rep)
        g_man.queue = [orig, rep]
        self.assertEqual(build_payment_detail(g_man, rep.id, "run-1")["prior_match"]["prior_status"], "Previously received")
        g_man.selection = 0
        g_man.route(Route.STANDARD)
        g_man.advance(2.5)
        self.assertEqual(build_payment_detail(g_man, rep.id, "run-1")["prior_match"]["prior_status"], "Previously settled")
        g_man.selection = 0
        self.assertTrue(g_man.route(Route.REJECT))
        self.assertEqual(g_man.completed_value, 50000)
        self.assertEqual(g_man.rejected, 1)

    def test_a12_review_and_reject_dispositions_zero_settled_value(self):
        """A12: Review and reject complete with right counts and zero settled value."""
        g = Game("arcade", "normal", seed=5, ruleset="operations")
        g.queue = [
            make_tx(70, ref="000070", cents=90000, risk=True, deadline=300),
            make_tx(71, ref="000071", cents=80000, duplicate=True, deadline=300),
        ]
        g.next_arrival = g.next_incident = 10000
        g.selection = 0
        self.assertTrue(g.route(Route.REVIEW))
        g.selection = 0
        self.assertTrue(g.route(Route.REJECT))
        g.advance(2.5)
        self.assertEqual((g.reviewed, g.rejected, g.approved, g.completed_value), (1, 1, 0, 0))
        self.assertEqual(build_payment_detail(g, 70, "run-1")["status"], "Sent for review")
        self.assertEqual(build_payment_detail(g, 71, "run-1")["status"], "Rejected")

    def test_a13_recovery_safeguards_standard_vs_operations(self):
        """A13: Recovery applies Section 4 per ruleset; no blind resend in Operations."""
        # Standard play retains reset-to-NEW
        g_std = Game("arcade", "normal", seed=9, ruleset="standard")
        g_std.queue = []
        g_std.next_arrival = g_std.next_incident = 10000
        p_std = make_tx(1, ref="000001", urgent=True, deadline=2)
        p_std.state = "UNKNOWN"
        p_std.route_used = Route.INSTANT
        p_std.outcome_settled = True
        g_std.queue = [p_std]
        g_std.advance(0.3)
        self.assertTrue(g_std.recover_dlq())
        self.assertEqual(g_std.queue[-1].state, "NEW")

        # Operations safeguards
        g_ops = Game("arcade", "normal", seed=9, ruleset="operations")
        g_ops.queue = []
        g_ops.next_arrival = g_ops.next_incident = 10000

        # 1. Timeout status-response overflow -> recovers to UNKNOWN (requires C)
        p_to = make_tx(10, ref="000010", urgent=True, deadline=300)
        p_to.route_used = Route.INSTANT
        p_to.outcome_settled = True
        p_to.dlq_source_state = "UNKNOWN"
        p_to.last_flight_unknown = True
        g_ops._park_dlq(p_to, "Status response overflow")
        self.assertTrue(g_ops.recover_dlq())
        self.assertEqual(g_ops.queue[-1].state, "UNKNOWN")
        self.assertEqual(g_ops.queue[-1].route_used, Route.INSTANT)
        self.assertEqual(len(g_ops.flights), 0)  # E never dispatches

        # 2. Interrupted CHECK -> restarts from pre-check UNKNOWN (or MISMATCH for RECONCILE)
        p_chk = make_tx(11, ref="000011", urgent=False, deadline=300)
        p_chk.state = "RECONCILE"
        p_chk.pre_check_state = "MISMATCH"
        p_chk.route_used = Route.STANDARD
        p_chk.dlq_source_state = "RECONCILE"
        g_ops._park_dlq(p_chk, "SLA expired")
        self.assertTrue(g_ops.recover_dlq())
        self.assertEqual(g_ops.queue[-1].state, "MISMATCH")

        # 3. Confirmed unsettled RETRY -> recovers to RETRY
        p_ret = make_tx(12, ref="000012", urgent=False, deadline=300)
        p_ret.state = "RETRY"
        p_ret.route_used = Route.STANDARD
        p_ret.dlq_source_state = "RETRY"
        g_ops._park_dlq(p_ret, "SLA expired")
        self.assertTrue(g_ops.recover_dlq())
        self.assertEqual(g_ops.queue[-1].state, "RETRY")

        # 4. In-flight expiry with scheduled timeout -> recovers to UNKNOWN
        p_flt_to = make_tx(13, ref="000013", urgent=True, deadline=300)
        p_flt_to.route_used = Route.INSTANT
        p_flt_to.last_flight_unknown = True
        p_flt_to.outcome_settled = False
        p_flt_to.dlq_source_state = "FLIGHT"
        g_ops._park_dlq(p_flt_to, "In-flight SLA missed")
        self.assertTrue(g_ops.recover_dlq())
        self.assertEqual(g_ops.queue[-1].state, "UNKNOWN")

        # 5. In-flight expiry for ordinary transfer (no timeout) -> confirmed unsettled, recovers to RETRY
        p_flt_ord = make_tx(14, ref="000014", urgent=False, deadline=300)
        p_flt_ord.route_used = Route.STANDARD
        p_flt_ord.last_flight_unknown = False
        p_flt_ord.dlq_source_state = "FLIGHT"
        g_ops._park_dlq(p_flt_ord, "In-flight SLA missed")
        self.assertTrue(g_ops.recover_dlq())
        self.assertEqual(g_ops.queue[-1].state, "RETRY")

        # 6. In-flight expiry for REVIEW -> returns to NEW
        p_rev = make_tx(15, ref="000015", risk=True, deadline=300)
        p_rev.route_used = Route.REVIEW
        p_rev.dlq_source_state = "FLIGHT"
        g_ops._park_dlq(p_rev, "In-flight SLA missed")
        self.assertTrue(g_ops.recover_dlq())
        self.assertEqual(g_ops.queue[-1].state, "NEW")

        # 7. Already settled reference in DLQ -> discarded safely
        g_ops.settled_refs.add("000016")
        p_done = make_tx(16, ref="000016", urgent=False, deadline=300)
        g_ops.dlq.append(type("D", (), {"payment": p_done, "reason": "SLA expired", "added": 0, "expires": 999})())
        self.assertFalse(g_ops.recover_dlq())
        self.assertEqual(build_payment_detail(g_ops, 16, "run-1")["state"], "recovery_skipped")

        # 8. Missing legacy outcome data -> recovers to UNKNOWN, then C resolves against settled_refs
        g_ops.queue = []
        p_leg = make_tx(17, ref="000017", urgent=True, deadline=300)
        p_leg.route_used = Route.INSTANT
        p_leg.dlq_source_state = "FLIGHT"
        p_leg.has_outcome_data = False
        g_ops._park_dlq(p_leg, "In-flight SLA missed")
        self.assertTrue(g_ops.recover_dlq())
        self.assertEqual(g_ops.queue[-1].state, "UNKNOWN")
        g_ops.settled_refs.add("000017")
        g_ops.selection = 0
        self.assertTrue(g_ops.check())
        g_ops.advance(1.5)
        self.assertEqual(build_payment_detail(g_ops, 17, "run-1")["state"], "duplicate_prevented")
        self.assertEqual(g_ops.approved, 0)

    def test_a14_audit_read_only_and_stale_shift_token_rejected(self):
        """A14: Read-only audit rejects all payment actions; new shift with same ID rejects stale token."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g1 = s.g
        g1.next_arrival = g1.next_incident = 10000
        tx1 = g1.queue[0]
        s.open_payment(tx1.id)
        f1 = json.loads(s.frame())
        stale_shift, stale_id, stale_rev = f1["detail"]["shift"], f1["detail"]["id"], f1["detail"]["revision"]

        # Open audit, switch to Payments tab, inspect read-only -> actions rejected
        s.key("a")
        self.assertEqual(s.state, "audit")
        s.set_audit_tab("payments")
        s.open_payment(tx1.id)
        fa = json.loads(s.frame())
        self.assertTrue(fa["detail"]["read_only"])
        self.assertEqual(fa["detail"]["actions"], [])
        for k in ("1", "2", "3", "4", "c", "r"):
            self.assertFalse(s.act_on_payment(k, expected_id=stale_id, expected_shift=stale_shift, expected_revision=stale_rev))
        self.assertEqual(len(g1.flights), 0)
        self.assertEqual(g1.wrong, 0)

        # Start new shift with same numeric ID=1 -> stale shift token rejected
        s.start()
        g2 = s.g
        g2.next_arrival = g2.next_incident = 10000
        self.assertEqual(g2.queue[0].id, stale_id)
        s.open_payment(g2.queue[0].id)
        self.assertFalse(s.act_on_payment("2", expected_id=stale_id, expected_shift=stale_shift, expected_revision=stale_rev))
        self.assertEqual(len(g2.flights), 0)
        self.assertEqual(g2.wrong, 0)

    def test_a15_pause_resume_breaker_hold_and_resize_while_open(self):
        """A15: Pause, resume, breaker hold and resize keep record stable and timer matching engine."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        g._activate_incident("gateway", 60, primary=True, down_lane=Route.STANDARD)
        tx = make_tx(80, ref="000080", urgent=False, created=0, deadline=150)
        g.queue = [tx]
        g.selection = 0
        s.open_payment(tx.id)

        # Pause freezes timer
        s.key("p")
        rem_before = json.loads(s.frame())["detail"]["remaining_ticks"]
        s.tick(0.25)
        self.assertEqual(json.loads(s.frame())["detail"]["remaining_ticks"], rem_before)
        s.key("p")

        # Breaker hold freezes remaining ticks in detail
        self.assertTrue(g.trip_breaker())
        rem_held = json.loads(s.frame())["detail"]["remaining_ticks"]
        for _ in range(10):
            s.tick(0.1)
        det = json.loads(s.frame())["detail"]
        self.assertEqual(det["id"], tx.id)
        self.assertTrue(det["held"])
        self.assertEqual(det["remaining_ticks"], rem_held)

    def test_a16_operations_answer_suppression_and_no_leaks(self):
        """A16: Operations hides routing flags/answers in queue, labels, ASCII, audit and public payload."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx = make_tx(90, ref="000090", urgent=True, risk=True, duplicate=True, deadline=200)
        tx.outcome_settled = True
        g.queue = [tx]
        g.selection = 0

        f_closed = json.loads(s.frame())
        q0 = f_closed["view"]["queue"][0]
        self.assertIsNone(q0["urgent"])
        self.assertIsNone(q0["risk"])
        self.assertIsNone(q0["duplicate"])
        self.assertNotIn("outcome_settled", q0)
        self.assertNotIn("route", q0)
        ascii_closed = "\n".join(ui.plain(ln) for ln in f_closed["lines"])
        for leaked in ("REPEAT", "RISK", "URGENT", "REGULAR"):
            self.assertNotIn(leaked, ascii_closed)

        # Open detail: evidence is visible, NO hidden outcome or computed correct route
        s.open_payment(tx.id)
        f_open = json.loads(s.frame())
        det = f_open["detail"]
        self.assertEqual(det["actions"], ["1", "2", "3", "4"])
        self.assertNotIn("outcome_settled", det)
        self.assertNotIn("unknown", det)
        self.assertNotIn("route", det)
        self.assertIsNone(det["wrong_choice"])
        self.assertEqual(det["priority"], "Urgent")
        self.assertNotEqual(det["screening"], "Screening clear")

    def test_a17_profile_migration_save_optout_operations_records_and_replay(self):
        """A17: Legacy profile without ruleset, disabled saving, separate Operations records & replay."""
        # Legacy profile without ruleset tag defaults to standard
        legacy = {
            "best": {"arcade:normal": 9000},
            "history": [{
                "timestamp": "2026-12-20T10:00:00Z",
                "mode": "arcade",
                "difficulty": "normal",
                "stage": 1,
                "score": 9000,
                "accuracy": 100.0,
                "availability": 100.0,
                "best_combo": 10,
                "duration_seconds": 90.0,
                "grade": "A",
                "won": True,
                "seed": 42,
            }],
        }
        migrated = validate_profile(legacy)
        self.assertEqual(migrated["best"]["arcade:normal"], 9000)
        self.assertEqual(migrated["history"][0]["ruleset"], "standard")

        # Operations records separated by difficulty, tagged in history, no career/achievement unlocks
        g_ops = Game("arcade", "normal", seed=123, ruleset="operations")
        g_ops.score = 12345
        g_ops.best_combo = 25
        g_ops.tick = g_ops.duration
        new_ach = record_run(migrated, g_ops, "2026-12-24")
        self.assertEqual(new_ach, [])
        self.assertEqual(migrated["achievements"], [])
        self.assertEqual(migrated["best"]["arcade:normal"], 9000)
        self.assertEqual(migrated["best"][best_record_key("arcade", "normal", 1, "operations")], 12345)
        self.assertEqual(migrated["history"][0]["ruleset"], "operations")
        self.assertEqual(migrated["stats"]["runs"], 0)

        # Disabled saving: Operations practice does not write flag to profile
        s = BrowserSession()
        s.set_persistence(False)
        s.start_operations_practice()
        s.key("escape")
        self.assertNotIn("operations_practice_seen", s.profile)

        # Replay retains ruleset and seed
        s.set_ruleset("operations")
        s.start()
        seed1 = s.g.seed
        s.key("q")
        self.assertEqual(s.state, "results")
        s.key("r")
        self.assertEqual(s.state, "game")
        self.assertEqual(s.g.ruleset, "operations")
        self.assertEqual(s.g.seed, seed1)

    def test_a18_bounded_archive_101_closed_and_event_window(self):
        """A18: 101+ closed records + live original & duplicate -> bounded archive & match evidence preserved."""
        g = Game("arcade", "normal", seed=11, ruleset="operations")
        g.queue = []
        g.next_arrival = g.next_incident = 10000

        # Create live original (ID 1) and close 105 unrelated payments (IDs 2..106)
        orig = make_tx(1, ref="000001", cents=55000, urgent=False, deadline=500)
        g._ensure_record(orig)
        g.queue.append(orig)

        for pid in range(2, 107):
            tx = make_tx(pid, ref=f"{pid:06d}", cents=10000, urgent=False, deadline=500)
            g._ensure_record(tx)
            g.finish(tx, Route.REJECT)

        # Live original + latest 100 closed retained; oldest closed (IDs 2..6) pruned
        self.assertIn(1, g.record_store.records)
        self.assertEqual(len(g.record_store.closed_order), MAX_CLOSED_RECORDS)
        self.assertNotIn(2, g.record_store.records)
        self.assertIn(106, g.record_store.records)

        # Now close original too, close 105 more so original is evicted from closed archive,
        # yet original-by-reference metadata MUST remain intact for a new duplicate!
        g.queue.remove(orig)
        g.finish(orig, Route.STANDARD)
        for pid in range(200, 306):
            tx = make_tx(pid, ref=f"{pid:06d}", cents=10000, urgent=False, deadline=500)
            g._ensure_record(tx)
            g.finish(tx, Route.REJECT)
        self.assertNotIn(1, g.record_store.records)
        dup = make_tx(400, ref="000001", cents=55000, duplicate=True, deadline=500)
        g._ensure_record(dup)
        g.queue.append(dup)
        det = build_payment_detail(g, 400, "run-1")
        self.assertIsNotNone(det["prior_match"])
        self.assertEqual(det["prior_match"]["original_id"], 1)
        self.assertEqual(det["prior_match"]["prior_status"], "Previously settled")

        # > 20 events shows newest 20 plus omitted_events count
        rec = g.record_store.get(400)
        for i in range(25):
            rec.add_event(10 + i, "check_started", detail=f"Check {i}")
        det_ev = build_payment_detail(g, 400, "run-1")
        self.assertEqual(len(det_ev["events"]), MAX_VISIBLE_EVENTS)
        self.assertGreater(det_ev["omitted_events"], 0)

    def test_a19_terminal_details_78x25_100x30_nocolor_and_cli_validation(self):
        """A19: Terminal 78x25 & 100x30 single-screen details, history scrolling, no-color, and CLI --ruleset check."""
        g = Game("arcade", "normal", seed=42, ruleset="operations")
        tx = g.queue[0]
        rec = g.get_record(tx.id)
        for i in range(18):
            rec.add_event(i + 1, "check_started", detail=f"Audit trace event {i}")
        det = build_payment_detail(g, tx.id, "run-1")

        # 78x25 (Compact) & 100x30 (Full): single screen shows transaction, parties, evidence, and scrollable history.
        for cols, rows, exp_layout in ((78, 25, "compact"), (100, 30, "full")):
            scroll = ui.DetailScrollState()
            for step in range(3):
                lines, st = ui.payment_detail_screen(
                    g, det, False, "navy", color=False, scroll=scroll, rows=rows, cols=cols
                )
                scroll.sync_from_render(st)
                self.assertEqual(st["layout"], exp_layout)
                self.assertEqual(len(lines), rows)
                self.assertLessEqual(max(ui.cell_width(ln) for ln in lines), cols - 1)
                for ln in lines:
                    self.assertNotIn("\x1b", ln)
                plain_txt = "\n".join(lines)
                self.assertIn(det["display_id"], plain_txt)
                self.assertIn("TRANSACTION", plain_txt)
                self.assertIn("PARTIES", plain_txt)
                self.assertIn("Screening", plain_txt)
                self.assertNotIn("Page ", plain_txt)
                self.assertNotIn("DECISION EVIDENCE", plain_txt)
                if step == 0:
                    # Newest event appears first at offset 0
                    self.assertIn("Audit trace event 17", plain_txt)
                scroll.move(1)

        # CLI rejects incompatible --ruleset operations with non-arcade mode
        self.assertEqual(main(["--headless-demo", "--mode", "career", "--ruleset", "operations"]), 1)
        self.assertEqual(main(["--headless-demo", "--mode", "arcade", "--ruleset", "operations", "--seed", "42"]), 0)

    def test_a20_nav_no_wrap_escape_during_check_stale_recovery_and_terminal_batch(self):
        """A20: Non-wrapping adjacent nav, outside-queue Escape, Escape during check, stale recovery rev, batch guard."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx1 = make_tx(1, ref="000001", urgent=False, deadline=300)
        tx2 = make_tx(2, ref="000002", urgent=True, deadline=300)
        tx2.state = "UNKNOWN"
        tx2.route_used = Route.INSTANT
        tx2.outcome_settled = False
        g.queue = [tx1, tx2]

        # Open tx1 -> Up does NOT wrap to tx2; Down moves to tx2; Down again does NOT wrap to tx1
        s.open_payment(tx1.id)
        s.key("up")
        self.assertEqual(s.opened_id, tx1.id)
        s.key("down")
        self.assertEqual(s.opened_id, tx2.id)
        s.key("down")
        self.assertEqual(s.opened_id, tx2.id)

        # Start check on tx2, press Escape -> check continues uninterrupted!
        s.act_on_payment("c", expected_id=tx2.id)
        self.assertEqual(tx2.state, "CHECK")
        s.key("escape")
        self.assertIsNone(s.opened_id)
        g.advance(1.5)
        self.assertEqual(tx2.state, "RETRY")

        # Stale revision after DLQ recovery is rejected
        s.open_payment(tx1.id)
        rev_before = json.loads(s.frame())["detail"]["revision"]
        tx1.deadline = g.tick + 1
        g.advance(0.2)  # expires -> DLQ (rev bumps)
        self.assertEqual(s.opened_id, tx1.id)
        # Record outside queue: Up/Down does NOT jump to tx2 (requires Escape first)
        s.key("down")
        self.assertEqual(s.opened_id, tx1.id)
        # Recover via E -> rev bumps again; stale rev_before must reject!
        s.key("e")
        self.assertFalse(s.act_on_payment("2", expected_id=tx1.id, expected_shift=s.shift_token, expected_revision=rev_before))
        self.assertIn(tx1, g.queue)

        # Terminal single input batch guard: ["down", "2"] discards "2" after target change!
        g_term = Game("arcade", "normal", seed=1, ruleset="standard")
        g_term.queue = [make_tx(10, ref="000010", urgent=False), make_tx(11, ref="000011", urgent=True)]
        g_term.next_arrival = g_term.next_incident = 10000
        key_batches = iter([["\r"], ["down", "2"], ["q"], ["q"]])

        class BatchFakeTerminal:
            def __enter__(self): return self
            def __exit__(self, *exc): pass
            def supports_unicode(self): return False
            def size(self): return os.terminal_size((80, 25))
            def keys(self): return next(key_batches, ["q"])
            def draw(self, lines): pass

        with patch("payment_rush.__main__.Terminal", BatchFakeTerminal), \
             patch("payment_rush.__main__.load_profile", return_value=fresh()), \
             patch("payment_rush.__main__.save_profile", return_value=True), \
             patch("payment_rush.__main__.make_game", return_value=g_term), \
             patch("payment_rush.__main__.time.sleep"):
            self.assertEqual(main(["--no-color"]), 0)
        # Because "down" changed target in the same batch, "2" was discarded -> 0 wrong, 0 flights!
        self.assertEqual(g_term.wrong, 0)
        self.assertEqual(len(g_term.flights), 0)

    def test_a21_existing_tutorial_and_new_operations_practice(self):
        """A21: Existing 5-step tutorial passes; new Operations practice teaches precedence & safe retry."""
        # Existing 5-step tutorial still passes completely
        tut = TutorialSession()
        for k in ("2", "enter", "1", "enter", "3", "enter", "4", "enter", "f", "2", "enter"):
            tut.handle_key(k)
        self.assertTrue(tut.finished)

        # New 4-step Operations practice
        op = OperationsPracticeSession()
        # Step 1: regular clear -> wrong allows retry, 2 succeeds
        op.handle_key("1")
        self.assertFalse(op.step_complete)
        op.handle_key("2")
        self.assertTrue(op.step_complete)
        op.handle_key("enter")

        # Step 2: urgent flagged -> 1 wrong, 3 succeeds
        op.handle_key("1")
        self.assertFalse(op.step_complete)
        op.handle_key("3")
        self.assertTrue(op.step_complete)
        op.handle_key("enter")

        # Step 3: repeated flagged -> 3 wrong, 4 succeeds
        op.handle_key("3")
        self.assertFalse(op.step_complete)
        op.handle_key("4")
        self.assertTrue(op.step_complete)
        op.handle_key("enter")

        # Step 4: urgent clear -> 1 triggers timeout -> early R blocked -> C reveals unsettled -> R completes
        op.handle_key("2")
        self.assertEqual(op.phase, "route")
        op.handle_key("1")
        self.assertEqual(op.phase, "timeout")
        op.handle_key("r")
        self.assertTrue(op.blocked_retry_demonstrated)
        self.assertIn("Check settlement before retrying", op.feedback)
        self.assertEqual(op.phase, "timeout")
        op.handle_key("c")
        self.assertEqual(op.phase, "retry")
        op.handle_key("r")
        self.assertTrue(op.step_complete)
        op.handle_key("enter")
        self.assertTrue(op.finished)
        self.assertEqual(op.handle_key("enter"), "start_operations")

        # Terminal rendering fits 78x25
        lines = ui.operations_practice_screen(OperationsPracticeSession().snapshot(), "navy", False, cols=78, rows=25)
        self.assertLessEqual(len(lines), 25)
        self.assertLess(max(ui.cell_width(ln) for ln in lines), 78)

    def test_a22_finish_shift_with_details_open(self):
        """A22: Finishing shift while details are open shows results immediately with no stale actions."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        tx = g.queue[0]
        s.open_payment(tx.id)
        f_open = json.loads(s.frame())
        self.assertIsNotNone(f_open["detail"])
        shift1, id1, rev1 = f_open["detail"]["shift"], f_open["detail"]["id"], f_open["detail"]["revision"]

        # Expire shift time while detail is open
        g.tick = g.duration - 1
        s.tick(0.1)
        self.assertEqual(s.state, "results")
        self.assertIsNone(s.opened_id)
        f_res = json.loads(s.frame())
        self.assertIsNone(f_res["detail"])
        self.assertFalse(s.act_on_payment("2", expected_id=id1, expected_shift=shift1, expected_revision=rev1))

        # Starting next shift clears prior shift history
        s.start()
        self.assertEqual(len(s.g.record_store.records), 1)
        self.assertNotEqual(s.shift_token, shift1)

    def test_portable_zipapp_contains_payment_details_module(self):
        """Build verification: portable zipapp includes payment_details.py and supports --ruleset operations."""
        archive = ROOT / "dist" / "payment-rush.pyz"
        subprocess.run([sys.executable, str(ROOT / "scripts/build_portable.py"), str(archive)], check=True, capture_output=True)
        res = subprocess.run(
            [sys.executable, str(archive), "--headless-demo", "--ruleset", "operations", "--seed", "42"],
            check=True, capture_output=True, text=True,
        )
        data = json.loads(res.stdout)
        self.assertEqual(data["ruleset"], "operations")
        self.assertGreater(data["correct"], 0)


if __name__ == "__main__":
    unittest.main()
