"""Payment Rush 2.4 acceptance tests: Game modes, Career, Legacy migration, Achievements, and Watch Demo (M01-B01)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from payment_rush import ui
from payment_rush.__main__ import main
from payment_rush.browser import BrowserSession
from payment_rush.demo import DEMO_DURATION_TICKS, DEMO_ERROR_MESSAGE, DemoSession
from payment_rush.engine import Game, MENU_ENTRIES, MISSIONS, PLAYABLE_MODES, Route
from payment_rush.storage import (
    ACHIEVEMENTS,
    LEGACY_ACHIEVEMENTS,
    achievement_progress,
    fresh,
    load_profile,
    record_run,
    save_profile,
    validate_profile,
)

ROOT = Path(__file__).resolve().parents[1]


class MenuAndNavigationTests(unittest.TestCase):
    """M01, M02, C01: Menu order, selection, Demo settings isolation, CLI rejection, and Career bounds."""

    def test_m01_menu_order_default_selection_and_demo_settings_isolation(self):
        s = BrowserSession()
        f0 = json.loads(s.frame())
        self.assertEqual(f0["state"], "menu")
        self.assertIsNone(f0["demo"])
        modes = f0["view"]["modes"]
        self.assertEqual([m["id"] for m in modes], ["arcade", "career", "sandbox", "demo"])
        self.assertEqual([m["label"] for m in modes], ["Arcade", "Career", "Sandbox", "Watch Demo"])
        self.assertEqual([m["key"] for m in modes], ["1", "2", "3", "4"])
        self.assertEqual([m["kind"] for m in modes], ["play", "play", "play", "watch"])
        self.assertEqual(f0["view"]["selected_entry"], "arcade")
        self.assertTrue(modes[0]["selected"])

        # Configure Arcade Operations + Hard difficulty + Career stage 1 before selecting Demo
        s.key("d")  # hard
        s.key("o")  # operations
        self.assertEqual((s.mode, s.diff, s.ruleset), ("arcade", "hard", "operations"))

        # 3 selects Sandbox (select only, does not start)
        s.key("3")
        f3 = json.loads(s.frame())
        self.assertEqual(f3["state"], "menu")
        self.assertEqual(f3["view"]["selected_entry"], "sandbox")
        self.assertEqual(f3["view"]["mode"], "sandbox")
        self.assertEqual(f3["view"]["arcade_ruleset"], "operations")

        # 4 selects Watch Demo only; D and O are ignored during Demo selection and do not reset config
        s.key("4")
        f4 = json.loads(s.frame())
        self.assertEqual(f4["state"], "menu")
        self.assertEqual(f4["view"]["selected_entry"], "demo")
        self.assertTrue(f4["view"]["is_demo_selected"])
        s.key("d")
        s.key("o")
        self.assertEqual((s.diff, s.ruleset, s.mode), ("hard", "operations", "sandbox"))

        # Enter starts Watch Demo once
        s.key("enter")
        fd = json.loads(s.frame())
        self.assertEqual(fd["state"], "demo")
        self.assertIsNotNone(fd["demo"])
        self.assertEqual(fd["demo"]["state"], "playing")
        self.assertEqual(fd["demo"]["elapsed_ticks"], 0)

        # Esc returns to menu, focuses Watch Demo, and restores pre-demo config
        s.key("escape")
        f_back = json.loads(s.frame())
        self.assertEqual(f_back["state"], "menu")
        self.assertEqual(f_back["view"]["selected_entry"], "demo")
        self.assertTrue(f_back["view"]["demo_return_focus"])
        self.assertEqual((s.diff, s.ruleset, s.mode), ("hard", "operations", "sandbox"))

    def test_m02_ignore_5_6_and_reject_retired_cli_and_showcase_conflicts(self):
        s = BrowserSession()
        s.key("5")
        s.key("6")
        self.assertEqual(s.state, "menu")
        self.assertEqual(s.menu_entry, "arcade")
        menu_txt = "\n".join(ui.plain(ln) for ln in json.loads(s.frame())["lines"])
        self.assertNotIn("Best today", menu_txt)
        self.assertNotIn("Survival", menu_txt)
        self.assertNotIn("Daily Challenge", menu_txt)

        # Retired CLI modes fail with argparse exit 2 and list supported modes
        for retired in ("survival", "incident", "daily"):
            buf = io.StringIO()
            with redirect_stderr(buf), self.assertRaises(SystemExit) as cm:
                main(["--mode", retired])
            self.assertEqual(cm.exception.code, 2)
            err = buf.getvalue()
            for supported in PLAYABLE_MODES:
                self.assertIn(supported, err)

        # --showcase cannot combine with explicit game setup, --demo, or --headless-demo (exit 2)
        conflict_cases = [
            ["--showcase", "--mode", "arcade"],
            ["--showcase", "--ruleset", "operations"],
            ["--showcase", "--difficulty", "hard"],
            ["--showcase", "--stage", "3"],
            ["--showcase", "--seed", "42"],
            ["--showcase", "--scenario", "scenarios/incident-drill.json"],
            ["--showcase", "--demo"],
            ["--showcase", "--headless-demo"],
        ]
        for argv in conflict_cases:
            buf = io.StringIO()
            with redirect_stderr(buf), self.assertRaises(SystemExit) as cm:
                main(argv)
            self.assertEqual(cm.exception.code, 2, argv)

        # --showcase allows display/accessibility flags (--theme, --display, --no-color)
        key_batches = iter([["q"]])
        class FakeTerm:
            def __enter__(self): return self
            def __exit__(self, *exc): pass
            def supports_unicode(self): return False
            def size(self): return os.terminal_size((80, 25))
            def keys(self): return next(key_batches, ["q"])
            def draw(self, lines): pass

        with patch("payment_rush.__main__.Terminal", FakeTerm), \
             patch("payment_rush.__main__.load_profile", return_value=fresh()), \
             patch("payment_rush.__main__.save_profile", return_value=True) as save_mock, \
             patch("payment_rush.__main__.time.sleep"):
            # First 'q' exits Demo to menu, second 'q' quits menu
            key_batches = iter([["q"], ["q"]])
            self.assertEqual(main(["--showcase", "--theme", "navy", "--display", "classic", "--no-color"]), 0)
            self.assertEqual(save_mock.call_count, 0)

    def test_c01_career_bounds_arrows_clamping_mission6_and_cto(self):
        # Fresh profile: 1/8 Junior Operator, clamped at 1
        s = BrowserSession()
        f0 = json.loads(s.frame())
        self.assertEqual(f0["view"]["stage"], 1)
        self.assertEqual(f0["view"]["career_unlocked"], 1)
        self.assertEqual(f0["view"]["missions"][0]["name"], MISSIONS[0][0])
        s.key("j")
        self.assertEqual(s.stage, 1)
        s.key("k")
        self.assertEqual(s.stage, 1)

        # Partial profile (unlocked through 6): arrows select Career, respect bounds, never start
        partial = validate_profile({"career_completed": [1, 2, 3, 4, 5], "career_unlocked": 6})
        s.import_profile(json.dumps(partial))
        s.stage = 99  # stale out-of-range selection must clamp
        f_clamped = json.loads(s.frame())
        self.assertEqual(f_clamped["view"]["stage"], 6)
        self.assertEqual(f_clamped["view"]["missions"][5]["name"], "Incident Commander")

        # Arrow navigation selects Career without starting a mission
        s.key("1")
        self.assertEqual(s.menu_entry, "arcade")
        self.assertTrue(s.select_career_mission(-1))
        self.assertEqual(s.state, "menu")
        self.assertEqual(s.menu_entry, "career")
        self.assertEqual(s.stage, 5)
        self.assertTrue(s.select_career_mission(1))
        self.assertEqual(s.stage, 6)
        self.assertTrue(s.select_career_mission(1))
        self.assertEqual(s.stage, 6)  # stopped at unlocked bound

        # Mission 6 is playable (60 seconds) and winning unlocks 7 once
        s.key("enter")
        self.assertEqual(s.g.mode, "career")
        self.assertEqual(s.g.stage, 6)
        self.assertEqual(s.g.duration, 600)
        while s.state == "game":
            s.g.auto_action()
            s.tick(0.1)
        self.assertTrue(s.g.won)
        self.assertEqual(s.profile["career_unlocked"], 7)

        # Replay/failure of earlier mission never lowers progress
        s.key("enter")  # back to menu
        s.stage = 1
        s.key("enter")
        s.g.health = 0
        s.tick(0.1)
        self.assertEqual(s.profile["career_unlocked"], 7)

        # Complete missions 7 and 8 -> awards CTO once
        for st in (7, 8):
            g_m = Game("career", "normal", seed=45, stage=st)
            g_m.tick = g_m.duration
            unlocked = record_run(s.profile, g_m)
            if st == 8:
                self.assertIn("cto", unlocked)
                self.assertEqual(s.profile["career_unlocked"], 8)
                self.assertEqual(MISSIONS[7][0], "CTO")


class RetainedGameplayTests(unittest.TestCase):
    """G01 & G02: Retained modes match pre-change baselines and preserve Operations/tutorial/scenarios."""

    def test_g01_retained_baselines_and_durations(self):
        baselines = {
            ("arcade", "normal", 42, 1, "standard"): (900, 10717, 61, 41, 6, 14),
            ("career", "normal", 99, 8, "standard"): (600, 10448, 61, 40, 11, 10),
            ("sandbox", "normal", 42, 1, "standard"): (950, 11620, 66, 38, 12, 16),
            ("arcade", "normal", 42, 1, "operations"): (900, 5289, 28, 18, 6, 4),
        }
        for (mode, diff, seed, stage, ruleset), exp in baselines.items():
            g = Game(mode, diff, seed=seed, stage=stage, ruleset=ruleset)
            for _ in range(950):
                if g.over:
                    break
                g.auto_action()
                g.advance(0.1)
            self.assertEqual((g.tick, g.score, g.correct, g.approved, g.reviewed, g.rejected), exp)
            if mode == "sandbox":
                self.assertGreater(g.tick, 900)
                p = fresh()
                self.assertEqual(record_run(p, g), [])
                self.assertEqual(p["best"], {})

    def test_g02_custom_sandbox_scenario_runs_cleanly(self):
        res = subprocess.run(
            [sys.executable, "-m", "payment_rush", "--headless-demo", "--mode", "sandbox", "--scenario", "scenarios/incident-drill.json", "--seed", "42"],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        data = json.loads(res.stdout)
        self.assertEqual(data["mode"], "sandbox")
        self.assertGreater(data["correct"], 0)


class WatchDemoShowcaseTests(unittest.TestCase):
    """D01-D06: Deterministic 90s showcase, trace, pause/resize/restart, fault/stall, zero persistence, clean handoff."""

    def _run_to_end(self, demo: DemoSession):
        for _ in range(DEMO_DURATION_TICKS + 5):
            if demo.state != "playing":
                break
            demo.advance(0.1)

    def test_d01_d02_deterministic_900_tick_showcase_and_complete_trace(self):
        # Two different profiles launching Watch Demo produce identical ordered actions & reports
        s1 = BrowserSession()
        s2 = BrowserSession()
        s2.profile["career_unlocked"] = 8
        s2.profile["best"]["arcade:hard"] = 99999

        s1.start_demo()
        s2.start_demo()
        chapters_seen = []
        for _ in range(DEMO_DURATION_TICKS):
            ch = s1.demo_session.chapter
            if not chapters_seen or chapters_seen[-1] != ch:
                chapters_seen.append(ch)
            s1.tick(0.1)
            s2.tick(0.1)

        self.assertEqual(s1.demo_session.state, "complete")
        self.assertEqual(s2.demo_session.state, "complete")
        self.assertEqual(s1.demo_session.elapsed_ticks, 900)
        self.assertEqual(s1.demo_session.trace, s2.demo_session.trace)
        self.assertEqual(s1.demo_session.report, s2.demo_session.report)

        # All 10 chapters visited in exact order
        self.assertEqual(
            chapters_seen,
            ["arrivals", "routing", "precedence", "investigation", "timeout", "outage", "capacity", "liquidity", "dlq", "report"],
        )

        # D02: Verify every required real engine behavior in trace & main_game (no skipped/failed steps)
        steps = {entry["step"]: entry for entry in s1.demo_session.trace}
        self.assertTrue(all(entry["ok"] for entry in s1.demo_session.trace))
        for required_step in (
            "arrivals_init", "arrivals_web",
            "routing_send_instant", "routing_send_standard",
            "precedence_route_review", "precedence_route_reject",
            "investigation_open_details", "investigation_route_review", "investigation_confirmed", "investigation_restore",
            "timeout_select_unknown", "timeout_check_status", "timeout_select_retry", "timeout_retry_once", "timeout_settled",
            "outage_trip_breaker", "outage_activate_backup", "outage_route_via_backup",
            "capacity_open_shop", "capacity_buy_upgrade", "capacity_close_shop",
            "liquidity_rebalance", "liquidity_check_mismatch", "liquidity_open_audit", "liquidity_close_audit",
            "dlq_highlight_recover", "dlq_recover", "dlq_route_recovered",
            "report_show",
        ):
            self.assertIn(required_step, steps, f"Missing scripted step {required_step}")

        g = s1.demo_session.main_game
        self.assertGreaterEqual(g.approved, 8)
        self.assertEqual(g.reviewed, 1)  # Separate Operations example review MUST be excluded!
        self.assertEqual(g.rejected, 1)
        self.assertEqual(g.checked, 2)   # 1 timeout UNKNOWN + 1 reconciliation MISMATCH
        self.assertEqual(g.retries, 1)   # Exactly one safe retry
        self.assertEqual(g.breakers_tripped, 1)
        self.assertEqual(g.failovers, 1)
        self.assertEqual(g.upgrades[1], 1)
        self.assertEqual(g.queue_limit, 12)
        self.assertEqual(g.liquidity_rebalances, 1)
        self.assertEqual(g.reconciled, 1)
        self.assertEqual(g.dlq_recovered, 1)
        self.assertEqual(len(g.settled_refs), g.approved)
        self.assertEqual(s1.demo_session.report["label"], "Demo results • Not saved")

    def test_d03_pause_in_shop_hidden_tab_shrink_terminal_restart_and_exit_during_investigation(self):
        s = BrowserSession()
        s.key("d")  # hard
        s.key("o")  # operations
        s.start_demo()

        # Advance into Operations investigation (tick 330), then exit with Esc -> restores settings & no stale panel
        for _ in range(330):
            s.tick(0.1)
        self.assertEqual(s.demo_session.panel, "details")
        self.assertIsNotNone(s.demo_session.example_label)
        s.key("escape")
        self.assertEqual(s.state, "menu")
        self.assertIsNone(s.demo_session)
        self.assertEqual((s.diff, s.ruleset, s.menu_entry), ("hard", "operations", "demo"))

        # Start again, advance into Shop (tick 628), pause via Space, verify clock & game frozen
        s.start_demo()
        for _ in range(628):
            s.tick(0.1)
        self.assertEqual(s.demo_session.panel, "shop")
        s.key(" ")
        self.assertEqual(s.demo_session.state, "paused")
        t_paused = s.demo_session.elapsed_ticks
        # Disabled actions during Demo must have zero effect (shop keys, routes, etc.)
        for ignored in ("1", "2", "3", "4", "c", "f", "b", "e", "v", "u", "a"):
            s.key(ignored)
        s.tick(0.25)
        self.assertEqual(s.demo_session.elapsed_ticks, t_paused)
        self.assertEqual(s.demo_session.main_game.upgrades, [0, 0, 0, 0])

        # Resume via P continues from exact same frame
        s.key("p")
        self.assertEqual(s.demo_session.state, "playing")
        s.tick(0.1)
        self.assertEqual(s.demo_session.elapsed_ticks, t_paused + 1)

        # Hidden tab pauses Demo and stays paused until explicit resume
        s.pause_demo("hidden")
        self.assertEqual(s.demo_session.state, "paused")
        t_hidden = s.demo_session.elapsed_ticks
        s.tick(0.25)
        self.assertEqual(s.demo_session.elapsed_ticks, t_hidden)

        # Restart (R) disposes session and starts cleanly at 00:00 unpaused
        s.key("r")
        self.assertEqual(s.demo_session.state, "playing")
        self.assertEqual(s.demo_session.elapsed_ticks, 0)
        self.assertEqual(s.demo_session.panel, "queue")

        # Terminal shrink < 78x25 pauses Demo and requires explicit resume once restored
        sizes = iter([
            os.terminal_size((100, 30)),
            os.terminal_size((70, 20)),
            os.terminal_size((100, 30)),
            os.terminal_size((100, 30)),
            os.terminal_size((100, 30)),
        ])
        key_batches = iter([[], [], [], ["q"], ["q"]])
        frames = []

        class ShrinkTerm:
            def __enter__(self): return self
            def __exit__(self, *exc): pass
            def supports_unicode(self): return False
            def size(self): return next(sizes, os.terminal_size((100, 30)))
            def keys(self): return next(key_batches, ["q"])
            def draw(self, lines): frames.append("\n".join(ui.plain(ln) for ln in lines))

        with patch("payment_rush.__main__.Terminal", ShrinkTerm), \
             patch("payment_rush.__main__.load_profile", return_value=fresh()), \
             patch("payment_rush.__main__.save_profile", return_value=True), \
             patch("payment_rush.__main__.time.sleep"):
            self.assertEqual(main(["--showcase", "--no-color"]), 0)
        demo_after_resize = [f for f in frames if "DEMO 00:" in f][-1]
        self.assertIn("PAUSED", demo_after_resize)

    def test_d04_fault_injection_and_slow_rendering_stalls(self):
        # Fault injection enters safe error state with restart and menu exit (no fabricated success)
        s = BrowserSession()
        s.start_demo(fault_step="outage_activate_backup")
        for _ in range(900):
            s.tick(0.1)
            if s.demo_session.state == "error":
                break
        f_err = json.loads(s.frame())
        self.assertEqual(f_err["demo"]["state"], "error")
        self.assertEqual(f_err["demo"]["error_message"], DEMO_ERROR_MESSAGE)
        self.assertIsNone(f_err["demo"]["report"])
        # Restart recovers cleanly to 00:00 playing
        s.key("r")
        self.assertEqual(s.demo_session.state, "playing")
        self.assertEqual(s.demo_session.elapsed_ticks, 0)

        # Slow/irregular rendering frames do not skip scripted actions
        d_normal = DemoSession()
        d_slow = DemoSession()
        self._run_to_end(d_normal)
        stalls = [0.25, 0.23, 0.17, 0.25, 0.05, 0.25]
        idx = 0
        while d_slow.state == "playing":
            d_slow.advance(stalls[idx % len(stalls)])
            idx += 1
        self.assertEqual(d_slow.state, "complete")
        self.assertEqual(d_slow.trace, d_normal.trace)
        self.assertEqual(d_slow.report, d_normal.report)

    def test_d05_zero_persistence_across_every_demo_exit_path(self):
        with tempfile.TemporaryDirectory() as td:
            prof = fresh()
            prof["best"]["arcade:normal"] = 2500
            save_profile(prof, td)
            file_path = Path(td) / "profile.json"
            bytes_before = file_path.read_bytes()

            for save_enabled in (True, False):
                s = BrowserSession()
                s.set_persistence(save_enabled)
                s.import_profile(file_path.read_text(encoding="utf-8"))
                rev0 = s.profile_revision
                export0 = s.export_profile()

                # Path 1: playing -> Esc
                s.start_demo()
                s.tick(0.25)
                s.key("escape")
                # Path 2: paused -> Q
                s.start_demo()
                s.key("p")
                s.key("q")
                # Path 3: error -> Esc
                s.start_demo(fault_step="arrivals_trace_hub")
                for _ in range(50):
                    s.tick(0.1)
                self.assertEqual(s.demo_session.state, "error")
                s.key("escape")
                # Path 4: restart -> complete -> Esc
                s.start_demo()
                s.key("r")
                for _ in range(905):
                    s.tick(0.1)
                self.assertEqual(s.demo_session.state, "complete")
                s.key("escape")

                self.assertEqual(s.profile_revision, rev0)
                self.assertEqual(s.export_profile(), export0)
                self.assertEqual(file_path.read_bytes(), bytes_before)

            # Subsequent real Arcade run records exactly once
            s_real = BrowserSession()
            s_real.set_persistence(True)
            s_real.start_demo()
            s_real.tick(0.25)
            s_real.key("enter")  # Play Arcade
            self.assertEqual(s_real.state, "game")
            self.assertEqual(s_real.profile_revision, 0)
            s_real.g.tick = s_real.g.duration - 1
            s_real.tick(0.1)
            self.assertEqual(s_real.state, "results")
            self.assertEqual(s_real.profile["stats"]["runs"], 1)
            self.assertEqual(s_real.profile_revision, 1)

    def test_d06_handoff_to_arcade_and_career_and_ten_repeats(self):
        s = BrowserSession()
        s.profile["career_unlocked"] = 4
        s.stage = 3
        s.diff = "hard"
        s.ruleset = "operations"

        # Start Arcade while playing Demo -> fresh Arcade with pre-demo Arcade settings (Hard + Operations)
        s.start_demo()
        for _ in range(150):
            s.tick(0.1)
        s.key("enter")
        self.assertEqual(s.state, "game")
        self.assertIsNone(s.demo_session)
        self.assertEqual((s.g.mode, s.g.difficulty, s.g.ruleset), ("arcade", "hard", "operations"))
        self.assertEqual((s.g.score, s.g.tick, s.g.budget), (0, 0, 300))

        # Return to menu, complete Demo, press 2 -> Start Career with selected stage 3 and Standard ruleset
        s.key("q")
        s.key("enter")
        s.start_demo()
        for _ in range(905):
            s.tick(0.1)
        self.assertEqual(s.demo_session.state, "complete")
        s.key("2")
        self.assertEqual(s.state, "game")
        self.assertEqual((s.g.mode, s.g.stage, s.g.ruleset), ("career", 3, "standard"))
        self.assertEqual((s.g.score, s.g.tick, s.g.budget), (0, 0, 300))

        # Repeat Demo playback 10 times cleanly with zero leaked state
        for _ in range(10):
            s.start_demo()
            self.assertEqual(s.demo_session.elapsed_ticks, 0)
            self.assertEqual(s.demo_session.main_game.score, 0)
            s.tick(0.2)
            s.key("escape")
            self.assertIsNone(s.demo_session)


class LegacyMigrationAndAchievementTests(unittest.TestCase):
    """A01 & A02: Legacy profile migration idempotency, new achievements, and progress caps."""

    def test_a01_migration_old_10_of_10_partial_duplicates_malformed_and_idempotent(self):
        old_full = {
            "best": {"arcade:normal": 8500, "survival:hard": 6100, "incident:normal": 4200, "daily:normal": 7300, "bogus:normal": 999},
            "career_unlocked": 8,
            "career_completed": [1, 2, 3, 4, 5, 6, 7, 8],
            "daily": {"2026-12-20": 7300},
            "achievements": [
                "first_shift", "perfect", "combo", "fraud", "firefighter",
                "safe_retry", "architect", "cto", "survivor", "daily",
                "survivor", "unknown_badge", 123,
            ],
            "stats": {"runs": 25, "correct": 500, "risk": 40, "failovers": 9, "retries": 7, "incidents": 30},
            "theme": "navy",
            "display_mode": "enhanced",
            "tutorial_v1_seen": True,
            "history": [
                {"timestamp": "2026-12-20T10:00:00Z", "mode": "survival", "difficulty": "hard", "stage": 5, "score": 6100, "accuracy": 95.0, "availability": 92.0, "best_combo": 22, "duration_seconds": 185.0, "grade": "A", "won": False, "seed": 11},
                {"timestamp": "2026-12-20T09:00:00Z", "mode": "daily", "difficulty": "normal", "stage": 8, "score": 7300, "accuracy": 98.0, "availability": 96.0, "best_combo": 30, "duration_seconds": 90.0, "grade": "S", "won": True, "seed": 22},
                {"timestamp": "2026-12-20T08:00:00Z", "mode": "incident", "difficulty": "normal", "stage": 8, "score": 4200, "accuracy": 91.0, "availability": 88.0, "best_combo": 12, "duration_seconds": 90.0, "grade": "B", "won": True, "seed": 33},
                {"mode": "invalid_mode", "difficulty": "normal"},
            ],
        }
        m1 = validate_profile(old_full)
        m2 = validate_profile(m1)
        self.assertEqual(m1, m2)  # Idempotent!

        # 8/10 active + 2 legacy, no auto replacement unlocks, new counters start at 0
        self.assertEqual(len(m1["achievements"]), 8)
        self.assertEqual(len(ACHIEVEMENTS), 10)
        self.assertNotIn("crisis_manager", m1["achievements"])
        self.assertNotIn("reliable_operator", m1["achievements"])
        self.assertEqual(m1["legacy_achievements"], ["survivor", "daily"])
        self.assertEqual(m1["stats"]["best_incidents_won"], 0)
        self.assertEqual(m1["stats"]["arcade_wins"], 0)

        # Retired bests & history retained, bogus keys dropped
        self.assertEqual(m1["best"]["survival:hard"], 6100)
        self.assertEqual(m1["best"]["incident:normal"], 4200)
        self.assertEqual(m1["best"]["daily:normal"], 7300)
        self.assertNotIn("bogus:normal", m1["best"])
        self.assertEqual(m1["daily"]["2026-12-20"], 7300)
        self.assertEqual(len(m1["history"]), 3)

        # Browser records & achievements views separate active and Legacy read-only
        s = BrowserSession()
        s.import_profile(json.dumps(m1))
        s.key("a")
        fa = json.loads(s.frame())
        self.assertEqual(len(fa["view"]["items"]), 10)
        self.assertEqual([x["title"] for x in fa["view"]["legacy_items"]], ["Survivor", "Daily Operator"])
        s.key("enter")
        s.key("l")
        fr = json.loads(s.frame())
        self.assertEqual(len(fr["view"]["rows"]), 1)
        self.assertEqual(len(fr["view"]["legacy_rows"]), 3)
        self.assertTrue(all(h["legacy"] for h in fr["view"]["history"]))

        # Corrupt/malformed profile falls back cleanly
        self.assertEqual(validate_profile("corrupt"), fresh())
        self.assertEqual(validate_profile({"achievements": None, "legacy_achievements": ["daily", "daily", 99]})["legacy_achievements"], ["daily"])

    def test_a02_crisis_manager_and_reliable_operator_thresholds_and_exclusions(self):
        p = fresh()

        # Ineligible runs: failed run with 4 incidents, Operations Arcade win with 5 incidents, Career win
        g_fail = Game("arcade", "normal", seed=1)
        g_fail.health = 0
        g_fail.recovered = 4
        self.assertEqual(record_run(p, g_fail), [])
        self.assertEqual((p["stats"]["best_incidents_won"], p["stats"]["arcade_wins"]), (0, 0))

        g_ops = Game("arcade", "normal", seed=2, ruleset="operations")
        g_ops.tick = g_ops.duration
        g_ops.recovered = 5
        self.assertEqual(record_run(p, g_ops), [])
        self.assertEqual((p["stats"]["best_incidents_won"], p["stats"]["arcade_wins"]), (0, 0))

        # Career win with 2 incidents: advances best_incidents_won to 2, does NOT advance arcade_wins
        g_c2 = Game("career", "normal", seed=3, stage=4)
        g_c2.tick = g_c2.duration
        g_c2.recovered = 2
        res_c2 = record_run(p, g_c2)
        self.assertNotIn("crisis_manager", res_c2)
        self.assertEqual((p["stats"]["best_incidents_won"], p["stats"]["arcade_wins"]), (2, 0))
        self.assertEqual(achievement_progress(p)["crisis_manager"], {"current": 2, "target": 3})

        # Career win with 3 incidents: unlocks crisis_manager once
        g_c3 = Game("career", "normal", seed=4, stage=5)
        g_c3.tick = g_c3.duration
        g_c3.recovered = 3
        res_c3 = record_run(p, g_c3)
        self.assertIn("crisis_manager", res_c3)
        self.assertEqual(achievement_progress(p)["crisis_manager"], {"current": 3, "target": 3})

        # 4 Standard Arcade wins across difficulties: not yet reliable_operator
        for i, diff in enumerate(("easy", "normal", "hard", "normal")):
            ga = Game("arcade", diff, seed=10 + i)
            ga.tick = ga.duration
            ga.recovered = 4  # crisis_manager must NOT unlock again!
            res = record_run(p, ga)
            self.assertNotIn("crisis_manager", res)
            self.assertNotIn("reliable_operator", res)
        self.assertEqual(p["stats"]["arcade_wins"], 4)
        self.assertEqual(achievement_progress(p)["reliable_operator"], {"current": 4, "target": 5})

        # 5th Standard Arcade win unlocks reliable_operator exactly once; 6th does not re-unlock
        g5 = Game("arcade", "easy", seed=20)
        g5.tick = g5.duration
        self.assertIn("reliable_operator", record_run(p, g5))
        g6 = Game("arcade", "hard", seed=21)
        g6.tick = g6.duration
        self.assertNotIn("reliable_operator", record_run(p, g6))
        self.assertEqual(achievement_progress(p)["reliable_operator"], {"current": 5, "target": 5})


class TerminalAndPackagingTests(unittest.TestCase):
    """U02 & B01: Minimum/wide terminal no-color rendering and portable zipapp packaging."""

    def test_u02_terminal_demo_sizes_no_color_ascii(self):
        d = DemoSession()
        for target_tick in (0, 112, 320, 430, 515, 625, 740, 775, 825, 865, 900):
            while d.elapsed_ticks < target_tick:
                d.step_tick()
            for cols, rows in ((78, 25), (100, 30), (120, 35)):
                lines = ui.demo_screen(d, "classic", color=False, rows=rows, cols=cols, display_mode="auto", unicode_ok=False)
                self.assertEqual(len(lines), rows)
                self.assertLess(max(ui.cell_width(ln) for ln in lines), cols)
                self.assertTrue(all("\x1b" not in ln for ln in lines))
                txt = "\n".join(lines)
                self.assertIn("DEMO ", txt)
                self.assertIn("NOT SAVED", txt)
                self.assertNotIn("SANDBOX", txt)
                self.assertNotIn("PRACTICE", txt)
                if target_tick == 900:
                    self.assertIn("[Enter] Play Arcade", txt)
                    self.assertIn("[2] Start Career", txt)
                    self.assertIn("[R] Watch Again", txt)
                    self.assertIn("[Esc/Q] Menu", txt)
                else:
                    self.assertIn("[P] Pause", txt)
                    self.assertIn("[R] Restart", txt)

    def test_b01_portable_zipapp_contains_demo_and_runs_retained_cli(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "payment-rush.pyz"
            subprocess.run([sys.executable, str(ROOT / "scripts/build_portable.py"), str(out)], check=True, capture_output=True)
            with zipfile.ZipFile(out) as z:
                self.assertIn("payment_rush/demo.py", z.namelist())
            r1 = subprocess.run([sys.executable, str(out), "--headless-demo", "--seed", "42"], check=True, capture_output=True, text=True)
            self.assertGreater(json.loads(r1.stdout)["score"], 0)
            r2 = subprocess.run([sys.executable, str(out), "--headless-demo", "--mode", "career", "--stage", "8", "--seed", "42"], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(r2.stdout)["mode"], "career")
            r3 = subprocess.run([sys.executable, str(out), "--mode", "daily"], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 2)


if __name__ == "__main__":
    unittest.main()
