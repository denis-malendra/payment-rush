"""Nonblocking, in-memory browser adapter for the Python game engine and UI."""
from datetime import datetime, timezone
import json
from .engine import (
    DIFFICULTIES,
    LANES,
    MISSIONS,
    MISSION_OBJECTIVES,
    MODES,
    POLICY_STRIP,
    TICKS,
    UPGRADES,
    selected_hint,
)
from .__main__ import ROUTES, make_game
from .storage import ACHIEVEMENTS, achievement_progress, fresh, record_run, validate_profile
from .tutorial import TutorialSession
from . import ui

SCHEMA_VERSION = 2


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


class BrowserSession:
    """One tab's session; no disk writes, OS terminal calls or network access."""
    def __init__(self):
        self.profile = fresh()
        self.mode, self.diff, self.stage = "arcade", "normal", 1
        self.theme, self.state = "classic", "menu"
        self.day = utc_day()
        self.session_day = self.day
        self.g = None
        self.tutorial = None
        self.paused = False
        self.new = []
        self.save_status = ""
        self.persistence_enabled = False
        self.profile_revision = 0
        self.run_id = 0
        self.last_abandoned = False
        self.last_personal_best = None
        self.last_is_new_best = False
        self._event_cursor = 0
        self._session_events = []

    def set_persistence(self, enabled):
        """Inform session whether browser localStorage saving is enabled."""
        self.persistence_enabled = bool(enabled)

    def export_profile(self):
        """Return validated JSON string of the current profile and run history."""
        return json.dumps(validate_profile(self.profile))

    def import_profile(self, raw_json):
        """Load and sanitize profile/history JSON persisted in the user's browser."""
        try:
            data = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
        except (TypeError, ValueError):
            return False
        if not isinstance(data, dict):
            return False
        self.profile = validate_profile(data)
        self.theme = self.profile["theme"]
        self.stage = max(1, min(self.profile["career_unlocked"], self.stage))
        return True

    def clear_profile(self):
        """Clear saved profile, personal bests, career progress and run history."""
        self.profile = fresh()
        self.theme = self.profile["theme"]
        self.stage = 1
        self.profile_revision += 1
        return True

    def _push_session_event(self, kind, **data):
        entry = {"seq": f"s-{len(self._session_events)+1}-{self.g.tick if self.g else 0}", "kind": kind}
        entry.update(data)
        self._session_events.append(entry)

    def start(self, replay=False):
        if replay:
            g = self.g
            self.g = make_game(g.mode, g.difficulty, g.stage, g.seed, {}, self.session_day)
        else:
            self.day = self.session_day = utc_day()
            self.g = make_game(self.mode, self.diff, self.stage, None, {}, self.session_day)
        self.tutorial = None
        self.paused, self.state = False, "game"
        self.run_id += 1
        self.last_abandoned = False
        self.last_personal_best = None
        self.last_is_new_best = False
        self._event_cursor = 0
        self._session_events = []

    def start_tutorial(self):
        """Launch the isolated 5-step guided practice exercise from menu or menu-help."""
        if self.state not in ("menu", "help"):
            return False
        self.tutorial = TutorialSession()
        self.state = "tutorial"
        return True

    def finish(self, abandoned=False):
        self.new = []
        self.last_abandoned = bool(abandoned)
        prev_unlocked = self.profile["career_unlocked"]
        record_key = f"{self.g.mode}:{self.g.difficulty}" + (f":{self.g.stage}" if self.g.mode == "career" else "")
        prev_best = self.profile["best"].get(record_key)
        if self.g.mode == "sandbox":
            self.save_status = "Practice: scores not recorded."
            self.last_personal_best = None
            self.last_is_new_best = False
        elif abandoned:
            self.save_status = "Shift ended early. Score not recorded."
            self.last_personal_best = prev_best
            self.last_is_new_best = False
        else:
            self.new = record_run(self.profile, self.g, self.session_day)
            self.profile_revision += 1
            self.last_personal_best = self.profile["best"].get(record_key)
            self.last_is_new_best = bool(self.g.score > 0 and (prev_best is None or self.g.score > prev_best))
            self.save_status = (
                "Saved locally in this browser."
                if self.persistence_enabled
                else "Score recorded for this browser session."
            )
            for key in self.new:
                title, desc = ACHIEVEMENTS[key]
                self._push_session_event("achievement_unlocked", id=key, title=title, desc=desc)
            if self.profile["career_unlocked"] > prev_unlocked:
                stage = self.profile["career_unlocked"]
                self._push_session_event(
                    "mission_unlocked",
                    stage=stage,
                    title=MISSIONS[stage - 1][0],
                    desc=MISSIONS[stage - 1][1],
                )
        self.state = "results"

    def tick(self, dt):
        if self.state == "game" and not self.paused:
            self.g.advance(max(0, min(float(dt), .25)))
            if self.g.over:
                self.finish()

    def select_payment(self, payment_id):
        """Select a queued payment directly by its stable integer ID."""
        if self.state != "game" or self.paused or self.g is None:
            return False
        try:
            target_id = int(payment_id)
        except (TypeError, ValueError):
            return False
        for i, p in enumerate(self.g.queue):
            if p.id == target_id:
                self.g.selection = i
                return True
        return False

    def act_on_payment(self, key, expected_id=None):
        """Execute a payment-targeted action only if expected_id still matches selection."""
        if self.state != "game" or self.paused or self.g is None:
            return False
        if expected_id is not None:
            try:
                target_id = int(expected_id)
            except (TypeError, ValueError):
                return False
            sel = self.g.selected
            if sel is None or sel.id != target_id:
                self._push_session_event(
                    "selection_changed",
                    message="Selection changed. Choose a payment.",
                )
                return False
        self.key(key)
        return True

    def key(self, key):
        key = str(key).lower()
        enter = key in ("enter", "\r", "\n")
        back = key in ("escape", "\x1b", "q")
        if self.state == "menu":
            if key in tuple("123456"):
                self.mode = MODES[int(key)-1]
            elif key == "d":
                opts = list(DIFFICULTIES)
                self.diff = opts[(opts.index(self.diff)+1) % len(opts)]
            elif key == "j":
                self.stage = min(self.profile["career_unlocked"], self.stage+1)
            elif key == "k":
                self.stage = max(1, self.stage-1)
            elif key == "t":
                self.theme = ui.THEMES[(ui.THEMES.index(self.theme)+1) % len(ui.THEMES)]
                self.profile["theme"] = self.theme
                self.profile_revision += 1
            elif key == "g":
                self.start_tutorial()
            elif key in ("h", "a", "l"):
                self.state = {"h":"help", "a":"achievements", "l":"records"}[key]
            elif enter or key == " ":
                self.start()
        elif self.state == "tutorial":
            if self.tutorial is None:
                self.state = "menu"
            else:
                outcome = self.tutorial.handle_key(key)
                if outcome in ("skip", "menu", "start_arcade"):
                    if self.persistence_enabled:
                        self.profile["tutorial_v1_seen"] = True
                        self.profile_revision += 1
                    self.tutorial = None
                    if outcome == "start_arcade":
                        self.mode = "arcade"
                        self.start(replay=False)
                    else:
                        self.state = "menu"
        elif self.state == "help":
            if key == "g":
                self.start_tutorial()
            elif enter or back:
                self.state = "menu"
        elif self.state in ("achievements", "records"):
            if enter or back:
                self.state = "menu"
        elif self.state == "game":
            if key == "q":
                self.g.ended = True
                self.finish(abandoned=True)
            elif key == "p":
                self.paused = not self.paused
            elif key in ("u", "a", "?"):
                self.state = {"u":"shop", "a":"audit", "?":"gamehelp"}[key]
            elif key == "x" and self.g.mode == "survival":
                if self.g.end_survival():
                    self.finish()
            elif not self.paused:
                if key in ROUTES:
                    self.g.route(ROUTES[key])
                elif key in ("up", "w"):
                    self.g.move(-1)
                elif key in ("down", "s"):
                    self.g.move(1)
                elif key == "c":
                    self.g.check()
                elif key == "r":
                    self.g.retry()
                elif key == "f":
                    self.g.failover()
                elif key == "b":
                    self.g.trip_breaker()
                elif key == "e":
                    self.g.recover_dlq()
                elif key == "v":
                    self.g.rebalance_liquidity()
                if self.g.over:
                    self.finish()
        elif self.state == "shop":
            if key in tuple("1234"):
                self.g.upgrade(int(key)-1)
            elif enter or back or key == "u":
                self.state = "game"
        elif self.state in ("audit", "gamehelp"):
            if enter or back or key == ("a" if self.state == "audit" else "?"):
                self.state = "game"
        elif self.state == "results":
            if key == "r":
                self.start(replay=True)
            elif enter or back:
                if self.g.mode == "career" and self.g.won:
                    self.stage = min(self.profile["career_unlocked"], self.g.stage+1)
                self.state = "menu"

    def _drain_events(self):
        out = []
        if self.g is not None:
            for ev in self.g.events:
                if ev["seq"] > self._event_cursor:
                    out.append(ev)
                    self._event_cursor = ev["seq"]
        if self._session_events:
            out.extend(self._session_events)
            self._session_events = []
        return out

    def _game_snapshot(self):
        g = self.g
        if g is None:
            return None
        selected = g.selected
        lanes = {}
        for lane in LANES:
            st = g.lane_state(lane)
            is_down = g._lane_down_active(lane)
            breaker_rem = max(0, (g.breaker_until - g.tick + TICKS - 1) // TICKS) if g.breaker_lane == lane and g.breaker_until > g.tick else 0
            lanes[lane.value] = {
                "state": st,
                "available": g.available(lane),
                "cooldown_ticks": max(0, g.cooldowns[lane] - g.tick),
                "is_down": is_down,
                "via_backup": bool(is_down and g.failover_until > g.tick),
                "isolated": st == "ISOLATED",
                "breaker_remaining_seconds": breaker_rem,
            }
        # Never expose hidden outcome_settled or flight.unknown flags to the browser UI.
        queue = []
        for idx, tx in enumerate(g.queue):
            dl = g.payment_deadline(tx, cells=6)
            tx_hint, tx_perm = selected_hint(tx)
            queue.append({
                "id": tx.id,
                "reference": tx.reference,
                "source": tx.source,
                "cents": tx.cents,
                "urgent": tx.urgent,
                "risk": tx.risk,
                "duplicate": tx.duplicate,
                "state": tx.state,
                "from_dlq": tx.from_dlq,
                "created_tick": tx.created,
                "deadline_tick": tx.deadline,
                "remaining_ticks": dl["remaining_ticks"],
                "remaining_seconds": dl["remaining_seconds"],
                "total_sla_ticks": dl["total_sla_ticks"],
                "sla_fraction": round(dl["fraction"], 4),
                "sla_urgency": dl["urgency"],
                "deadline_held": dl["held"],
                "hint": tx_hint,
                "permitted_action": tx_perm,
                "selected": idx == g.selection,
                "check_until_tick": tx.check_until if tx.state in ("CHECK", "RECONCILE") else 0,
            })
        flights = [
            {
                "payment_id": f.payment.id,
                "reference": f.payment.reference,
                "source": f.payment.source,
                "lane": f.lane.value,
                "start_tick": f.start,
                "due_tick": f.due,
                "via_backup": f.via_backup,
                "deadline_tick": f.payment.deadline,
            }
            for f in g.flights
        ]
        dlq_items = [
            {
                "id": item.payment.id,
                "reference": item.payment.reference,
                "source": item.payment.source,
                "reason": item.reason,
                "remaining_seconds": max(0, (item.expires - g.tick + TICKS - 1) // TICKS),
            }
            for item in g.dlq
        ]
        upgrades = []
        for i, (name, base, desc) in enumerate(UPGRADES):
            max_tier = 1 if i == 2 else 2
            tier = g.upgrades[i]
            cost = None if tier == max_tier else base * (tier + 1)
            upgrades.append({
                "index": i,
                "key": str(i + 1),
                "name": name,
                "desc": desc,
                "tier": tier,
                "max_tier": max_tier,
                "cost": cost,
                "can_afford": cost is not None and g.budget >= cost,
            })
        can_failover = bool(g.down_lane and g.failover_until <= g.tick and g.budget >= g.failover_cost)
        breaker_cd_sec = max(0, (g.breaker_cooldown_until - g.tick + TICKS - 1) // TICKS) if g.breaker_cooldown_until > g.tick else 0
        can_breaker = bool(
            not (g.breaker_lane and g.breaker_until > g.tick)
            and g.breaker_cooldown_until <= g.tick
            and (
                (g.down_lane and g._lane_down_active(g.down_lane) and g.failover_until <= g.tick)
                or g.has_event("lag")
                or g.has_event("timeout")
            )
        )
        sel_hint, sel_perm = selected_hint(selected)
        if not (g.down_lane and g._lane_down_active(g.down_lane)):
            failover_reason = "No failed gateway needs backup."
        elif g.failover_until > g.tick:
            failover_reason = f"Backup already active for {g.down_lane.value}."
        elif g.budget < g.failover_cost:
            failover_reason = f"Needs {g.failover_cost} CR ({g.failover_cost - g.budget} more)."
        else:
            failover_reason = f"Activate {'free ' if g.failover_cost == 0 else f'{g.failover_cost} CR '}backup for {g.down_lane.value}."

        if g.breaker_lane and g.breaker_until > g.tick:
            breaker_reason = f"Breaker isolating {g.breaker_lane.value}."
        elif breaker_cd_sec > 0:
            breaker_reason = f"Breaker cooling down ({breaker_cd_sec}s)."
        elif can_breaker:
            breaker_reason = "Free isolation for degraded lane; holds queued SLAs."
        else:
            breaker_reason = "No degraded lane needs a circuit breaker."

        if not g.dlq:
            dlq_reason = "Dead-letter queue is empty."
        elif len(g.queue) >= g.queue_limit:
            dlq_reason = "Queue full: clear a payment first."
        else:
            dlq_reason = f"Recover oldest of {len(g.dlq)} DLQ item(s)."

        if g.liquidity >= 90:
            rebalance_reason = "Settlement liquidity is healthy."
        elif g.budget < g.liquidity_rebalance_cost:
            rebalance_reason = f"Needs {g.liquidity_rebalance_cost} CR ({g.liquidity_rebalance_cost - g.budget} more)."
        else:
            rebalance_reason = f"Restore liquidity to 100% ({g.liquidity_rebalance_cost} CR)."

        route_reason = "Choose a route (1-4)." if (selected and selected.state == "NEW") else (
            "Queue clear. Waiting for payments." if selected is None else f"Selected payment is {selected.state}; {sel_perm}."
        )
        check_reason = (
            "Check UNKNOWN status." if (selected and selected.state == "UNKNOWN")
            else "Reconcile ledger MISMATCH." if (selected and selected.state == "MISMATCH")
            else "Requires an UNKNOWN or MISMATCH payment."
        )
        retry_reason = (
            "Retry confirmed unsettled payment." if (selected and selected.state == "RETRY")
            else "Status check must confirm NOT SETTLED first."
        )

        return {
            "run_id": self.run_id,
            "mode": g.mode,
            "mode_name": ui.NAMES[g.mode],
            "difficulty": g.difficulty,
            "stage": g.stage,
            "level": g.level,
            "seed": g.seed,
            "tick": g.tick,
            "ticks_per_second": TICKS,
            "remainder": round(g.remainder, 4),
            "elapsed_seconds": g.tick // TICKS,
            "remaining_ticks": g.remaining,
            "remaining_seconds": None if g.remaining is None else (g.remaining + TICKS - 1) // TICKS,
            "paused": self.paused,
            "boss_active": g.boss_active,
            "policy_strip": POLICY_STRIP,
            "selected_id": selected.id if selected else None,
            "selected_hint": sel_hint,
            "selected_action": sel_perm,
            "breaker_cooldown_seconds": breaker_cd_sec,
            "metrics": {
                "score": g.score,
                "combo": g.combo,
                "best_combo": g.best_combo,
                "accuracy": round(g.accuracy, 1),
                "availability": round(g.availability, 1),
                "health": g.health,
                "max_health": g.max_health,
                "budget": g.budget,
                "queue_len": len(g.queue),
                "queue_limit": g.queue_limit,
                "in_transit": g.in_transit,
                "avg_latency": round(g.avg_latency, 1),
                "approved": g.approved,
                "reviewed": g.reviewed,
                "rejected": g.rejected,
                "correct": g.correct,
                "wrong": g.wrong,
                "missed": g.missed,
                "failover_cost": g.failover_cost,
                "liquidity_rebalance_cost": g.liquidity_rebalance_cost,
            },
            "broker": {
                "status": g.broker_status,
                "utilization": g.broker_utilization,
                "consumer_lag": round(g.broker_consumer_lag, 1),
                "depth": len(g.queue) + len(g.flights),
                "capacity": g.queue_limit + 4,
                "dlq_count": len(g.dlq),
                "dlq_items": dlq_items,
            },
            "liquidity": {
                "value": g.liquidity,
                "max": g.max_liquidity,
                "status": g.liquidity_status,
                "rebalance_cost": g.liquidity_rebalance_cost,
            },
            "lanes": lanes,
            "incidents": g.active_incidents(),
            "queue": queue,
            "flights": flights,
            "objectives": g.objectives_status(),
            "message": {"text": g.message, "kind": g.message_type},
            "upgrades": upgrades,
            "audit_log": [
                {"time_seconds": round(t / TICKS, 1), "kind": kind, "message": msg}
                for t, kind, msg in g.log[:24]
            ],
            "controls": {
                "can_route": bool(selected and selected.state == "NEW"),
                "can_check": bool(selected and selected.state in ("UNKNOWN", "MISMATCH")),
                "can_retry": bool(selected and selected.state == "RETRY"),
                "can_failover": can_failover,
                "can_breaker": can_breaker,
                "can_dlq": bool(g.dlq and len(g.queue) < g.queue_limit),
                "can_rebalance": bool(g.liquidity < 90 and g.budget >= g.liquidity_rebalance_cost),
            },
            "control_reasons": {
                "route": route_reason,
                "check": check_reason,
                "retry": retry_reason,
                "failover": failover_reason,
                "breaker": breaker_reason,
                "dlq": dlq_reason,
                "rebalance": rebalance_reason,
            },
        }

    def _view_payload(self):
        state = self.state
        if state == "menu":
            return {
                "mode": self.mode,
                "difficulty": self.diff,
                "effective_difficulty": "normal" if self.mode == "daily" else self.diff,
                "stage": self.stage,
                "career_unlocked": self.profile["career_unlocked"],
                "career_completed": list(self.profile["career_completed"]),
                "day": self.day,
                "daily_best": self.profile["daily"].get(self.day, 0),
                "theme": self.theme,
                "themes": list(ui.THEMES),
                "modes": [
                    {"key": str(i + 1), "id": m, "name": ui.NAMES[m], "desc": ui.DESCS[m], "selected": m == self.mode}
                    for i, m in enumerate(MODES)
                ],
                "missions": [
                    {
                        "stage": idx,
                        "name": name,
                        "desc": desc,
                        "objective": MISSION_OBJECTIVES[idx]["summary"],
                        "unlocked": idx <= self.profile["career_unlocked"],
                        "completed": idx in self.profile["career_completed"],
                        "selected": idx == self.stage,
                    }
                    for name, desc, idx in MISSIONS
                ],
                "achievements_unlocked": len(self.profile["achievements"]),
                "achievements_total": len(ACHIEVEMENTS),
                "runs": self.profile["stats"]["runs"],
                "history_count": len(self.profile.get("history", [])),
                "persistence_enabled": self.persistence_enabled,
                "tutorial_v1_seen": bool(self.profile.get("tutorial_v1_seen", False)),
            }
        if state == "tutorial" and self.tutorial is not None:
            return self.tutorial.snapshot()
        if state in ("game", "shop", "audit", "gamehelp"):
            return self._game_snapshot()
        if state == "results":
            g = self.g
            title = "SHIFT COMPLETE" if g.won else "SHIFT ENDED / INTEGRITY LOST" if g.health == 0 else "RUN ENDED"
            table_rows = [
                ("Score", f"{g.score:,}", "Accuracy", f"{g.accuracy:.1f}%"),
                ("Best combo", f"x{g.best_combo}", "Time", f"{g.time:.1f}s"),
                ("Stage", str(g.level), "Integrity left", str(g.health)),
                ("Approved", str(g.approved), "Correct", str(g.correct)),
                ("Review", str(g.reviewed), "Wrong", str(g.wrong)),
                ("Rejected", str(g.rejected), "Missed", str(g.missed)),
                ("Unresolved", str(len(g.queue) + g.in_transit), "Processed value", f"{g.completed_value/100:,.2f} CR"),
                ("Incidents resolved", str(g.recovered), "Checks", str(g.checked)),
                ("Failovers", str(g.failovers), "Retries", str(g.retries)),
                ("Upgrades", str(sum(g.upgrades)), "Seed", str(g.seed)),
            ]
            return {
                "title": title,
                "won": g.won,
                "health": g.health,
                "mode": g.mode,
                "mode_name": ui.NAMES[g.mode],
                "difficulty": g.difficulty,
                "stage": g.stage,
                "level": g.level,
                "seed": g.seed,
                "score": g.score,
                "accuracy": round(g.accuracy, 1),
                "best_combo": g.best_combo,
                "incidents_resolved": g.recovered,
                "incidents_total": g.incidents,
                "abandoned": self.last_abandoned,
                "personal_best": self.last_personal_best,
                "is_new_best": self.last_is_new_best,
                "save_status": self.save_status,
                "table_rows": table_rows,
                "report": g.shift_report(),
                "new_achievements": [
                    {"id": k, "title": ACHIEVEMENTS[k][0], "desc": ACHIEVEMENTS[k][1]}
                    for k in self.new
                ],
            }
        if state == "achievements":
            progress = achievement_progress(self.profile)
            return {
                "items": [
                    {
                        "id": k,
                        "title": title,
                        "desc": desc,
                        "unlocked": k in self.profile["achievements"],
                        "progress": progress[k],
                    }
                    for k, (title, desc) in ACHIEVEMENTS.items()
                ],
                "persistence_enabled": self.persistence_enabled,
                "runs": self.profile["stats"]["runs"],
                "correct": self.profile["stats"]["correct"],
            }
        if state == "records":
            keys = sorted(self.profile["best"], key=lambda k: self.profile["best"][k], reverse=True)
            history = [
                {
                    **item,
                    "mode_name": ui.NAMES.get(item["mode"], item["mode"]),
                }
                for item in self.profile.get("history", [])
            ]
            return {
                "rows": [
                    {"key": k, "label": k.replace(":", " / ").upper(), "score": self.profile["best"][k]}
                    for k in keys[:15]
                ],
                "history": history,
                "persistence_enabled": self.persistence_enabled,
                "career_completed": len(self.profile["career_completed"]),
                "career_unlocked": self.profile["career_unlocked"],
            }
        return {"return_to": "menu"}

    def frame(self):
        """Versioned JSON wire format: structured game state/events plus ASCII terminal lines."""
        state, theme, g = self.state, self.theme, self.g
        if state == "menu":
            self.day = utc_day()
            lines = ui.menu(self.mode, self.diff, self.stage, self.profile, self.day, theme, True)
            lines = [line.replace("[Q] Quit", "") for line in lines]
            actions = [(str(i+1), ui.NAMES[m], m == self.mode) for i,m in enumerate(MODES)]
            actions += [("enter","Start shift",False),("g","Learn to play",False),("d","Difficulty",False),
                        ("j","Next mission",False),("k","Previous mission",False),
                        ("t","Theme",False),("h","Guide",False),("a","Achievements",False),
                        ("l","Records",False)]
        elif state == "tutorial":
            snap = self.tutorial.snapshot()
            lines = ui.tutorial_screen(snap, theme, True)
            if snap["finished"]:
                actions = [("enter", "Start Arcade", False), ("m", "Main menu", False)]
            elif snap["step_complete"]:
                actions = [("enter", "Next step", False), ("escape", "Skip", False)]
            else:
                actions = [("1", "Instant", False), ("2", "Standard", False), ("3", "Review", False), ("4", "Reject", False)]
                if snap["requires_backup"]:
                    actions.append(("f", "Backup (35 CR)", False))
                actions.append(("escape", "Skip", False))
        elif state == "game":
            lines = ui.game_screen(g, self.paused, theme, True, rows=32)
            actions = [("up","↑ Select",False),("down","↓ Select",False),
                       ("1","Instant",False),("2","Standard",False),("3","Review",False),
                       ("4","Reject",False),("c","Check",False),("r","Retry",False),
                       ("f","Backup",False),("b","Breaker",False),("e","DLQ",False),
                       ("v","Liquidity",False),("u","Shop",False),("a","Audit",False),
                       ("p","Resume" if self.paused else "Pause",False),("?","Help",False),
                       ("q","End shift",False)]
            if g.mode == "survival":
                actions.append(("x","Finish & score",False))
        elif state == "shop":
            lines = ui.upgrades(g, theme, True)
            actions = [(str(i+1), name, False) for i,(name,_,_) in enumerate(UPGRADES)]
            actions.append(("enter","Return to shift",False))
        elif state == "results":
            lines = ui.results(g, self.new, self.save_status, theme, True)
            lines = [line.replace("[Q] Exit", "[Q] Main menu") for line in lines]
            actions = [("r","Replay seed",False),("enter","Main menu",False)]
        else:
            if state == "audit":
                lines = ui.audit(g, theme, True)
            elif state in ("help","gamehelp"):
                lines = ui.help_screen(theme, True, in_shift=(state == "gamehelp"))
            elif state == "achievements":
                lines = ui.achievements(self.profile, theme, True)
            else:
                lines = ui.records(self.profile, theme, True)
            actions = [("enter","Return to shift" if state in ("audit","gamehelp") else "Main menu",False)]
            if state == "help":
                actions.append(("g", "Learn to play", False))
        scope = "THIS BROWSER" if self.persistence_enabled else "SESSION ONLY"
        profile_label = "LOCAL BROWSER" if self.persistence_enabled else "BROWSER SESSION"
        lines = [line.replace("LOCAL PROFILE", profile_label).replace("LOCAL ONLY", scope) for line in lines]
        return json.dumps({
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "state": state,
            "theme": theme,
            "paused": self.paused,
            "persistence_enabled": self.persistence_enabled,
            "profile_revision": self.profile_revision,
            "lines": lines,
            "actions": actions,
            "view": self._view_payload(),
            "events": self._drain_events(),
        })
