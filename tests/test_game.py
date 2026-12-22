import json
import random
import tempfile
import unittest
from pathlib import Path
from payment_rush.engine import Game, Payment, Route, MODES, DIFFICULTIES, EVENTS
from payment_rush.storage import fresh, load_profile, save_profile, record_run
from payment_rush.__main__ import daily_seed, read_scenario, make_game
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

    def test_daily_random_stream_independent_of_actions_and_overflow(self):
        a,b=Game("daily",seed=991),Game("daily",seed=991)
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

    def test_survival_end(self):
        g=self.game(mode="survival")
        self.assertTrue(g.end_survival())
        self.assertTrue(g.over)
        self.assertFalse(g.won)
        self.assertFalse(g.end_survival())

    def test_daily_same_seed_fixed_difficulty(self):
        day="2026-12-22"
        a=make_game("daily","hard",1,7,{},day)
        b=make_game("daily","easy",1,999,{},day)
        self.assertEqual(a.seed,b.seed)
        self.assertEqual(a.difficulty,"normal")
        self.assertNotEqual(daily_seed(day),daily_seed("2026-12-23"))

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

    def test_daily_record(self):
        p=fresh();g=Game("daily",seed=3)
        g.tick=g.duration;g.score=800
        record_run(p,g,"2026-12-22")
        self.assertEqual(p["daily"]["2026-12-22"],800)
        self.assertIn("daily",p["achievements"])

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
            screens=[ui.menu("incident","hard",8,p,"2026-12-22",theme,True),ui.game_screen(g,False,theme,True),
                     ui.game_screen(g,True,theme,True),ui.help_screen(theme,True),ui.upgrades(g,theme,True),
                     ui.audit(g,theme,True),ui.achievements(p,theme,True),ui.records(p,theme,True),
                     ui.results(g,[],"Profile saved",theme,True)]
            for screen in screens:
                self.assertLessEqual(len(screen),ui.MIN_ROWS)
                self.assertLess(max(map(lambda ln:len(ui.plain(ln)),screen)),ui.MIN_COLS)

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
                               ("ARCADE / NORMAL","10,718"),("CAREER / NORMAL / 8","9,500"),
                               ("SURVIVAL / HARD","5,122")])
        p["best"].update({f"career:{diff}:{stage}":stage for diff in DIFFICULTIES for stage in range(1,9)})
        lines=[ui.plain(line) for line in ui.records(p,"classic",True)]
        self.assertEqual(sum(line.startswith("|") for line in lines),16)
        self.assertLessEqual(len(lines),ui.MIN_ROWS)
        self.assertLess(max(map(len,lines)),ui.MIN_COLS)
        self.assertIn("[ENTER] Return to menu",lines[-1])
