"""Payment Rush 2.1 verification tests: T01-T05, T08, T09, T11."""
import json
import os
import unittest
from unittest.mock import patch

from payment_rush import ui
from payment_rush.__main__ import daily_seed, main
from payment_rush.browser import BrowserSession
from payment_rush.engine import Game, Payment, Route, deadline_metrics, selected_hint
from payment_rush.storage import fresh, validate_profile
from payment_rush.tutorial import TutorialSession


def make_tx(pid, ref="000045", source="API", cents=240000, urgent=False, risk=False, duplicate=False, created=0, deadline=145):
    return Payment(pid, ref, cents, source, urgent, risk, duplicate, created, deadline)


class TerminalLayoutAndWidthTests(unittest.TestCase):
    """T01 & T02: Terminal breakpoints, cell-width safety, Unicode fallback, and resize pause preservation."""

    def test_t01_terminal_dimension_matrix_and_budgets(self):
        g = Game("survival", seed=7)
        g.budget = 9999
        g.upgrade(1)
        g.upgrade(1)
        for _ in range(12):
            g.spawn()
        g.selection = 4

        # Below enhanced minimum: compact layout (78x25, 99x30, 100x29)
        for cols, rows in ((78, 25), (99, 30), (100, 29)):
            enhanced, _ = ui.resolve_layout(cols, rows, "auto", unicode_ok=True)
            self.assertFalse(enhanced, (cols, rows))
            lines = ui.game_screen(g, False, "navy", True, rows=rows, cols=cols, display_mode="auto", unicode_ok=True)
            self.assertLessEqual(len(lines), rows, (cols, rows))
            self.assertLessEqual(max(ui.cell_width(ln) for ln in lines), cols - 1, (cols, rows))
            joined = "\n".join(ui.plain(ln) for ln in lines)
            self.assertIn("Repeat 4 > Risk 3 > Urgent 1 > Else 2", joined)
            for key in ("[1]", "[2]", "[3]", "[4]", "[C]", "[R]", "[F]", "[P]", "[Q]", "[X]"):
                self.assertIn(key, joined)

        # At least 100x30: enhanced layout with 6-cell deadline bars and 30-line budget
        for unicode_ok in (False, True):
            lines_100 = ui.game_screen(g, False, "navy", True, rows=30, cols=100, display_mode="auto", unicode_ok=unicode_ok)
            self.assertEqual(len(lines_100), 30)
            self.assertLessEqual(max(ui.cell_width(ln) for ln in lines_100), 99)
            plain_100 = [ui.plain(ln) for ln in lines_100]
            self.assertEqual(sum("[" in ln and "s" in ln and ("#" in ln or "-" in ln) for ln in plain_100[11:17]), 6)
            if unicode_ok:
                self.assertIn("┌", plain_100[0])
            else:
                self.assertTrue(all(ord(ch) < 128 for ln in plain_100 for ch in ln))

        # At least 120x35: enhanced layout shows up to 10 rows and uses remaining height
        g.notify("Confirmed event 1", "good")
        g.notify("Confirmed event 2", "warn")
        lines_120 = ui.game_screen(g, False, "navy", True, rows=35, cols=120, display_mode="auto", unicode_ok=True)
        self.assertLessEqual(len(lines_120), 35)
        self.assertLessEqual(max(ui.cell_width(ln) for ln in lines_120), 119)
        plain_120 = "\n".join(ui.plain(ln) for ln in lines_120)
        self.assertIn("Showing 1-10 of", plain_120)

        # Classic display mode forces compact ASCII even on 120x35 UTF-8
        enhanced_classic, uni_classic = ui.resolve_layout(120, 35, "classic", unicode_ok=True)
        self.assertEqual((enhanced_classic, uni_classic), (False, False))
        # Forced enhanced falls back safely to ASCII when terminal is non-UTF-8
        enhanced_forced, uni_forced = ui.resolve_layout(100, 30, "enhanced", unicode_ok=False)
        self.assertEqual((enhanced_forced, uni_forced), (True, False))

    def test_t01_resize_shrink_and_restore_preserves_pause_state(self):
        """Shrinking below 78x25 pauses safely and restores previous paused/running state."""
        for initially_paused in (False, True):
            sizes = iter([
                os.terminal_size((100, 30)),  # menu
                os.terminal_size((100, 30)),  # enter game
                os.terminal_size((77, 25)),   # shrink width
                os.terminal_size((78, 24)),   # shrink height
                os.terminal_size((100, 30)),  # restore
                os.terminal_size((100, 30)),  # quit
            ])
            key_seq = iter([
                ["\r"],
                ["p"] if initially_paused else [],
                [],
                [],
                [],
                ["q"],
                ["q"],
            ])
            frames = []
            g = Game("arcade", seed=1)

            class FakeTerminal:
                def __enter__(self): return self
                def __exit__(self, *exc): pass
                def supports_unicode(self): return True
                def size(self): return next(sizes, os.terminal_size((100, 30)))
                def keys(self): return next(key_seq, ["q"])
                def draw(self, lines): frames.append("\n".join(ui.plain(ln) for ln in lines))

            with patch("payment_rush.__main__.Terminal", FakeTerminal), \
                 patch("payment_rush.__main__.load_profile", return_value=fresh()), \
                 patch("payment_rush.__main__.save_profile", return_value=True), \
                 patch("payment_rush.__main__.make_game", return_value=g), \
                 patch("payment_rush.__main__.time.sleep"):
                self.assertEqual(main(["--no-color"]), 0)

            self.assertTrue(any("Resize to 78x25" in f and "77x25" in f for f in frames))
            self.assertTrue(any("Resize to 78x25" in f and "78x24" in f for f in frames))
            restored = [f for f in frames if "INCOMING PAYMENTS" in f][-1]
            if initially_paused:
                self.assertIn("PAUSED", restored)
            else:
                self.assertNotIn("PAUSED - press P", restored)

    def test_t02_no_color_ascii_and_unicode_capability_guards(self):
        self.assertFalse(ui.can_use_unicode("cp437", is_tty=True))
        self.assertFalse(ui.can_use_unicode("ascii", is_tty=True))
        self.assertFalse(ui.can_use_unicode("utf-8", is_tty=False))
        self.assertTrue(ui.can_use_unicode("utf-8", is_tty=True))

        g = Game("arcade", seed=3)
        for cols, rows in ((78, 25), (100, 30)):
            lines = ui.game_screen(g, False, "navy", color=False, rows=rows, cols=cols, display_mode="auto", unicode_ok=False)
            for ln in lines:
                self.assertNotIn("\x1b", ln)
                self.assertTrue(all(ord(c) < 128 for c in ln))

        clipped = ui.clip_ansi("\033[96m0123456789\033[0m", 5)
        self.assertEqual(ui.plain(clipped), "01234")
        self.assertTrue(clipped.endswith(ui.RESET))


class SelectionAndDeadlineContractTests(unittest.TestCase):
    """T03, T04, T05: Duplicate refs, selection race guard, deadline thresholds, breaker hold, states."""

    def test_t03_duplicate_reference_selection_and_race_guard(self):
        s = BrowserSession()
        s.key("enter")
        g = s.g
        tx1 = make_tx(101, ref="000045", source="API", urgent=False, deadline=200)
        tx2 = make_tx(102, ref="000045", source="WEB", duplicate=True, deadline=200)
        tx3 = make_tx(103, ref="000046", source="MOB", urgent=True, deadline=200)
        g.queue = [tx1, tx2, tx3]
        g.selection = 0

        # Select second request sharing reference 000045
        self.assertTrue(s.select_payment(102))
        self.assertEqual(g.selected.id, 102)

        # Put first request into flight without disturbing second selection
        g.queue.remove(tx1)
        g.send(tx1, Route.STANDARD)
        g.selection = g.queue.index(tx2)
        frame = json.loads(s.frame())
        self.assertEqual(frame["view"]["selected_id"], 102)
        self.assertEqual(frame["view"]["flights"][0]["payment_id"], 101)

        # Expire selected ID 102 between press and release -> successor 103 becomes selected
        g.queue.remove(tx2)
        g.clamp()
        self.assertEqual(g.selected.id, 103)

        # Act with stale expected_id=102 must cancel and NOT act on 103
        self.assertFalse(s.act_on_payment("4", expected_id=102))
        self.assertEqual(g.selected.id, 103)
        self.assertEqual(g.wrong, 0)
        after = json.loads(s.frame())
        self.assertTrue(any(
            ev["kind"] == "selection_changed" and ev["message"] == "Selection changed. Choose a payment."
            for ev in after["events"]
        ))

    def test_t04_deadline_boundaries_and_breaker_hold_freeze(self):
        # Exact boundary checks: 61, 60, 31, 30, 1, 0 ticks
        expected = [
            (61, 7, "normal"),
            (60, 6, "warn"),
            (31, 4, "warn"),
            (30, 3, "bad"),
            (1, 1, "bad"),
            (0, 0, "bad"),
        ]
        for ticks, sec, urgency in expected:
            m = deadline_metrics(ticks, 145, held=False, cells=6)
            self.assertEqual(m["remaining_seconds"], sec, ticks)
            self.assertEqual(m["urgency"], urgency, ticks)
            if ticks == 0:
                self.assertEqual(m["filled_cells"], 0)
            else:
                self.assertGreaterEqual(m["filled_cells"], 1)

        # Breaker hold freezes displayed fill and seconds with zero drift
        s = BrowserSession()
        s.key("enter")
        g = s.g
        g.next_arrival = 10000
        g.start_event("gateway")
        lane = g.down_lane
        tx = make_tx(201, ref="000045", urgent=(lane == Route.INSTANT), created=0, deadline=100)
        g.queue = [tx]
        g.selection = 0
        g.advance(4.0)  # tick=40, remaining=60, total=100, fraction=0.60
        before_hold = g.payment_deadline(tx, cells=6)
        self.assertEqual(before_hold["remaining_ticks"], 60)
        self.assertAlmostEqual(before_hold["fraction"], 0.6)

        self.assertTrue(g.trip_breaker())
        self.assertTrue(g.is_deadline_held(tx))
        for _ in range(15):
            g.advance(0.1)
            snap = g.payment_deadline(tx, cells=6)
            self.assertTrue(snap["held"])
            self.assertEqual(snap["remaining_ticks"], 60)
            self.assertEqual(snap["total_sla_ticks"], 100)
            self.assertAlmostEqual(snap["fraction"], 0.6)
            self.assertEqual(snap["remaining_seconds"], 6)

        # After 29 held ticks (tick 69), still held at 60/100; on tick 70 breaker closes and resumes at 59/100 without a jump
        g.advance(1.4)
        self.assertTrue(g.is_deadline_held(tx))
        end_hold = g.payment_deadline(tx, cells=6)
        self.assertEqual(end_hold["remaining_ticks"], 60)
        self.assertAlmostEqual(end_hold["fraction"], 0.6)
        g.advance(0.1)
        self.assertFalse(g.is_deadline_held(tx))
        resumed = g.payment_deadline(tx, cells=6)
        self.assertEqual(resumed["remaining_ticks"], 59)
        self.assertAlmostEqual(resumed["fraction"], 0.59)

        # Selected marker remains visible in critical state (amber state + red deadline)
        tx.state = "UNKNOWN"
        tx.deadline = g.tick + 25  # 3s critical
        lines = ui.game_screen(g, False, "navy", True, rows=30, cols=100, display_mode="auto", unicode_ok=False)
        sel_lines = [ln for ln in lines if "000045" in ui.plain(ln) and "UNKNOWN" in ui.plain(ln)]
        self.assertTrue(sel_lines)
        self.assertIn(">", ui.plain(sel_lines[0]))
        self.assertIn("!  3s", ui.plain(sel_lines[0]))
        self.assertIn("\033[96;7m", sel_lines[0])

    def test_t05_all_payment_states_hints_and_no_outcome_leak(self):
        s = BrowserSession()
        s.key("enter")
        g = s.g
        g.next_arrival = 10000

        cases = [
            ("NEW", "Choose a route", "1-4", (True, False, False)),
            ("UNKNOWN", "Settlement unconfirmed", "C Check status", (False, True, False)),
            ("MISMATCH", "Ledger mismatch", "C Reconcile", (False, True, False)),
            ("CHECK", "Checking...", "Wait or select another", (False, False, False)),
            ("RECONCILE", "Reconciling...", "Wait or select another", (False, False, False)),
            ("RETRY", "Confirmed unsettled", "R Retry", (False, False, True)),
        ]
        for st, exp_hint, exp_act, (can_r, can_c, can_rt) in cases:
            tx = make_tx(300, state_val := st)
            tx.state = state_val
            tx.outcome_settled = True
            g.queue = [tx]
            g.selection = 0
            frame = json.loads(s.frame())
            v = frame["view"]
            self.assertEqual((v["selected_hint"], v["selected_action"]), (exp_hint, exp_act))
            self.assertEqual(
                (v["controls"]["can_route"], v["controls"]["can_check"], v["controls"]["can_retry"]),
                (can_r, can_c, can_rt),
            )
            self.assertNotIn("outcome_settled", v["queue"][0])

        # Empty queue
        g.queue = []
        frame = json.loads(s.frame())
        self.assertEqual(frame["view"]["selected_hint"], "Queue clear. Waiting for payments.")
        self.assertEqual(frame["view"]["selected_action"], "None")
        self.assertEqual(selected_hint(None), ("Queue clear. Waiting for payments.", "None"))


class GuidedTutorialTests(unittest.TestCase):
    """T08: 5-step guided practice progression, error handling, skip, persistence, and isolation."""

    def test_t08_tutorial_all_five_steps_errors_and_isolation(self):
        tut = TutorialSession()
        # Step 1: #0101 regular -> wrong key keeps example intact, 2 succeeds
        snap = tut.snapshot()
        self.assertEqual(snap["header"], "Practice · step 1/5")
        self.assertEqual(snap["payment"]["reference"], "0101")
        self.assertEqual(tut.handle_key("1"), "stay")
        self.assertFalse(tut.step_complete)
        self.assertIn("First matching rule", tut.feedback)
        self.assertEqual(tut.handle_key("2"), "stay")
        self.assertTrue(tut.step_complete)
        self.assertEqual(tut.feedback, "Standard handles ordinary payments.")
        tut.handle_key("enter")

        # Step 2: #0102 urgent -> wrong key keeps intact, 1 succeeds
        self.assertEqual(tut.step.step_number, 2)
        self.assertEqual(tut.step.reference, "0102")
        tut.handle_key("2")
        self.assertFalse(tut.step_complete)
        tut.handle_key("1")
        self.assertEqual(tut.feedback, "Urgent payments take the fast lane.")
        tut.handle_key("enter")

        # Step 3: #0103 risk + urgent -> 1 wrong, 3 succeeds
        self.assertEqual(tut.step.step_number, 3)
        self.assertEqual(tut.step.reference, "0103")
        tut.handle_key("1")
        self.assertFalse(tut.step_complete)
        tut.handle_key("3")
        self.assertEqual(tut.feedback, "Review takes priority over Instant.")
        tut.handle_key("enter")

        # Step 4: new ID=4 with #0101 repeat + risk -> 3 wrong, 4 succeeds
        self.assertEqual(tut.step.step_number, 4)
        self.assertEqual(tut.step.payment_id, 4)
        self.assertEqual(tut.step.reference, "0101")
        tut.handle_key("3")
        self.assertFalse(tut.step_complete)
        tut.handle_key("4")
        self.assertEqual(tut.feedback, "Repeat overrides every other flag.")
        tut.handle_key("enter")

        # Step 5: #0105 ATM 65.00 Standard down, 100 CR -> B explains alternate, 2 blocked, F -> 65 CR, 2 succeeds
        self.assertEqual(tut.step.step_number, 5)
        self.assertEqual(tut.step.reference, "0105")
        self.assertEqual(tut.budget, 100)
        tut.handle_key("b")
        self.assertIn("circuit breaker", tut.feedback.lower())
        self.assertFalse(tut.backup_active)
        tut.handle_key("2")
        self.assertFalse(tut.step_complete)
        tut.handle_key("f")
        self.assertTrue(tut.backup_active)
        self.assertEqual(tut.budget, 65)
        # Pressing F twice does not double-charge
        tut.handle_key("f")
        self.assertEqual(tut.budget, 65)
        tut.handle_key("2")
        self.assertTrue(tut.step_complete)
        self.assertEqual(tut.feedback, "Backup restored service. Payment routed.")
        tut.handle_key("enter")
        self.assertTrue(tut.finished)
        self.assertEqual(tut.handle_key("enter"), "start_arcade")

    def test_t08_browser_tutorial_persistence_skip_replay_and_seeded_determinism(self):
        # Baseline seeded run before tutorial
        before_game = Game("arcade", "normal", seed=42)
        for _ in range(100):
            before_game.auto_action()
            before_game.advance(0.1)
        day_before = daily_seed("2026-12-23")

        s = BrowserSession()
        # Disabled saving: tutorial completion does NOT set tutorial_v1_seen
        s.set_persistence(False)
        self.assertNotIn("tutorial_v1_seen", s.profile)
        s.key("g")
        self.assertEqual(s.state, "tutorial")
        s.key("escape")
        self.assertEqual(s.state, "menu")
        self.assertNotIn("tutorial_v1_seen", s.profile)

        # Enabled saving: explicit skip sets tutorial_v1_seen only (no runs/best/career changes)
        s.set_persistence(True)
        s.key("g")
        s.key("escape")
        self.assertIs(s.profile.get("tutorial_v1_seen"), True)
        self.assertEqual(s.profile["stats"]["runs"], 0)
        self.assertEqual(s.profile["best"], {})
        self.assertEqual(s.profile["career_unlocked"], 1)

        # Profile migration & clear reset tutorial_v1_seen
        migrated = validate_profile(json.loads(s.export_profile()))
        self.assertIs(migrated.get("tutorial_v1_seen"), True)
        s.clear_profile()
        self.assertNotIn("tutorial_v1_seen", s.profile)

        # Replay from menu -> finish -> Start Arcade starts clean shift
        s.key("g")
        for key in ("2", "enter", "1", "enter", "3", "enter", "4", "enter", "f", "2", "enter", "enter"):
            s.key(key)
        self.assertEqual(s.state, "game")
        self.assertEqual(s.g.mode, "arcade")
        self.assertEqual(s.g.score, 0)
        self.assertEqual(s.g.tick, 0)

        # Mid-shift help must NOT start tutorial
        s.key("?")
        self.assertEqual(s.state, "gamehelp")
        s.key("g")
        self.assertEqual(s.state, "gamehelp")

        # Seeded run and daily seed completely unaffected
        after_game = Game("arcade", "normal", seed=42)
        for _ in range(100):
            after_game.auto_action()
            after_game.advance(0.1)
        self.assertEqual(before_game.score, after_game.score)
        self.assertEqual(before_game.queue, after_game.queue)
        self.assertEqual(daily_seed("2026-12-23"), day_before)


class BossWaveAndFinishTests(unittest.TestCase):
    """T09 & T11: CTO boss wave costs/events, actionable tips, verified best, navy palette."""

    def test_t09_cto_boss_wave_backup_costs_and_dispatch_event(self):
        s = BrowserSession()
        s.mode, s.stage = "career", 8
        s.start()
        g = s.g
        g.start_boss_wave()

        # Insufficient credits -> can_failover False with clear reason
        g.budget = 20
        f1 = json.loads(s.frame())
        self.assertGreaterEqual(len(f1["view"]["incidents"]), 4)
        self.assertFalse(f1["view"]["controls"]["can_failover"])
        self.assertIn("15 more", f1["view"]["control_reasons"]["failover"])

        # Paid backup (35 CR)
        g.budget = 50
        f2 = json.loads(s.frame())
        self.assertTrue(f2["view"]["controls"]["can_failover"])
        self.assertEqual(f2["view"]["metrics"]["failover_cost"], 35)

        # Free backup with Backup upgrade
        g.upgrades[2] = 1
        f3 = json.loads(s.frame())
        self.assertEqual(f3["view"]["metrics"]["failover_cost"], 0)
        self.assertIn("free", f3["view"]["control_reasons"]["failover"].lower())

        # Dispatch event never claims settled before confirmation
        s.key("f")
        g.queue = [make_tx(401, ref="000401", urgent=False, deadline=300)]
        g.selection = 0
        s.key("2")
        f4 = json.loads(s.frame())
        kinds = [e["kind"] for e in f4["events"]]
        self.assertIn("dispatched", kinds)
        self.assertNotIn("settled", kinds)

    def test_t11_actionable_tip_navy_theme_and_profile_migration(self):
        g_clean = Game("arcade", seed=1)
        self.assertIsNone(g_clean.actionable_tip())

        g_err = Game("arcade", seed=1)
        g_err.queue = [make_tx(1, ref="000001", duplicate=True)]
        g_err.route(Route.STANDARD)
        self.assertIn("REPEAT", g_err.actionable_tip())

        # Navy palette renders cleanly within 78x25 and persists via validate_profile
        p = validate_profile({"theme": "navy", "display_mode": "enhanced"})
        self.assertEqual(p["theme"], "navy")
        self.assertEqual(p["display_mode"], "enhanced")
        self.assertNotIn("tutorial_v1_seen", p)
        lines = ui.menu("arcade", "normal", 1, p, "2026-12-23", "navy", True, "enhanced")
        self.assertLessEqual(len(lines), ui.MIN_ROWS)
        self.assertLess(max(ui.cell_width(ln) for ln in lines), ui.MIN_COLS)


if __name__ == "__main__":
    unittest.main()
