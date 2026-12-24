import json
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from payment_rush.engine import Game, Payment, Route, MODES, DIFFICULTIES, EVENTS
from payment_rush.storage import fresh, load_profile, save_profile, record_run
from payment_rush.__main__ import daily_seed, read_scenario, make_game, main
from payment_rush import ui

def payment(id=1,urgent=False,risk=False,duplicate=False,deadline=200,ref=None):
    return Payment(id,ref or str(id).zfill(6),10000,"WEB",urgent,risk,duplicate,0,deadline)

class EngineTests(unittest.TestCase):
    def game(self,**kwargs):
        g=Game(seed=7,**kwargs)
        g.queue=[]
        g.next_arrival=g.next_incident=10000
        return g

    def test_priority_policy(self):
        for p,r in [(payment(),Route.STANDARD),(payment(urgent=True),Route.INSTANT),
                    (payment(urgent=True,risk=True),Route.REVIEW),
                    (payment(urgent=True,risk=True,duplicate=True),Route.REJECT)]:
            self.assertEqual(p.route,r)

    def test_animation_and_completion(self):
        g=self.game()
        g.queue=[payment()]
        self.assertTrue(g.route(Route.STANDARD))
        self.assertEqual((len(g.flights),g.correct),(1,0))
        g.advance(.9)
        self.assertEqual(g.correct,0)
        g.advance(2)
        self.assertEqual((g.correct,g.approved,g.completed_value),(1,1,10000))
        self.assertGreater(g.score,100)
        self.assertEqual(g.accuracy,100)

    def test_wrong_selection_costs_integrity(self):
        g=self.game()
        g.queue=[payment()]
        self.assertFalse(g.route(Route.INSTANT))
        self.assertEqual(g.health,g.max_health-1)
        self.assertEqual((g.wrong,g.combo,len(g.queue)),(1,0,0))

    def test_duplicate_prevents_double_settlement(self):
        g=self.game()
        first=payment()
        g.finish(first,Route.STANDARD)
        g.finish(first,Route.STANDARD)
        duplicate=payment(2,duplicate=True,ref=first.reference)
        g.queue=[duplicate]
        self.assertTrue(g.route(Route.REJECT))
        self.assertEqual(g.correct,2)
        self.assertEqual(g.completed_value,10000)
        self.assertEqual(g.rejected,1)

    def test_reference_guard(self):
        g=self.game()
        g.finish(payment(),Route.STANDARD)
        g.finish(payment(2,ref="000001"),Route.STANDARD)
        self.assertEqual(g.completed_value,10000)
        self.assertEqual(g.wrong,1)

    def test_review_not_settled(self):
        g=self.game()
        g.queue=[payment(risk=True)]
        self.assertTrue(g.route(Route.REVIEW))
        g.advance(2)
        self.assertEqual((g.correct,g.reviewed,g.completed_value),(1,1,0))

    def test_expiry(self):
        g=self.game()
        g.queue=[payment(deadline=5)]
        g.advance(.5)
        self.assertEqual(g.missed,1)
        self.assertFalse(g.queue)

    def test_in_flight_expiry(self):
        g=self.game()
        g.queue=[payment(deadline=4)]
        self.assertTrue(g.route(Route.STANDARD))
        g.advance(.5)
        self.assertEqual(g.missed,1)
        self.assertFalse(g.flights)
        self.assertEqual(g.completed_value,0)

    def test_overflow(self):
        g=self.game()
        g.queue=[payment(i) for i in range(g.queue_limit)]
        g.spawn()
        self.assertEqual(g.missed,1)
        self.assertEqual(len(g.queue),g.queue_limit)

    def test_selection_survives_other_expiry(self):
        g=self.game()
        g.queue=[payment(1,deadline=2),payment(2),payment(3)]
        g.selection=1
        g.advance(.2)
        self.assertEqual(g.selected.id,2)

    def test_gateway_failover(self):
        g=self.game()
        g.start_event("gateway")
        lane=g.down_lane
        g.queue=[payment(urgent=lane==Route.INSTANT)]
        self.assertFalse(g.route(lane))
        prev=g.budget
        self.assertTrue(g.failover())
        self.assertEqual(g.budget,prev-35)
        self.assertEqual(g.lane_state(lane),"BACKUP")
        self.assertTrue(g.route(lane))
        self.assertFalse(g.failover())
        g.advance(6)
        self.assertIsNone(g.down_lane)
        self.assertEqual(g.recovered,1)

    def test_unknown_settled_status_never_retries(self):
        g=self.game()
        p=payment()
        p.state,p.route_used,p.outcome_settled="UNKNOWN",Route.STANDARD,True
        g.queue=[p]
        self.assertFalse(g.retry())
        self.assertTrue(g.check())
        self.assertFalse(g.retry())
        g.advance(1.1)
        self.assertEqual(g.approved,1)
        self.assertFalse(g.queue)
        self.assertEqual(g.completed_value,10000)

    def test_unknown_not_settled_replays_original_id(self):
        g=self.game()
        p=payment()
        p.state,p.route_used="UNKNOWN",Route.STANDARD
        g.queue=[p]
        self.assertFalse(g.retry())
        self.assertTrue(g.check())
        g.advance(1)
        self.assertEqual(g.selected.state,"RETRY")
        self.assertTrue(g.retry())
        self.assertIs(g.flights[0].payment,p)
        g.advance(3)
        self.assertEqual((g.approved,g.retries,g.completed_value),(1,1,10000))

    def test_actual_timeout_creates_unknown(self):
        g=self.game()
        g.start_event("timeout")
        i=next(i for i in range(1,100) if random.Random(f"{g.seed}:{i}:timeout").random()<.65 and random.Random(f"{g.seed}:{i}:outcome").random()>=.5)
        p=payment(i)
        g.queue=[p]
        self.assertTrue(g.route(Route.STANDARD))
        g.advance(2)
        self.assertEqual(g.selected.state,"UNKNOWN")
        self.assertEqual(g.correct,0)
        self.assertTrue(g.check())
        g.advance(1)
        self.assertEqual(g.selected.state,"RETRY")

    def test_upgrade_prices_and_caps(self):
        g=self.game()
        g.budget=5000
        self.assertTrue(g.upgrade(1))
        self.assertEqual(g.queue_limit,12)
        self.assertTrue(g.upgrade(1))
        self.assertFalse(g.upgrade(1))
        self.assertTrue(g.upgrade(2))
        self.assertFalse(g.upgrade(2))
        self.assertEqual(g.failover_cost,0)
        self.assertFalse(g.upgrade(10))
        self.assertFalse(g.upgrade(-1))

    def test_upgrades_improve_latency_and_sla(self):
        g=self.game()
        g.budget=1000
        self.assertTrue(g.upgrade(0))
        self.assertTrue(g.upgrade(3))
        g.queue=[payment(urgent=True)]
        g.route(Route.INSTANT)
        self.assertEqual(g.flights[0].due,8)
        g.spawn()
        self.assertEqual(g.queue[0].deadline,g.deadline+25)

    def test_sandbox_infinite_integrity(self):
        g=self.game(mode="sandbox",sandbox={"incidents":False})
        g.queue=[payment()]
        g.route(Route.INSTANT)
        self.assertEqual(g.health,g.max_health)
        g.start_event("gateway")
        self.assertFalse(g.event)
        self.assertFalse(g.over)

    def test_clean_audit_reward(self):
        g=self.game()
        g.start_event("audit")
        g.advance(6)
        self.assertEqual(g.score,200)
        self.assertEqual(g.budget,350)

    def test_failed_audit_no_reward(self):
        g=self.game()
        g.start_event("audit")
        g.queue=[payment()]
        g.route(Route.INSTANT)
        g.advance(6)
        self.assertEqual(g.score,0)

    def test_seed_deterministic(self):
        a,b=Game(seed=42),Game(seed=42)
        for _ in range(670):
            a.auto_action(); b.auto_action()
            a.advance(.1); b.advance(.1)
        self.assertEqual(a.score,b.score)
        self.assertEqual(a.queue,b.queue)
        self.assertEqual(a.log,b.log)

    def test_random_stream_independent_of_actions_and_overflow(self):
        a,b=Game("arcade",seed=991),Game("arcade",seed=991)
        for _ in range(300):
            a.auto_action();a.advance(.1);b.advance(.1)
            if b.over: break
            self.assertEqual(a.serial,b.serial)
            self.assertEqual(a.references,b.references)
            self.assertEqual(a.event,b.event)

    def test_advance_chunking(self):
        a,b=Game(seed=42),Game(seed=42)
        a.advance(4.5)
        for _ in range(45): b.advance(.1)
        self.assertEqual(a.tick,b.tick)
        self.assertEqual(a.queue,b.queue)

    def test_no_actions_after_end(self):
        g=self.game()
        g.health=0
        g.advance(10)
        self.assertEqual(g.tick,0)
        self.assertFalse(g.upgrade(0))

    def test_retired_modes_rejected_by_engine(self):
        for retired in ("survival", "incident", "daily", "demo"):
            with self.assertRaises(ValueError):
                Game(mode=retired)

    def test_all_modes_and_seeds_autoplay(self):
        for mode in MODES:
            for diff in DIFFICULTIES:
                for seed in range(4):
                    g=Game(mode,diff,seed,stage=8)
                    for _ in range(950):
                        if g.over: break
                        g.auto_action()
                        g.advance(.1)
                    self.assertGreater(g.correct,0,(mode,diff,seed))
                    self.assertGreaterEqual(g.health,0)
                    self.assertLessEqual(len(g.queue),g.queue_limit)
                    self.assertEqual(g.approved+g.reviewed+g.rejected,g.correct)
                    self.assertEqual(len(g.settled_refs),g.approved)

    def test_career_clear_each_stage(self):
        for stage in range(1,9):
            g=Game("career","normal",45,stage)
            for _ in range(600):
                g.auto_action()
                g.advance(.1)
            self.assertTrue(g.won,(stage,g.message))

    def test_circuit_breaker_isolates_lane_and_holds_sla(self):
        g=self.game()
        g.start_event("gateway")
        lane=g.down_lane
        p=payment(urgent=lane==Route.INSTANT,deadline=50)
        g.queue=[p]
        prev_budget=g.budget
        self.assertTrue(g.trip_breaker())
        self.assertEqual(g.budget,prev_budget)
        self.assertEqual(g.lane_state(lane),"ISOLATED")
        self.assertFalse(g.available(lane))
        g.advance(1.5)
        self.assertGreater(p.deadline,50)
        self.assertEqual(g.breakers_tripped,1)
        g.advance(2.0)
        self.assertIsNone(g.breaker_lane)

    def test_dlq_parks_and_recovers_without_double_settlement(self):
        g=self.game()
        p=payment(deadline=5)
        g.queue=[p]
        g.advance(.5)
        self.assertEqual(g.missed,1)
        self.assertEqual(len(g.dlq),1)
        self.assertTrue(g.recover_dlq())
        self.assertEqual(len(g.dlq),0)
        self.assertEqual(len(g.queue),1)
        self.assertTrue(g.queue[0].from_dlq)
        self.assertEqual(g.dlq_recovered,1)
        self.assertTrue(g.route(Route.STANDARD))
        g.advance(2.5)
        self.assertEqual(g.approved,1)
        self.assertEqual(g.completed_value,10000)

    def test_reconciliation_mismatch_check_and_resolve(self):
        g=self.game()
        p=payment()
        p.state,p.route_used,p.outcome_settled="MISMATCH",Route.STANDARD,True
        g.queue=[p]
        self.assertFalse(g.retry())
        self.assertTrue(g.check())
        self.assertEqual(p.state,"RECONCILE")
        g.advance(1.1)
        self.assertEqual(g.reconciled,1)
        self.assertEqual(g.approved,1)
        self.assertEqual(g.completed_value,10000)

    def test_liquidity_drain_and_rebalance(self):
        g=self.game()
        g.start_event("liquidity")
        for i in range(1,8):
            g.queue=[payment(i,urgent=True,deadline=400)]
            g.cooldowns[Route.INSTANT]=0
            g.route(Route.INSTANT)
        self.assertLess(g.liquidity,90)
        prev=g.budget
        self.assertTrue(g.rebalance_liquidity())
        self.assertEqual(g.liquidity,g.max_liquidity)
        self.assertEqual(g.budget,prev-g.liquidity_rebalance_cost)
        self.assertEqual(g.liquidity_rebalances,1)
        self.assertFalse(g.rebalance_liquidity())

    def test_cascading_incident_from_unmitigated_gateway(self):
        g=self.game(mode="career",stage=6)
        g.start_event("gateway")
        g.advance(3.2)
        self.assertTrue(g.has_event("lag"))
        self.assertEqual(g.cascades,1)
        self.assertGreaterEqual(len(g.active_incidents()),2)

    def test_cto_stage_8_boss_wave(self):
        g=Game("career","normal",45,stage=8)
        saw_boss=False
        for _ in range(600):
            if g.boss_active:
                saw_boss=True
                self.assertGreaterEqual(len(g.active_incidents()),3)
            g.auto_action()
            g.advance(.1)
        self.assertTrue(saw_boss)
        self.assertTrue(g.won)
        rep=g.shift_report()
        self.assertTrue(rep["kpis"]["boss_survived"])
        self.assertIn(rep["grade"],("S","A","B","C"))

    def test_broker_telemetry_and_shift_report(self):
        g=self.game()
        g.queue=[payment(i) for i in range(1,7)]
        self.assertEqual(g.broker_status,"BACKLOG")
        g.start_event("lag")
        self.assertEqual(g.broker_status,"CONGESTED")
        self.assertGreater(g.broker_consumer_lag,0)
        rep=g.shift_report()
        self.assertEqual(rep["objectives_total"],3)
        self.assertTrue(rep["insights"])

class ProfileTests(unittest.TestCase):
    def test_migration_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/"scores.json").write_text('{"normal":250,"hard":true,"other":3}')
            (p/"profile.json").write_text('not json')
            profile=load_profile(p)
            self.assertEqual(profile["best"]["arcade:normal"],250)
            self.assertEqual(profile["best"]["arcade:hard"],0)

    def test_atomic_save_and_reload(self):
        with tempfile.TemporaryDirectory() as d:
            p=fresh()
            p["theme"]="ice"
            p["best"]["arcade:normal"]=999
            self.assertTrue(save_profile(p,d))
            self.assertEqual(load_profile(d),p)

    def test_career_unlock_and_achievement(self):
        p=fresh()
        g=Game("career",seed=1,stage=1)
        g.tick=g.duration
        g.score=150
        new=record_run(p,g)
        self.assertEqual(p["career_unlocked"],2)
        self.assertIn("first_shift",new)
        self.assertIn("perfect",new)
        self.assertEqual(p["best"]["career:normal:1"],150)

    def test_sandbox_never_recorded(self):
        p=fresh()
        g=Game("sandbox",seed=1)
        self.assertEqual(record_run(p,g),[])
        self.assertEqual(p,fresh())

    def test_legacy_daily_record_preserved(self):
        from payment_rush.storage import validate_profile
        raw={"best":{"daily:normal":800},"daily":{"2026-12-22":800},"achievements":["daily"],
             "history":[{"timestamp":"2026-12-22T12:00:00Z","mode":"daily","difficulty":"normal","stage":1,"score":800,"accuracy":100.0,"availability":100.0,"best_combo":10,"duration_seconds":90.0,"grade":"A","won":True,"seed":3}]}
        p=validate_profile(raw)
        self.assertEqual(p["daily"]["2026-12-22"],800)
        self.assertEqual(p["best"]["daily:normal"],800)
        self.assertIn("daily",p["legacy_achievements"])
        self.assertNotIn("daily",p["achievements"])
        self.assertEqual(len(p["history"]),1)
        self.assertEqual(p["history"][0]["mode"],"daily")

    def test_history_validation_migration_and_limit(self):
        from payment_rush.storage import validate_profile, HISTORY_LIMIT
        # Legacy v1.0 profile without history migrates cleanly.
        legacy={"best":{"arcade:normal":1200},"career_unlocked":2,"career_completed":[1],"theme":"matrix"}
        migrated=validate_profile(legacy)
        self.assertEqual(migrated["best"]["arcade:normal"],1200)
        self.assertEqual(migrated["history"],[])
        # Invalid history entries are ignored, valid ones retained and bounded.
        p=fresh()
        for i in range(HISTORY_LIMIT+5):
            g=Game("arcade",seed=i)
            g.tick=g.duration; g.score=100+i
            record_run(p,g,timestamp=f"2026-12-22T12:{i%60:02d}:00Z")
        self.assertEqual(len(p["history"]),HISTORY_LIMIT)
        self.assertEqual(p["history"][0]["score"],100+HISTORY_LIMIT+4)
        sanitized=validate_profile({"history":[{"mode":"bad"},p["history"][0]]})
        self.assertEqual(len(sanitized["history"]),1)

    def test_all_ten_achievements_dynamic_engine_thresholds(self):
        from payment_rush.storage import ACHIEVEMENTS, achievement_progress
        p=fresh()
        # 1. Failed run just below thresholds -> nothing unlocks
        g=Game("arcade",seed=1)
        g.health=0; g.best_combo=19; g.reviewed=12; g.rejected=12
        g.failovers=4; g.retries=4; g.upgrades=[2,1,0,0]; g.recovered=4
        self.assertEqual(record_run(p,g),[])
        prog=achievement_progress(p)
        self.assertEqual(prog["fraud"],{"current":24,"target":25})
        self.assertEqual(prog["firefighter"],{"current":4,"target":5})
        self.assertEqual(prog["safe_retry"],{"current":4,"target":5})
        self.assertEqual(prog["cto"],{"current":0,"target":8})
        self.assertEqual(prog["crisis_manager"],{"current":0,"target":3})
        self.assertEqual(prog["reliable_operator"],{"current":0,"target":5})

        # 2. Winning Arcade with 2 incidents -> first_shift, perfect, combo, fraud, firefighter, safe_retry, architect
        g2=Game("arcade",seed=2)
        g2.tick=g2.duration; g2.best_combo=20; g2.reviewed=1; g2.failovers=1; g2.retries=1
        g2.upgrades=[2,2,0,0]; g2.recovered=2
        unlocked=record_run(p,g2)
        self.assertSetEqual(set(unlocked),{"first_shift","perfect","combo","fraud","firefighter","safe_retry","architect"})
        self.assertEqual(achievement_progress(p)["crisis_manager"],{"current":2,"target":3})
        self.assertEqual(achievement_progress(p)["reliable_operator"],{"current":1,"target":5})

        # 3. Winning Arcade with 3 incidents -> crisis_manager
        g3=Game("arcade","hard",seed=3)
        g3.tick=g3.duration; g3.recovered=3
        self.assertEqual(record_run(p,g3),["crisis_manager"])

        # 4. Three more Arcade wins -> total 5 -> reliable_operator
        for i in range(3):
            ga=Game("arcade","easy" if i==0 else "normal",seed=10+i)
            ga.tick=ga.duration
            res=record_run(p,ga)
            if i<2:
                self.assertEqual(res,[])
            else:
                self.assertEqual(res,["reliable_operator"])

        # 5. Complete all 8 career stages -> cto
        for stage in range(1,9):
            gc=Game("career",seed=stage,stage=stage)
            gc.tick=gc.duration
            res=record_run(p,gc)
            if stage<8:
                self.assertNotIn("cto",res)
            else:
                self.assertIn("cto",res)

        self.assertSetEqual(set(p["achievements"]),set(ACHIEVEMENTS))
        self.assertEqual(achievement_progress(p)["cto"],{"current":8,"target":8})
        self.assertEqual(achievement_progress(p)["crisis_manager"],{"current":3,"target":3})
        self.assertEqual(achievement_progress(p)["reliable_operator"],{"current":5,"target":5})

    def test_scenario_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"scenario.json"
            p.write_text(json.dumps({"interval_ticks":16,"events":["timeout"],"incidents":True}))
            self.assertEqual(read_scenario(p)["events"],["timeout"])
            p.write_text('{"interval_ticks":0}')
            with self.assertRaises(ValueError): read_scenario(p)

class UITests(unittest.TestCase):
    def test_all_screens_fit_minimum(self):
        for theme in ui.THEMES:
            g=Game(seed=1)
            g.budget=9999;g.upgrade(1);g.upgrade(1)
            for i in range(15):g.spawn()
            g.selection=13
            p=fresh()
            screens=[ui.menu("arcade","hard",8,p,"2026-12-22",theme,True),ui.menu("demo","hard",8,p,"2026-12-22",theme,True),
                     ui.game_screen(g,False,theme,True),
                     ui.game_screen(g,True,theme,True),ui.help_screen(theme,True),ui.upgrades(g,theme,True),
                     ui.audit(g,theme,True),ui.achievements(p,theme,True),ui.records(p,theme,True),
                     ui.results(g,[],"Profile saved",theme,True)]
            for screen in screens:
                self.assertLessEqual(len(screen),ui.MIN_ROWS)
                self.assertLess(max(map(lambda ln:len(ui.plain(ln)),screen)),ui.MIN_COLS)

    def test_main_menu_sections_controls_and_layouts(self):
        from payment_rush.storage import ACHIEVEMENTS
        p=fresh()
        p["achievements"]=list(ACHIEVEMENTS)[:2]
        p["daily"]["2026-12-24"]=123456
        sep="-"*76

        # Compact 78x25 (and Classic display override on larger terminal)
        for display_mode,rows,cols in (("auto",25,78),("enhanced",25,78),("classic",35,120)):
            for mode in ("arcade","career","sandbox","demo"):
                for stage in range(1,9):
                    raw=ui.menu(mode,"hard",stage,p,"2026-12-24","matrix",True,
                                display_mode=display_mode,ruleset="operations" if mode=="arcade" else "standard",
                                rows=rows,cols=cols)
                    plain_lines=[ui.plain(ln) for ln in raw]
                    self.assertLessEqual(len(plain_lines),ui.MIN_ROWS)
                    self.assertLess(max(map(len,plain_lines)),ui.MIN_COLS)
                    self.assertIn("  GAME MODES",plain_lines)
                    idx_settings=plain_lines.index("  GAME SETTINGS")
                    idx_disclaimer=plain_lines.index("  DISCLAIMER")
                    self.assertEqual(plain_lines[idx_settings-2:idx_settings],[sep,sep])
                    self.assertEqual(plain_lines[idx_disclaimer-2:idx_disclaimer],[sep,sep])
                    self.assertIn("  All payments are fictional. No connection to banking systems.",plain_lines)
                    self.assertIn("  DEVELOPED BY: Denis Malendra",plain_lines)
                    settings_block="\n".join(plain_lines[idx_settings:idx_disclaimer])
                    if mode=="demo":
                        self.assertNotIn("Difficulty:",settings_block)
                        self.assertIn("[ENTER] Watch Demo",settings_block)
                    else:
                        self.assertIn("  [D]     Difficulty:",settings_block)
                        if mode=="sandbox":
                            self.assertIn("Sandbox: Scores are not saved",settings_block)
                        else:
                            self.assertIn("  [O]     Ruleset:",settings_block)
                        self.assertIn("[ENTER] Start shift",settings_block)
                    self.assertIn("Career:",settings_block)
                    self.assertIn("[J/K] Select unlocked mission",settings_block)
                    self.assertIn(f"  [A]     Achievements: 2/{len(ACHIEVEMENTS)}   [T] Theme: matrix   [V] Display: {display_mode.upper()}",settings_block)

        # Spacious >= 30 rows (auto/enhanced) adds extra breathing room and per-row A/T/V
        spacious=[ui.plain(ln) for ln in ui.menu("arcade","normal",1,p,"2026-12-24","matrix",False,
                                                  display_mode="enhanced",ruleset="standard",rows=30,cols=100)]
        self.assertLessEqual(len(spacious),30)
        self.assertLess(max(map(len,spacious)),ui.MIN_COLS)
        idx_settings=spacious.index("  GAME SETTINGS")
        idx_disclaimer=spacious.index("  DISCLAIMER")
        self.assertEqual(spacious[idx_settings-3:idx_settings],["",sep,sep])
        self.assertEqual(spacious[idx_disclaimer-3:idx_disclaimer],["",sep,sep])
        self.assertIn(f"  [A]     Achievements: 2/{len(ACHIEVEMENTS)}",spacious)
        self.assertIn("  [T]     Theme: matrix",spacious)
        self.assertIn("  [V]     Display: ENHANCED",spacious)
        self.assertIn("  All payments are fictional. No connection to banking systems.",spacious)
        self.assertIn("  DEVELOPED BY: Denis Malendra",spacious)
        # No-color renders zero ANSI escape codes
        self.assertTrue(all("\x1b[" not in ln for ln in ui.menu("arcade","normal",1,p,"2026-12-24","matrix",False,rows=30,cols=100)))

    def test_results_table_preserves_metrics_and_controls(self):
        g=Game(seed=337453283)
        g.tick=g.duration
        g.score=10718
        g.correct,g.best_combo=61,61
        g.approved,g.reviewed,g.rejected=37,12,12
        g.health=5
        g.completed_value=17405690
        g.recovered,g.checked,g.retries,g.failovers=4,1,1,1
        expected=[
            ("METRIC", "VALUE", "METRIC", "VALUE"),
            ("Score", "10,718", "Accuracy", "100.0%"),
            ("Best combo", "x61", "Time", "90.0s"),
            ("Stage", "8", "Integrity left", "5"),
            ("Approved", "37", "Correct", "61"),
            ("Review", "12", "Wrong", "0"),
            ("Rejected", "12", "Missed", "0"),
            ("Unresolved", "1", "Processed value", "174,056.90 CR"),
            ("Incidents resolved", "4", "Checks", "1"),
            ("Failovers", "1", "Retries", "1"),
            ("Upgrades", "0", "Seed", "337453283"),
        ]
        for theme in ui.THEMES:
            for color in (False,True):
                lines=[ui.plain(line) for line in ui.results(
                    g,[],"Practice/demo: scores not recorded.",theme,color,True)]
                self.assertIn("SHIFT COMPLETE",lines[0])
                rows=[line for line in lines if line.startswith("|")]
                self.assertEqual([tuple(cell.strip() for cell in row.split("|")[1:-1])
                                  for row in rows],expected)
                divider_positions=[i for i,c in enumerate(rows[0]) if c=="|"]
                for row in rows:
                    self.assertEqual([i for i,c in enumerate(row) if c=="|"],divider_positions)
                self.assertIn("not counted as errors","\n".join(lines))
                self.assertIn("No new achievements.","\n".join(lines))
                self.assertEqual(lines[-2],"Practice/demo: scores not recorded.")
                self.assertIn("[R] Replay seed",lines[-1])
                self.assertIn("[ENTER] Main menu",lines[-1])
                self.assertIn("[Q] Exit",lines[-1])

    def test_results_with_all_achievements_fit_minimum(self):
        from payment_rush.storage import ACHIEVEMENTS
        g=Game(seed=2**32-1)
        for theme in ui.THEMES:
            lines=[ui.plain(line) for line in ui.results(
                g,list(ACHIEVEMENTS),"Local profile saved.",theme,True)]
            self.assertLessEqual(len(lines),ui.MIN_ROWS)
            self.assertLess(max(map(len,lines)),ui.MIN_COLS)
            for title,_ in ACHIEVEMENTS.values():
                self.assertIn("+ "+title,"\n".join(lines))
            self.assertEqual(lines[-2],"Local profile saved.")
            self.assertIn("[Q] Exit",lines[-1])

    def test_records_table_empty_and_ranked(self):
        p=fresh()
        empty=ui.records(p,"classic",False)
        self.assertIn("No records yet.","\n".join(empty))
        p["best"].update({"arcade:normal":10718,"survival:hard":5122,"career:normal:8":9500})
        lines=ui.records(p,"classic",False)
        rows=[tuple(cell.strip() for cell in line.split("|")[1:-1])
              for line in lines if line.startswith("|")]
        self.assertEqual(rows,[("MODE / DIFFICULTY / MISSION","BEST SCORE"),
                               ("ARCADE / NORMAL","10,718"),("CAREER / NORMAL / 8","9,500")])
        joined="\n".join(lines)
        self.assertIn("LEGACY (read-only)",joined)
        self.assertIn("SURVIVAL / HARD",joined)
        p["best"].update({f"career:{diff}:{stage}":stage for diff in DIFFICULTIES for stage in range(1,9)})
        lines=[ui.plain(line) for line in ui.records(p,"classic",True)]
        self.assertLessEqual(len(lines),ui.MIN_ROWS)
        self.assertLess(max(map(len,lines)),ui.MIN_COLS)
        self.assertIn("[ENTER] Return to menu",lines[-1])


    def test_game_clock_for_timed_and_endless_modes(self):
        for mode, seconds in (("arcade",90),("career",60)):
            g=Game(mode,seed=1)
            self.assertIn(f"TIME LEFT {seconds//60:02d}:{seconds%60:02d}",
                          ui.game_screen(g,False,"classic",False)[0])
            g.advance(2)
            self.assertIn(f"TIME LEFT {(seconds-2)//60:02d}:{(seconds-2)%60:02d}",
                          ui.game_screen(g,True,"classic",False)[0])
            g.tick=g.duration
            self.assertIn("TIME LEFT 00:00",ui.game_screen(g,False,"classic",False)[0])
        g=Game("sandbox",seed=1)
        g.tick=653
        self.assertIsNone(g.remaining)
        self.assertIn("ELAPSED 01:05",ui.game_screen(g,False,"classic",False)[0])

    def test_game_controls_vertical_and_responsive_queue(self):
        g=Game("sandbox",seed=1)
        g.budget=9999
        g.upgrade(1)
        g.upgrade(1)
        for _ in range(13): g.spawn()
        g.selection=10
        for height in range(ui.MIN_ROWS,33):
            for demo in (False,True):
                for color in (False,True):
                    lines=[ui.plain(line) for line in ui.game_screen(
                        g,False,"classic",color,demo,rows=height)]
                    self.assertLessEqual(len(lines),height)
                    self.assertLess(max(map(len,lines)),ui.MIN_COLS)
                    controls=lines[-9:]
                    self.assertIn("GAMEPLAY",controls[0])
                    self.assertIn("MENU",controls[0])
                    for i,key in enumerate("1234",1):
                        self.assertTrue(controls[i].lstrip().startswith(f"[{key}]"))
                    for i,key in enumerate("CRFUAP?Q",1):
                        self.assertTrue(controls[i][38:].lstrip().startswith(f"[{key}]"))
                    self.assertNotIn("[X] Finish",controls[7])
                    self.assertTrue(any(line.lstrip().startswith(">") and
                                        g.selected.reference in line for line in lines))
                    visible=min(6,height-22)
                    self.assertEqual(sum(line.startswith((" >  ","    0")) for line in lines),visible)


class ApplicationResultsTests(unittest.TestCase):
    def run_application(self, args, keys, game=None):
        """Exercise the real input/state loop without an OS-specific terminal."""
        frames=[]
        profile=fresh()
        class FakeTerminal:
            def __enter__(self): return self
            def __exit__(self,*exc): pass
            def size(self): return os.terminal_size((78,25))
            def keys(self): return next(inputs)
            def draw(self,lines): frames.append("\n".join(map(ui.plain,lines)))
        inputs=iter(keys)
        with patch("payment_rush.__main__.Terminal",FakeTerminal), \
             patch("payment_rush.__main__.load_profile",return_value=profile), \
             patch("payment_rush.__main__.save_profile",return_value=True) as saved, \
             patch("payment_rush.__main__.time.sleep"):
            if game is None:
                self.assertEqual(main(["--no-color",*args]),0)
            else:
                with patch("payment_rush.__main__.make_game",return_value=game):
                    self.assertEqual(main(["--no-color",*args]),0)
            return frames,profile,saved.call_count

    def assert_scoreboard(self,frames):
        results=[frame for frame in frames if "SCOREBOARD" in frame]
        self.assertTrue(results)
        self.assertIn("| METRIC",results[-1])
        self.assertIn("[ENTER] Main menu",results[-1])
        return results[-1]

    def test_quit_shows_unsaved_scoreboard_then_menu(self):
        frames,profile,saves=self.run_application([], [["\r"],["q"],["\r"],["q"]])
        self.assertIn("Score not recorded",self.assert_scoreboard(frames))
        self.assertIn("GAME MODES",frames[-1])
        self.assertEqual(profile["best"],{})
        self.assertEqual(saves,0)

    def test_arcade_demo_finish_shows_scoreboard_without_save(self):
        g=Game(seed=1)
        g.tick=g.duration
        frames,profile,saves=self.run_application(
            ["--mode","arcade","--demo"], [[],["q"]],g)
        self.assertIn("Practice/demo: scores not recorded",self.assert_scoreboard(frames))
        self.assertEqual(profile["best"],{})
        self.assertEqual(saves,0)

    def test_sandbox_quit_shows_scoreboard_without_save(self):
        frames,profile,saves=self.run_application(
            ["--mode","sandbox"], [["\r"],["q"],["q"]])
        self.assertIn("Practice/demo: scores not recorded",self.assert_scoreboard(frames))
        self.assertEqual(profile["best"],{})
        self.assertEqual(saves,0)

    def test_timed_completion_shows_and_saves_scoreboard(self):
        g=Game(seed=1)
        g.tick=g.duration
        frames,profile,saves=self.run_application([], [["\r"],[],["q"]],g)
        self.assertIn("SHIFT COMPLETE",self.assert_scoreboard(frames))
        self.assertIn("arcade:normal",profile["best"])
        self.assertEqual(saves,1)
