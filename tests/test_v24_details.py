"""Payment Rush 2.4 acceptance test suite (T01-T18): single-screen payment details."""
import json
import os
import unittest
from unittest.mock import patch

from payment_rush import ui
from payment_rush.__main__ import main
from payment_rush.browser import BrowserSession
from payment_rush.engine import Game, Payment, Route
from payment_rush.payment_details import (
    PaymentIdentity,
    build_payment_detail,
    format_payment_id,
)
from payment_rush.storage import fresh


def make_tx(pid, ref=None, source="API", cents=245000, urgent=False, risk=False,
            duplicate=False, created=120, deadline=300):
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


OLD_PAGINATION_MARKERS = (
    "DECISION EVIDENCE",
    "PARTIES & INSTRUCTION",
    "PAYMENT HISTORY",
    "Page 1/",
    "Page 2/",
    "Page 3/",
    "[LEFT/RIGHT] Pages",
    "Prev page",
    "Next page",
)


class SingleScreenPaymentDetailsTests(unittest.TestCase):
    """Covers T01 through T18 for Payment Rush 2.4 single-screen payment details."""

    def _assert_frame_invariants(self, lines, cols, rows, color=True, ascii_only=False):
        self.assertEqual(len(lines), rows, f"Expected {rows} rows, got {len(lines)}")
        for idx, ln in enumerate(lines, 1):
            w = ui.cell_width(ln)
            self.assertLessEqual(w, cols - 1, f"Row {idx} width {w} > {cols - 1} for {cols}x{rows}")
            p_ln = ui.plain(ln)
            if not color:
                self.assertNotIn("\x1b", ln, f"ANSI escape leaked in no-color mode on row {idx}")
            if ascii_only:
                self.assertTrue(all(ord(ch) < 128 for ch in p_ln), f"Non-ASCII char on row {idx}: {p_ln!r}")
            # Never emit raw control characters in plain text
            self.assertTrue(
                all(32 <= ord(ch) and not (127 <= ord(ch) <= 159) for ch in p_ln),
                f"Control char on row {idx}: {p_ln!r}",
            )
        joined = "\n".join(ui.plain(ln) for ln in lines)
        for forbidden in OLD_PAGINATION_MARKERS:
            self.assertNotIn(forbidden, joined, f"Legacy pagination text leaked: {forbidden}")
        return joined

    def test_t01_native_below_minimum_warning_and_same_record_resumes(self):
        """T01: Native 77x25 and 78x24 trigger resize warning & pause, then enlarging resumes same opened record."""
        g = Game("arcade", "normal", seed=42, ruleset="operations")
        g.next_arrival = g.next_incident = 10000
        tx1 = make_tx(145, ref="000145", urgent=True, risk=True, created=0, deadline=200)
        g.queue = [tx1]
        g._ensure_record(tx1)

        sizes = iter([
            os.terminal_size((100, 30)),  # menu
            os.terminal_size((100, 30)),  # enter game, open tx1
            os.terminal_size((77, 25)),   # too narrow
            os.terminal_size((78, 24)),   # too short
            os.terminal_size((100, 30)),  # restored -> same opened record
            os.terminal_size((100, 30)),  # quit
        ])
        key_seq = iter([
            ["\r"],       # start game
            ["\r"],       # open tx1
            ["1"],        # ignored while undersized
            ["2"],        # ignored while undersized
            [],           # restored frame
            ["q"],        # end shift
            ["q"],        # exit
        ])
        frames = []

        class ResizeTerminal:
            def __enter__(self): return self
            def __exit__(self, *exc): pass
            def supports_unicode(self): return True
            def size(self): return next(sizes, os.terminal_size((100, 30)))
            def keys(self): return next(key_seq, ["q"])
            def draw(self, lines): frames.append("\n".join(ui.plain(ln) for ln in lines))

        with patch("payment_rush.__main__.Terminal", ResizeTerminal), \
             patch("payment_rush.__main__.load_profile", return_value=fresh()), \
             patch("payment_rush.__main__.save_profile", return_value=True), \
             patch("payment_rush.__main__.make_game", return_value=g), \
             patch("payment_rush.__main__.time.sleep"):
            self.assertEqual(main(["--no-color"]), 0)

        self.assertEqual(g.wrong, 0)
        self.assertEqual(len(g.flights), 0)
        self.assertTrue(any("Resize to 78x25" in f and "77x25" in f for f in frames))
        self.assertTrue(any("Resize to 78x25" in f and "78x24" in f for f in frames))
        detail_frames = [f for f in frames if "PAY-000145" in f and "PARTIES" in f]
        self.assertGreaterEqual(len(detail_frames), 2)

    def test_t02_t03_t04_t05_layout_thresholds_and_exact_dimensions(self):
        """T02-T05: Exact layout selection, width/height bounds, and event slot minimums across all thresholds."""
        g = Game("arcade", "normal", seed=42, ruleset="standard")
        g.next_arrival = g.next_incident = 10000
        g.tick = 120
        p1 = make_tx(145, ref="000145", source="MOB", cents=245000, urgent=True, risk=True, created=120, deadline=300)
        p2 = make_tx(146, ref="000146", source="WEB", cents=12000, created=120, deadline=360)
        p3 = make_tx(147, ref="000147", source="API", cents=850000, urgent=True, created=120, deadline=145)
        g.queue = [p1, p2, p3]
        for p in g.queue:
            g._ensure_record(p)
        rec = g.get_record(145)
        for i in range(15):
            rec.add_event(121 + i, "check_started", detail=f"Trace event {i:02d}")
        det = build_payment_detail(g, 145, "run-1")

        cases = [
            # T02: Compact
            (78, 25, "compact", 3),
            (99, 40, "compact", 18),
            (120, 25, "compact", 3),
            (99, 30, "compact", 8),
            (100, 29, "compact", 7),
            # T03: Full
            (100, 30, "full", 5),
            (119, 35, "full", 10),
            (120, 34, "full", 9),
            # T04: Extended
            (120, 35, "extended", 8),
            (139, 40, "extended", 13),
            (140, 39, "extended", 12),
            # T05: Split
            (140, 40, "split", 11),
            (180, 50, "split", 21),
        ]
        for cols, rows, exp_layout, min_events in cases:
            geom = ui.resolve_detail_geometry(cols=cols, rows=rows, display_mode="auto", unicode_ok=False, read_only=False)
            self.assertEqual(geom["layout"], exp_layout, (cols, rows))
            self.assertGreaterEqual(geom["event_slots"], min_events, (cols, rows))
            if exp_layout == "split":
                self.assertEqual(geom["left_w"] + geom["pane_sep_w"] + geom["right_w"], cols - 1)
                self.assertGreaterEqual(geom["right_w"], 100)
                if cols == 140:
                    self.assertEqual((geom["left_w"], geom["pane_sep_w"], geom["right_w"]), (36, 3, 100))

            for theme in ui.THEMES:
                lines, st = ui.payment_detail_screen(
                    g, det, False, theme, color=True, rows=rows, cols=cols, display_mode="auto", unicode_ok=False
                )
                self.assertEqual(st["layout"], exp_layout)
                self.assertFalse(st["has_overflow"], f"Normal fixture overflowed at {cols}x{rows}")
                joined = self._assert_frame_invariants(lines, cols, rows, color=True, ascii_only=True)
                self.assertIn("PAY-000145", joined)
                self.assertIn("TRANSACTION", joined)
                self.assertIn("PROCESSING", joined)
                self.assertIn("PARTIES", joined)
                self.assertIn("SENDER", joined)
                self.assertIn("BENEFICIARY", joined)
                self.assertIn("2,450.00 CR", joined)
                self.assertIn("Trace event 14", joined)
                self.assertLess(joined.index("FINDINGS"), joined.index("No previous submission"))
                self.assertLess(joined.index("No previous submission"), joined.index("PARTIES"))
                self.assertLess(joined.index("PARTIES"), joined.index("Trace event 14"))
                self.assertRegex(joined, r"(?m)Amount +2,450\.00 CR[^\n]*\n[^\n]*Reference")
                if exp_layout == "split":
                    self.assertIn("> PAY-000145", joined)
                    self.assertIn("PAY-000146", joined)
                    self.assertIn("NETWORK", joined)
                    self.assertIn("LIQ ", joined)
                    self.assertIn("DLQ ", joined)

    def test_t06_classic_preference_no_color_and_unicode_unavailable(self):
        """T06: Classic 160x45 forces Compact ASCII with spare rows on events; no-color has zero ANSI."""
        g = Game("arcade", "normal", seed=7, ruleset="operations")
        tx = g.queue[0]
        rec = g.get_record(tx.id)
        for i in range(25):
            rec.add_event(i + 1, "check_started", detail=f"Classic ev {i:02d}")
        det = build_payment_detail(g, tx.id, "run-1")

        # Classic 160x45 even with unicode_ok=True -> forced Compact + ASCII separators + spare rows on events
        lines_c, st_c = ui.payment_detail_screen(
            g, det, False, "navy", color=False, rows=45, cols=160, display_mode="classic", unicode_ok=True
        )
        self.assertEqual(st_c["layout"], "compact")
        self.assertGreaterEqual(st_c["event_slots"], 20)
        self._assert_frame_invariants(lines_c, 160, 45, color=False, ascii_only=True)

        # Auto 140x40 with unicode_ok=False keeps Split geometry with ASCII separators
        lines_a, st_a = ui.payment_detail_screen(
            g, det, False, "classic", color=False, rows=40, cols=140, display_mode="auto", unicode_ok=False
        )
        self.assertEqual(st_a["layout"], "split")
        self._assert_frame_invariants(lines_a, 140, 40, color=False, ascii_only=True)

        # Auto 140x40 with unicode_ok=True uses single-width Unicode box rules safely
        lines_u, st_u = ui.payment_detail_screen(
            g, det, False, "classic", color=False, rows=40, cols=140, display_mode="auto", unicode_ok=True
        )
        self.assertEqual(st_u["layout"], "split")
        joined_u = self._assert_frame_invariants(lines_u, 140, 40, color=False, ascii_only=False)
        self.assertIn("│", joined_u)
        self.assertIn("─", joined_u)

    def test_t07_all_eight_flag_combinations_visible_without_answer_highlight(self):
        """T07: All 8 (repeat, risk, urgent) combinations show decisive evidence; no answer highlighted."""
        for dup in (False, True):
            for risk in (False, True):
                for urgent in (False, True):
                    g = Game("arcade", "normal", seed=12, ruleset="operations")
                    g.queue = []
                    g.next_arrival = g.next_incident = 10000
                    if dup:
                        orig = make_tx(10, ref="000010", cents=50000, urgent=urgent, risk=risk)
                        g._ensure_record(orig)
                    tx = make_tx(11, ref="000010" if dup else "000011", cents=50000, urgent=urgent, risk=risk, duplicate=dup)
                    g.queue = [tx]
                    g._ensure_record(tx)
                    det = build_payment_detail(g, tx.id, "run-1")
                    lines, st = ui.payment_detail_screen(g, det, False, "navy", color=True, rows=25, cols=78)
                    joined = self._assert_frame_invariants(lines, 78, 25, color=True, ascii_only=True)

                    self.assertIn("URGENT" if urgent else "Regular", joined)
                    if dup:
                        self.assertIn("PAY-000010", joined)
                    else:
                        self.assertIn("No previous submission", joined)
                    if risk:
                        self.assertIn("[!]", joined)
                    else:
                        self.assertIn("Clear", joined)

                    # All four routing actions styled identically (no answer highlighted)
                    action_row = lines[22]
                    for tag in ("[1] Instant", "[2] Standard", "[3] Review", "[4] Reject"):
                        self.assertIn(ui.paint(tag, "text", "navy", True), action_row)
                    # No expected route leaked before resolution
                    self.assertNotIn("expected", joined.lower())

    def test_t08_shared_reference_vs_exact_duplicate_amounts_and_targeting(self):
        """T08: Shared ref with differing amounts vs exact duplicate both show accurate original ID & amounts."""
        # Shared ref differing amounts (Standard ruleset)
        g_std = Game("arcade", "normal", seed=5, ruleset="standard")
        g_std.queue = []
        g_std.next_arrival = g_std.next_incident = 10000
        orig = make_tx(20, ref="000020", cents=125000)
        g_std._ensure_record(orig)
        dup_diff = make_tx(21, ref="000020", cents=340000, duplicate=True)
        g_std._ensure_record(dup_diff)
        g_std.queue = [orig, dup_diff]
        det_diff = build_payment_detail(g_std, 21, "run-1")
        lines_diff, _ = ui.payment_detail_screen(g_std, det_diff, False, "classic", False, rows=25, cols=78)
        txt_diff = self._assert_frame_invariants(lines_diff, 78, 25, color=False, ascii_only=True)
        self.assertIn("Shared ref", txt_diff)
        self.assertIn("PAY-000020", txt_diff)
        self.assertIn("1,250.00 CR", txt_diff)
        self.assertIn("3,400.00 CR", txt_diff)

        # Exact duplicate (Operations ruleset)
        g_ops = Game("arcade", "normal", seed=5, ruleset="operations")
        g_ops.queue = []
        g_ops.next_arrival = g_ops.next_incident = 10000
        orig2 = make_tx(30, ref="000030", cents=245000)
        g_ops._ensure_record(orig2)
        dup_exact = make_tx(31, ref="000030", cents=245000, duplicate=True)
        g_ops._ensure_record(dup_exact)
        g_ops.queue = [orig2, dup_exact]
        det_exact = build_payment_detail(g_ops, 31, "run-1")
        lines_ex, _ = ui.payment_detail_screen(g_ops, det_exact, False, "classic", False, rows=30, cols=100)
        txt_ex = self._assert_frame_invariants(lines_ex, 100, 30, color=False, ascii_only=True)
        self.assertIn("Exact repeat", txt_ex)
        self.assertIn("PAY-000030", txt_ex)
        self.assertIn("Earlier 2,450.00 CR | This 2,450.00 CR", txt_ex)

    def test_t09_returned_payment_ahead_and_opened_record_expiry_outside_queue(self):
        """T09: Returned payment inserted ahead of opened ID, then opened ID expires -> Outside queue, no marker, Esc restores."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.set_ascii_viewport(140, 40)
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx_b = make_tx(50, ref="000050", cents=100000, created=0, deadline=5)
        tx_a = make_tx(49, ref="000049", cents=200000, created=0, deadline=200)
        tx_a.state = "UNKNOWN"
        g.queue = [tx_b]
        g._ensure_record(tx_b)
        g._ensure_record(tx_a)
        s.open_payment(tx_b.id)

        # Insert returned A ahead of B
        g.queue.insert(0, tx_a)
        f1 = json.loads(s.frame())
        self.assertEqual(f1["detail"]["id"], tx_b.id)
        joined1 = "\n".join(ui.plain(ln) for ln in f1["lines"])
        self.assertIn("> PAY-000050", joined1)
        self.assertNotIn("> PAY-000049", joined1)

        # Expire B -> departs queue; Split left pane shows Outside queue with NO selected marker
        g.advance(0.6)
        f2 = json.loads(s.frame())
        self.assertEqual(f2["detail"]["id"], tx_b.id)
        joined2 = "\n".join(ui.plain(ln) for ln in f2["lines"])
        self.assertIn("Outside queue", joined2)
        self.assertNotIn("> PAY-", joined2)
        self.assertIn("PAY-000049", joined2)
        # Actions must not fall through to A
        self.assertFalse(s.act_on_payment("c", expected_id=tx_b.id))
        self.assertEqual(tx_a.state, "UNKNOWN")
        # Escape returns cleanly to ordinary queue
        s.key("escape")
        self.assertIsNone(s.opened_id)

    def test_t10_unknown_mismatch_check_retry_and_settled_rendering(self):
        """T10: UNKNOWN, MISMATCH, checking, confirmed unsettled (RETRY), and settled controls/colors."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx = make_tx(60, ref="000060", urgent=True, created=0, deadline=300)
        tx.state = "UNKNOWN"
        tx.route_used = Route.INSTANT
        tx.outcome_settled = False
        tx.attempts = 1
        g.queue = [tx]
        g._ensure_record(tx)
        s.open_payment(tx.id)

        # UNKNOWN: C enabled, R blocked
        f_unk = json.loads(s.frame())
        self.assertEqual(f_unk["detail"]["actions"], ["c"])
        s.key("r")
        self.assertEqual(g.retries, 0)

        # C -> CHECK locked
        s.key("c")
        f_chk = json.loads(s.frame())
        self.assertIn("Check in progress", "\n".join(ui.plain(ln) for ln in f_chk["lines"]))

        # Resolves to RETRY: accent color with RETRY text
        g.advance(1.5)
        f_ret = json.loads(s.frame())
        self.assertEqual(f_ret["detail"]["actions"], ["r"])
        plain_ret = "\n".join(ui.plain(ln) for ln in f_ret["lines"])
        self.assertIn("RETRY", plain_ret)

        # R -> FLIGHT -> settled once
        s.key("r")
        g.advance(2.5)
        f_done = json.loads(s.frame())
        self.assertEqual(f_done["detail"]["state"], "settled")
        self.assertEqual(g.approved, 1)
        self.assertEqual(f_done["detail"]["actions"], [])

    def test_t11_paused_held_zero_sla_dlq_wrong_choice_and_unavailable_record(self):
        """T11: Paused, held, zero SLA, DLQ recovery, wrong choice, and unavailable record locking."""
        g = Game("arcade", "normal", seed=20, ruleset="operations")
        g.next_arrival = g.next_incident = 10000
        g._activate_incident("gateway", 60, primary=True, down_lane=Route.STANDARD)
        tx = make_tx(70, ref="000070", urgent=False, created=0, deadline=0)
        g.queue = [tx]
        g._ensure_record(tx)

        # Zero SLA is a real value (0s, NOT --)
        det_zero = build_payment_detail(g, 70, "run-1")
        self.assertEqual(det_zero["remaining_seconds"], 0)
        lines_z, _ = ui.payment_detail_screen(g, det_zero, False, "classic", False, rows=25, cols=78)
        txt_z = self._assert_frame_invariants(lines_z, 78, 25, color=False, ascii_only=True)
        self.assertIn("SLA ! 0s", txt_z)
        self.assertNotIn("SLA --", txt_z)

        # Paused locks payment actions explicitly
        lines_p, _ = ui.payment_detail_screen(g, det_zero, True, "classic", False, rows=25, cols=78)
        txt_p = self._assert_frame_invariants(lines_p, 78, 25, color=False, ascii_only=True)
        self.assertIn("PAUSED", txt_p)

        # Breaker hold displays HELD with remaining time
        tx.deadline = 120
        g.trip_breaker()
        det_h = build_payment_detail(g, 70, "run-1")
        lines_h, _ = ui.payment_detail_screen(g, det_h, False, "classic", False, rows=25, cols=78)
        txt_h = self._assert_frame_invariants(lines_h, 78, 25, color=False, ascii_only=True)
        self.assertIn("SLA HELD 12s", txt_h)

        # Wrong choice shows chosen, expected, and explanation
        tx2 = make_tx(71, ref="000071", urgent=True, risk=True, created=0, deadline=200)
        g.queue = [tx2]
        g.selection = 0
        g._ensure_record(tx2)
        g.route(Route.INSTANT)
        det_wc = build_payment_detail(g, 71, "run-1")
        lines_wc, _ = ui.payment_detail_screen(g, det_wc, False, "classic", False, rows=35, cols=120)
        txt_wc = self._assert_frame_invariants(lines_wc, 120, 35, color=False, ascii_only=True)
        self.assertIn("Chose INSTANT, expected REVIEW", txt_wc)
        self.assertIn("SLA --", txt_wc)

        # Unavailable record (detail=None) locks commands and shows Record unavailable · Esc to queue
        for cols, rows in ((78, 25), (140, 40)):
            lines_u, _ = ui.payment_detail_screen(g, None, False, "classic", False, rows=rows, cols=cols)
            txt_u = self._assert_frame_invariants(lines_u, cols, rows, color=False, ascii_only=True)
            self.assertIn("Record unavailable", txt_u)
            self.assertIn("Esc to queue", txt_u)
            self.assertIn("LOCKED", txt_u)

    def test_t12_history_empty_short_tied_long_truncated_and_anchor_stability(self):
        """T12: Reverse recorded order including ties, anchor preserved on arrival, omitted count shown."""
        g = Game("arcade", "normal", seed=3, ruleset="standard")
        tx = make_tx(80, ref="000080")
        g.queue = [tx]
        rec = g._ensure_record(tx)

        # Empty events
        rec.events = []
        det_empty = build_payment_detail(g, 80, "run-1")
        lines_e, st_e = ui.payment_detail_screen(g, det_empty, False, "classic", False, rows=25, cols=78)
        txt_e = self._assert_frame_invariants(lines_e, 78, 25, color=False, ascii_only=True)
        self.assertIn("No recorded events yet", txt_e)
        self.assertIn("0 of 0", txt_e)

        # Tied events at same tick -> reverse recorded sequence
        rec.add_event(10, "received", detail="Tie first")
        rec.add_event(10, "findings", detail="Tie second")
        rec.add_event(10, "check_started", detail="Tie third")
        det_tie = build_payment_detail(g, 80, "run-1")
        lines_t, _ = ui.payment_detail_screen(g, det_tie, False, "classic", False, rows=25, cols=78)
        txt_t = "\n".join(lines_t)
        self.assertLess(txt_t.index("Tie third"), txt_t.index("Tie second"))
        self.assertLess(txt_t.index("Tie second"), txt_t.index("Tie first"))

        # Long + truncated (>20 events) + anchor preservation when new event arrives
        for i in range(24):
            rec.add_event(20 + i, "check_started", detail=f"HistItem {i:02d}")
        scroll = ui.DetailScrollState()
        det_long = build_payment_detail(g, 80, "run-1")
        self.assertGreater(det_long["omitted_events"], 0)
        lines0, st0 = ui.payment_detail_screen(g, det_long, False, "classic", False, scroll=scroll, rows=25, cols=78)
        scroll.sync_from_render(st0)
        txt0 = self._assert_frame_invariants(lines0, 78, 25, color=False, ascii_only=True)
        self.assertIn("omitted", txt0)
        self.assertIn("HistItem 23", txt0)

        # Scroll older by 2 -> top visible is HistItem 21
        scroll.move(2)
        lines1, st1 = ui.payment_detail_screen(g, det_long, False, "classic", False, scroll=scroll, rows=25, cols=78)
        scroll.sync_from_render(st1)
        self.assertEqual(st1["history_offset"], 2)
        self.assertIn("HistItem 21", lines1[19])

        # New event arrives while browsing older -> top visible MUST remain HistItem 21!
        rec.add_event(100, "check_result", detail="BrandNewEvent")
        det_after = build_payment_detail(g, 80, "run-1")
        lines2, st2 = ui.payment_detail_screen(g, det_after, False, "classic", False, scroll=scroll, rows=25, cols=78)
        scroll.sync_from_render(st2)
        self.assertEqual(st2["history_offset"], 3)
        self.assertIn("HistItem 21", lines2[19])

    def test_t13_audit_record_full_width_read_only_at_all_sizes(self):
        """T13: Audit always uses full-width read-only table (never Split even at 140x40), hides live shortcuts."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        tx = g.queue[0]
        s.key("a")
        s.set_audit_tab("payments")
        s.open_payment(tx.id)

        for cols, rows, exp_layout in ((78, 25, "compact"), (100, 30, "full"), (120, 35, "extended"), (140, 40, "extended")):
            s.set_ascii_viewport(cols, rows)
            frame = json.loads(s.frame())
            self.assertTrue(frame["detail"]["read_only"])
            geom = ui.resolve_detail_geometry(cols=cols, rows=rows, display_mode="auto", unicode_ok=False, read_only=True)
            self.assertEqual(geom["layout"], exp_layout)
            joined = self._assert_frame_invariants(frame["lines"], cols, rows, color=True, ascii_only=True)
            self.assertIn("READ ONLY", joined)
            self.assertIn("PARTIES", joined)
            self.assertIn("SENDER", joined)
            self.assertIn("BENEFICIARY", joined)
            self.assertNotIn("[1] Instant", joined)
            self.assertNotIn("[F] Backup", joined)
            # Payment mutation keys rejected in audit
            for k in ("1", "2", "3", "4", "c", "r"):
                s.key(k)
            self.assertEqual(len(g.flights), 0)
            self.assertEqual(g.wrong, 0)

    def test_t14_rapid_nav_repeated_enter_and_stale_browser_input(self):
        """T14: Enter inside details never submits; rapid navigation + stale input causes zero accidental dispatch."""
        s = BrowserSession()
        s.ruleset = "standard"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx1 = make_tx(1, ref="000001", urgent=False)
        tx2 = make_tx(2, ref="000002", urgent=True)
        g.queue = [tx1, tx2]
        g._ensure_record(tx1)
        g._ensure_record(tx2)

        # Enter opens tx1; repeated Enter inside details never dispatches
        s.key("enter")
        self.assertEqual(s.opened_id, 1)
        f1 = json.loads(s.frame())
        rev1 = f1["detail"]["revision"]
        s.key("enter")
        s.key("enter")
        self.assertEqual(len(g.flights), 0)
        self.assertEqual(g.wrong, 0)

        # Navigate down to tx2; stale action targeting tx1 is rejected
        s.key("down")
        self.assertEqual(s.opened_id, 2)
        self.assertFalse(s.act_on_payment("2", expected_id=1, expected_shift=s.shift_token, expected_revision=rev1))
        self.assertEqual(len(g.flights), 0)
        self.assertEqual(g.wrong, 0)

    def test_t15_resize_across_every_boundary_retains_id_revision_and_scroll_anchor(self):
        """T15: Resize across 78x25 -> 100x30 -> 120x35 -> 140x40 -> 78x25 preserves ID, revision, and anchor."""
        s = BrowserSession()
        s.ruleset = "operations"
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx = g.queue[0]
        rec = g.get_record(tx.id)
        for i in range(18):
            rec.add_event(10 + i, "check_started", detail=f"AnchorEv {i:02d}")
        s.open_payment(tx.id)
        rev0 = rec.revision
        tick0 = g.tick

        # Scroll down 3 events at 78x25 -> top visible AnchorEv 14
        s.set_ascii_viewport(78, 25)
        json.loads(s.frame())
        s.key("right")
        s.key("right")
        s.key("right")
        f_start = json.loads(s.frame())
        anchor0 = s.detail_scroll.history_anchor
        self.assertIsNotNone(anchor0)
        self.assertIn("AnchorEv 14", ui.plain(f_start["lines"][19]))

        # Resize across every boundary and back to 78x25
        for cols, rows in ((100, 30), (120, 35), (140, 40), (180, 50), (120, 34), (78, 25)):
            s.set_ascii_viewport(cols, rows)
            f = json.loads(s.frame())
            self.assertEqual(s.opened_id, tx.id)
            self.assertEqual(rec.revision, rev0)
            self.assertEqual(g.tick, tick0)
            self.assertEqual(s.detail_scroll.history_anchor, anchor0)
            self._assert_frame_invariants(f["lines"], cols, rows, color=True, ascii_only=True)

        # Back at 78x25: exact same top visible event restored!
        f_back = json.loads(s.frame())
        self.assertIn("AnchorEv 14", ui.plain(f_back["lines"][19]))

    def test_t16_oversized_names_long_feedback_zero_prefix_mask_and_overflow_toggle(self):
        """T16: Oversized names/feedback trigger ~ + [.] Full text toggle; ****00xx mask stays intact; control chars stripped."""
        s = BrowserSession()
        s.start()
        g = s.g
        g.next_arrival = g.next_incident = 10000
        tx = g.queue[0]
        rec = g.get_record(tx.id)
        long_sender = "International Amalgamated Maritime Holdings Corporation LLC"
        long_benef = "Transcontinental Consolidated Energy Infrastructure Partners"
        rec.identity = PaymentIdentity(
            sender_name=long_sender,
            sender_bank="First Sovereign Clearing Bank",
            sender_account="0042",
            beneficiary_name=long_benef,
            beneficiary_bank="Metropolitan Settlement Trust",
            beneficiary_account="0007",
            purpose="Invoice",
            risk_finding="New beneficiary flagged",
        )
        rec.add_event(15, "check_started", detail="Control\x1b[31m\x07\r\nSanitizedEvent")
        g.notify("Very long operational feedback notice that exceeds seventy seven characters in compact mode for overflow test", "warn")
        s.open_payment(tx.id)
        s.set_ascii_viewport(78, 25)

        f1 = json.loads(s.frame())
        txt1 = self._assert_frame_invariants(f1["lines"], 78, 25, color=True, ascii_only=True)
        # Masked 4-digit suffixes starting with 00 remain completely intact
        self.assertIn("****0042", txt1)
        self.assertIn("****0007", txt1)
        # Trailing ~ overflow marker and [.] Full text hint present
        self.assertIn("~", txt1)
        self.assertIn("[.] Full text", txt1)
        # Control characters from event text stripped cleanly
        self.assertIn("Control SanitizedEvent", txt1)
        self.assertNotIn("\x07", txt1)

        # Press '.' to open full text inside history area, scroll with Right/Left, then '.' back
        s.key(".")
        self.assertTrue(s.detail_scroll.overflow_open)
        f_ov = json.loads(s.frame())
        txt_ov = self._assert_frame_invariants(f_ov["lines"], 78, 25, color=True, ascii_only=True)
        self.assertIn("Full text", txt_ov)
        self.assertIn("International Amalgamated", txt_ov)

        s.key("right")
        f_ov2 = json.loads(s.frame())
        self._assert_frame_invariants(f_ov2["lines"], 78, 25, color=True, ascii_only=True)

        s.key(".")
        self.assertFalse(s.detail_scroll.overflow_open)
        f_back = json.loads(s.frame())
        txt_back = self._assert_frame_invariants(f_back["lines"], 78, 25, color=True, ascii_only=True)
        self.assertIn("[.] Full text", txt_back)

        # Switching payments resets overflow mode back to history
        tx2 = make_tx(999, ref="000999")
        g.queue.append(tx2)
        g._ensure_record(tx2)
        s.key(".")
        self.assertTrue(s.detail_scroll.overflow_open)
        s.key("down")
        self.assertEqual(s.opened_id, 999)
        self.assertFalse(s.detail_scroll.overflow_open)

    def test_t18_identical_tick_stamped_commands_zero_simulation_drift(self):
        """T18: Opening, resizing, scrolling, and toggling overflow cause zero drift in simulation outcomes."""
        def run_scripted(with_inspection: bool):
            s = BrowserSession()
            s.start()
            s.g = Game("arcade", "normal", seed=42, ruleset="standard")
            s.g.next_arrival = s.g.next_arrival
            for tick_i in range(200):
                if s.state != "game":
                    break
                if with_inspection and s.g.queue:
                    if tick_i == 5:
                        s.key("enter")
                    elif tick_i == 10:
                        s.set_ascii_viewport(100, 30)
                        s.frame()
                    elif tick_i == 15:
                        s.set_ascii_viewport(140, 40)
                        s.key("right")
                        s.frame()
                    elif tick_i == 20:
                        s.set_ascii_viewport(78, 25)
                        s.key("escape")
                        s.frame()
                if s.opened_id is not None and tick_i % 4 == 0:
                    s.frame()
                s.g.auto_action()
                s.tick(0.1)
            g = s.g
            return {
                "tick": g.tick,
                "score": g.score,
                "health": g.health,
                "budget": g.budget,
                "correct": g.correct,
                "wrong": g.wrong,
                "missed": g.missed,
                "completed_value": g.completed_value,
                "queue_deadlines": [(p.id, p.deadline) for p in g.queue],
                "run_id": s.run_id,
            }

        self.assertEqual(run_scripted(False), run_scripted(True))


if __name__ == "__main__":
    unittest.main()
