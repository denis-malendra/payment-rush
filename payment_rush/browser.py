"""Nonblocking, in-memory browser adapter for the Python game engine and UI."""
from datetime import datetime, timezone
import json
from .demo import DEFAULT_DEMO_SEED, DemoSession
from .engine import (
    DIFFICULTIES,
    LANES,
    MENU_ENTRIES,
    MISSIONS,
    MISSION_OBJECTIVES,
    MODES,
    POLICY_STRIP,
    TICKS,
    UPGRADES,
    selected_hint,
)
from .__main__ import ROUTES, make_game
from .payment_details import (
    RULESETS,
    RULESET_LABELS,
    build_audit_payments,
    build_payment_detail,
    disabled_action_reason,
    format_payment_id,
    permitted_actions_for,
    status_label_for,
)
from .performance import METRIC_NOTES, summarize_performance, validate_performance_profile
from .storage import (
    ACHIEVEMENTS,
    LEGACY_ACHIEVEMENTS,
    achievement_progress,
    best_record_key,
    decode_profile,
    fresh,
    is_legacy_mode,
    is_legacy_record_key,
    record_run,
    validate_profile,
)
from .tutorial import OperationsPracticeSession, TrainingSession, TutorialSession
from . import ui

SCHEMA_VERSION = 2
_MENU_BY_KEY = {entry["key"]: entry for entry in MENU_ENTRIES}


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


class BrowserSession:
    """One tab's session; no disk writes, OS terminal calls or network access."""
    def __init__(self):
        self.profile = fresh()
        self.menu_entry = "arcade"
        self.mode, self.diff, self.stage = "arcade", "normal", 1
        self.ruleset = "standard"
        self.theme, self.state = "classic", "menu"
        self.day = utc_day()
        self.session_day = self.day
        self.g = None
        self.demo_session = None
        self.tutorial = None
        self.ops_practice = None
        self.training = None
        self.ops_practice_seen_session = False
        self.paused = False
        self.new = []
        self.save_status = ""
        self.persistence_enabled = False
        self.storage_status = None
        self.profile_revision = 0
        self._theme_changed = False
        self.run_id = 0
        self.opened_id = None
        self.detail_scroll = ui.DetailScrollState()
        self.audit_tab = "log"
        self.audit_selection = 0
        self.audit_opened_id = None
        self.audit_detail_scroll = ui.DetailScrollState()
        self.ascii_cols = ui.MIN_COLS
        self.ascii_rows = ui.MIN_ROWS
        self.last_abandoned = False
        self.debrief_page = 1
        self.performance_page = None
        self.last_personal_best = None
        self.last_is_new_best = False
        self._demo_return_focus = False
        self._event_cursor = 0
        self._session_events = []

    @property
    def shift_token(self):
        return f"run-{self.run_id}"

    @property
    def effective_ruleset(self):
        if self.state == "demo" and self.demo_session is not None:
            return self.demo_session.active_game.ruleset
        if self.g is not None and self.state in ("game", "shop", "audit", "gamehelp", "results", "debrief"):
            return self.g.ruleset
        return self.ruleset if self.mode == "arcade" else "standard"

    def set_persistence(self, enabled):
        """Inform session whether browser localStorage saving is enabled."""
        self.persistence_enabled = bool(enabled)

    def set_storage_status(self, status):
        """Display the storage outcome reported by the browser."""
        self.storage_status = status

    def _result_save_status(self):
        if self.storage_status and self.g.mode != "sandbox" and not self.last_abandoned:
            return self.storage_status
        return self.save_status

    def set_ascii_viewport(self, cols, rows):
        """Presentation-only ASCII viewport size (integer columns and rows). Never alters simulation."""
        try:
            c = max(ui.MIN_COLS, min(400, int(cols)))
            r = max(ui.MIN_ROWS, min(200, int(rows)))
        except (TypeError, ValueError):
            return False
        self.ascii_cols = c
        self.ascii_rows = r
        return True

    def export_profile(self, preserve_history=False):
        """Return validated profile JSON, optionally keeping unknown metrics absent."""
        validator = validate_performance_profile if preserve_history else validate_profile
        return json.dumps(validator(self.profile))

    def import_profile(self, raw_json, merge_session=False):
        """Load and sanitize profile/history JSON persisted in the user's browser."""
        try:
            data = decode_profile(raw_json) if isinstance(raw_json, str) else raw_json
        except (TypeError, ValueError):
            return False
        if not isinstance(data, dict):
            return False
        # Persisted JSON can retain missing metrics. Python mapping callers
        # continue to receive the normalized profile fields.
        saved = validate_performance_profile(data) if isinstance(raw_json, str) else validate_profile(data)
        if merge_session:
            current = self.profile
            for key, score in current["best"].items():
                saved["best"][key] = max(score, saved["best"].get(key, 0))
            for key in ("career_completed", "achievements"):
                saved[key] = list(set(saved[key]) | set(current[key]))
            saved["career_unlocked"] = max(saved["career_unlocked"], current["career_unlocked"])
            for key, value in current["stats"].items():
                if key == "best_incidents_won":
                    saved["stats"][key] = max(saved["stats"][key], value)
                else:
                    saved["stats"][key] += value
            saved["history"] = current["history"] + saved["history"]
            for key in ("tutorial_v1_seen", "operations_practice_seen"):
                if current.get(key):
                    saved[key] = True
            if self._theme_changed:
                saved["theme"] = current["theme"]
            saved = validate_performance_profile(saved)
        self.profile = saved
        self.theme = self.profile["theme"]
        self.stage = max(1, min(min(8, self.profile["career_unlocked"]), self.stage))
        return True

    def clear_profile(self):
        """Clear saved profile, personal bests, career progress and run history."""
        self.profile = fresh()
        self._theme_changed = False
        self.theme = self.profile["theme"]
        self.stage = 1
        self.ops_practice_seen_session = False
        self.profile_revision += 1
        return True

    def set_ruleset(self, ruleset):
        """Choose Standard play or Operations on the menu (Operations applies to Arcade)."""
        if self.state != "menu" or self.menu_entry == "demo" or ruleset not in RULESETS:
            return False
        if ruleset == "operations" and self.mode != "arcade":
            self.menu_entry = "arcade"
            self.mode = "arcade"
        self.ruleset = ruleset
        return True

    def select_career_mission(self, delta):
        """Step Career mission selection (K = -1, J = +1), select Career, never start."""
        if self.state != "menu":
            return False
        try:
            step = int(delta)
        except (TypeError, ValueError):
            return False
        self.menu_entry = "career"
        self.mode = "career"
        cap = min(8, self.profile["career_unlocked"])
        self.stage = max(1, min(cap, self.stage + step))
        return True

    def start_demo(self, seed=DEFAULT_DEMO_SEED, fault_step=None):
        """Launch a fresh disposable 90-second Watch Demo without touching player profile."""
        if self.demo_session is not None:
            self.demo_session.dispose()
        self.demo_session = DemoSession(seed=seed, fault_step=fault_step)
        self.g = None
        self.tutorial = None
        self.ops_practice = None
        self.paused = False
        self.opened_id = None
        self.detail_scroll.reset()
        self.audit_opened_id = None
        self.audit_detail_scroll.reset()
        self._demo_return_focus = False
        self._event_cursor = 0
        self._session_events = []
        self.run_id += 1
        self.state = "demo"
        return True

    def pause_demo(self, reason="hidden"):
        """Pause an active Watch Demo (e.g. on hidden browser tab)."""
        if self.state == "demo" and self.demo_session is not None:
            return self.demo_session.pause(reason=reason)
        return False

    def _dispose_demo(self):
        if self.demo_session is not None:
            self.demo_session.dispose()
            self.demo_session = None

    def exit_demo_to_menu(self):
        """Dispose Watch Demo and return to menu preserving pre-demo config and focusing Watch Demo."""
        self._dispose_demo()
        self.g = None
        self.paused = False
        self.menu_entry = "demo"
        self._demo_return_focus = True
        self.state = "menu"
        return True

    def _push_session_event(self, kind, **data):
        entry = {"seq": f"s-{len(self._session_events)+1}-{self.g.tick if self.g else 0}", "kind": kind}
        entry.update(data)
        self._session_events.append(entry)

    def start(self, replay=False):
        self._dispose_demo()
        self._demo_return_focus = False
        if replay:
            g = self.g
            self.g = make_game(g.mode, g.difficulty, g.stage, g.seed, {}, self.session_day, ruleset=g.ruleset)
        else:
            self.day = self.session_day = utc_day()
            chosen_ruleset = self.ruleset if self.mode == "arcade" else "standard"
            self.stage = max(1, min(min(8, self.profile["career_unlocked"]), self.stage))
            self.g = make_game(self.mode, self.diff, self.stage, None, {}, self.session_day, ruleset=chosen_ruleset)
        self.tutorial = None
        self.ops_practice = None
        self.paused, self.state = False, "game"
        self.run_id += 1
        self.opened_id = None
        self.detail_scroll.reset()
        self.audit_tab = "log"
        self.audit_selection = 0
        self.audit_opened_id = None
        self.audit_detail_scroll.reset()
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
        self.ops_practice = None
        self.state = "tutorial"
        return True

    def start_operations_practice(self):
        """Launch the isolated Operations investigation practice exercise."""
        if self.state not in ("menu", "help"):
            return False
        self.ops_practice = OperationsPracticeSession()
        self.tutorial = None
        self.state = "ops_practice"
        return True

    def finish(self, abandoned=False):
        self.new = []
        self.opened_id = None
        self.detail_scroll.reset()
        self.audit_opened_id = None
        self.audit_detail_scroll.reset()
        if self.g is not None:
            self.g.record_store.set_pinned(None, self.g._live_record_ids())
        self.last_abandoned = bool(abandoned)
        prev_unlocked = self.profile["career_unlocked"]
        record_key = best_record_key(self.g.mode, self.g.difficulty, self.g.stage, self.g.ruleset)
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
        # Dispatch Demo before game completion and recording.
        if self.state == "demo" and self.demo_session is not None:
            self.demo_session.advance(max(0.0, min(float(dt), 0.25)))
            return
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

    def open_payment(self, payment_id):
        """Open a payment record by ID without pausing, routing, or drawing randomness."""
        if self.g is None:
            return False
        try:
            target_id = int(payment_id)
        except (TypeError, ValueError):
            return False
        rec = self.g.get_record(target_id)
        if rec is None:
            return False
        if self.state == "audit":
            self.audit_tab = "payments"
            self.audit_opened_id = target_id
            self.audit_detail_scroll.reset()
            return True
        if self.state != "game" or self.g.over:
            return False
        self.opened_id = target_id
        self.detail_scroll.reset()
        self.g.record_store.set_pinned(target_id, self.g._live_record_ids())
        for i, p in enumerate(self.g.queue):
            if p.id == target_id:
                self.g.selection = i
                break
        return True

    def close_payment(self):
        """Close the currently opened payment detail (or read-only audit detail)."""
        if self.state == "audit" and self.audit_opened_id is not None:
            self.audit_opened_id = None
            self.audit_detail_scroll.reset()
            return True
        if self.opened_id is not None:
            self.opened_id = None
            self.detail_scroll.reset()
            if self.g is not None:
                self.g.record_store.set_pinned(None, self.g._live_record_ids())
            return True
        return False

    def set_audit_tab(self, tab):
        """Switch Audit overlay between global log and current-shift payments list."""
        if self.state != "audit":
            return False
        self.audit_tab = "payments" if str(tab).lower() == "payments" else "log"
        self.audit_opened_id = None
        self.audit_detail_scroll.reset()
        self.audit_selection = 0
        return True

    def _current_record_state(self, target_id):
        for p in self.g.queue:
            if p.id == target_id:
                return p.state, True
        for f in self.g.flights:
            if f.payment.id == target_id:
                return "FLIGHT", False
        for item in self.g.dlq:
            if item.payment.id == target_id:
                return "DLQ", False
        rec = self.g.record_store.get(target_id)
        return (rec.closed_kind or "expired") if rec else "expired", False

    def act_on_payment(self, key, expected_id=None, expected_shift=None, expected_revision=None):
        """Execute a payment-targeted action with shift, identity, revision, and state validation."""
        key = str(key).lower()
        if key not in ("1", "2", "3", "4", "c", "r"):
            return False
        # Audit and non-game screens strictly reject all payment actions.
        if self.state != "game" or self.paused or self.g is None or self.g.over:
            if expected_shift is not None and str(expected_shift) != self.shift_token:
                self._push_session_event(
                    "payment_changed",
                    message="Payment changed. Check its current status.",
                )
            return False

        if expected_shift is not None and str(expected_shift) != self.shift_token:
            self._push_session_event(
                "payment_changed",
                message="Payment changed. Check its current status.",
            )
            return False

        # Operations requires an opened payment for 1-4, C and R.
        if self.g.ruleset == "operations" and self.opened_id is None:
            self.g.notify("Open a payment with Enter first", "warn")
            self._push_session_event("action_blocked", message="Open a payment with Enter first")
            return False

        detailed_call = (
            self.opened_id is not None
            or expected_shift is not None
            or expected_revision is not None
        )
        if not detailed_call:
            # Closed-view Standard shortcut with optional expected_id race guard.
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

        # Detailed command boundary validation: validate open identity, revision, membership & legal state.
        if expected_id is not None:
            try:
                target_id = int(expected_id)
            except (TypeError, ValueError):
                return False
        else:
            target_id = self.opened_id

        if target_id is None or (self.opened_id is not None and target_id != self.opened_id):
            self._push_session_event(
                "payment_changed",
                message="Payment changed. Check its current status.",
            )
            return False

        rec = self.g.get_record(target_id)
        if rec is None:
            self._push_session_event(
                "payment_changed",
                message="Payment changed. Check its current status.",
            )
            return False

        if expected_revision is not None:
            try:
                exp_rev = int(expected_revision)
            except (TypeError, ValueError):
                return False
            if rec.revision != exp_rev:
                self._push_session_event(
                    "payment_changed",
                    message="Payment changed. Check its current status.",
                )
                return False

        # Locate exact payment in live queue without ever falling back to another selection.
        q_idx = None
        tx = None
        for i, item in enumerate(self.g.queue):
            if item.id == target_id:
                q_idx = i
                tx = item
                break

        if tx is None:
            cur_state, _ = self._current_record_state(target_id)
            reason = disabled_action_reason(key, cur_state, in_queue=False, read_only=True)
            self.g.notify(reason, "warn")
            self._push_session_event("action_blocked", message=reason)
            return False

        legal = permitted_actions_for(tx.state, in_queue=True, read_only=False, game_over=self.g.over)
        if key not in legal:
            reason = disabled_action_reason(key, tx.state, in_queue=True, read_only=False)
            self.g.notify(reason, "warn")
            self._push_session_event("action_blocked", message=reason)
            return False

        self.g.selection = q_idx
        if key in ROUTES:
            acted = self.g.route(ROUTES[key])
        elif key == "c":
            acted = self.g.check()
        else:
            acted = self.g.retry()
        if self.g.over:
            self.finish()
        return acted

    def key(self, key):
        key = str(key).lower()
        enter = key in ("enter", "\r", "\n")
        back = key in ("escape", "\x1b", "q")
        if self.state == "demo":
            if self.demo_session is None:
                self.exit_demo_to_menu()
                return
            intent = self.demo_session.handle_key(key)
            if intent == "restart":
                self.start_demo(seed=self.demo_session.seed)
            elif intent == "play_arcade":
                self._dispose_demo()
                self.menu_entry = "arcade"
                self.mode = "arcade"
                self.start(replay=False)
            elif intent == "start_career":
                self._dispose_demo()
                self.menu_entry = "career"
                self.mode = "career"
                self.start(replay=False)
            elif intent == "menu":
                self.exit_demo_to_menu()
            return
        if self.state == "menu":
            self._demo_return_focus = False
            if key in _MENU_BY_KEY:
                entry = _MENU_BY_KEY[key]
                self.menu_entry = entry["id"]
                if entry["kind"] == "play":
                    self.mode = entry["id"]
            elif key in ("5", "6"):
                return
            elif key == "o":
                if self.menu_entry == "demo":
                    return
                if self.mode == "arcade":
                    self.ruleset = "operations" if self.ruleset == "standard" else "standard"
                else:
                    self.menu_entry = "arcade"
                    self.mode = "arcade"
                    self.ruleset = "operations"
            elif key == "d":
                if self.menu_entry == "demo":
                    return
                opts = list(DIFFICULTIES)
                self.diff = opts[(opts.index(self.diff)+1) % len(opts)]
            elif key == "j":
                cap = min(8, self.profile["career_unlocked"])
                self.stage = min(cap, self.stage + 1)
            elif key == "k":
                self.stage = max(1, self.stage - 1)
            elif key == "t":
                self.theme = ui.THEMES[(ui.THEMES.index(self.theme)+1) % len(ui.THEMES)]
                self.profile["theme"] = self.theme
                self._theme_changed = True
                self.profile_revision += 1
            elif key == "g":
                self.start_tutorial()
            elif key == "i":
                self.start_operations_practice()
            elif key == "n":
                self.training = TrainingSession()
                self.state = "training"
            elif key in ("h", "a", "l"):
                self.state = {"h":"help", "a":"achievements", "l":"records"}[key]
                if key == "l":
                    self.performance_page = None
            elif enter or key == " ":
                if self.menu_entry == "demo":
                    self.start_demo()
                else:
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
                        self.menu_entry = "arcade"
                        self.mode = "arcade"
                        self.ruleset = "standard"
                        self.start(replay=False)
                    else:
                        self.state = "menu"
        elif self.state == "ops_practice":
            if self.ops_practice is None:
                self.state = "menu"
            else:
                outcome = self.ops_practice.handle_key(key)
                if outcome in ("skip", "menu", "start_operations"):
                    self.ops_practice_seen_session = True
                    if self.persistence_enabled:
                        self.profile["operations_practice_seen"] = True
                        self.profile_revision += 1
                    self.ops_practice = None
                    if outcome == "start_operations":
                        self.menu_entry = "arcade"
                        self.mode = "arcade"
                        self.ruleset = "operations"
                        self.start(replay=False)
                    else:
                        self.state = "menu"
        elif self.state == "training":
            if self.training.handle_key(key) == "menu":
                self.training = None
                self.state = "menu"
        elif self.state == "help":
            if key == "g":
                self.start_tutorial()
            elif key == "i":
                self.start_operations_practice()
            elif key == "n":
                self.training = TrainingSession()
                self.state = "training"
            elif enter or back:
                self.state = "menu"
        elif self.state in ("achievements", "records"):
            if enter or back:
                self.state = "menu"
            elif self.state == "records":
                if key == "p":
                    self.performance_page = 0 if self.performance_page is None else None
                elif self.performance_page is not None and key in ("up", "down"):
                    summary = summarize_performance(self.profile["history"])
                    step = -1 if key == "up" else 1
                    self.performance_page = max(0, min(ui.performance_last_page(summary), self.performance_page + step))
        elif self.state == "game":
            if key == "q":
                self.g.ended = True
                self.finish(abandoned=True)
            elif key == "p":
                self.paused = not self.paused
            elif key in ("u", "a", "?"):
                if key == "a":
                    self.audit_tab = "log"
                    self.audit_selection = 0
                    self.audit_opened_id = None
                    self.audit_detail_scroll.reset()
                self.state = {"u":"shop", "a":"audit", "?":"gamehelp"}[key]
            elif key in ("escape", "\x1b"):
                self.close_payment()
            elif self.opened_id is not None and key == "left":
                self.detail_scroll.move(-1)
            elif self.opened_id is not None and key == "right":
                self.detail_scroll.move(1)
            elif self.opened_id is not None and key == ".":
                self.detail_scroll.toggle_overflow()
            elif not self.paused:
                if self.opened_id is not None:
                    if key in ("up", "w", "down", "s"):
                        # Adjacent queued payment without wrapping; records outside queue require Escape first.
                        q_ids = [p.id for p in self.g.queue]
                        if self.opened_id in q_ids:
                            idx = q_ids.index(self.opened_id)
                            delta = -1 if key in ("up", "w") else 1
                            new_idx = max(0, min(len(q_ids) - 1, idx + delta))
                            if new_idx != idx:
                                self.open_payment(q_ids[new_idx])
                    elif key in ("1", "2", "3", "4", "c", "r"):
                        self.act_on_payment(key, expected_id=self.opened_id)
                    elif key == "f":
                        self.g.failover()
                    elif key == "b":
                        self.g.trip_breaker()
                    elif key == "e":
                        self.g.recover_dlq()
                    elif key == "v":
                        self.g.rebalance_liquidity()
                else:
                    if enter:
                        if self.g.selected is not None:
                            self.open_payment(self.g.selected.id)
                    elif key in ("up", "w"):
                        self.g.move(-1)
                    elif key in ("down", "s"):
                        self.g.move(1)
                    elif key in ("1", "2", "3", "4", "c", "r"):
                        if self.g.ruleset == "operations":
                            self.g.notify("Open a payment with Enter first", "warn")
                            self._push_session_event("action_blocked", message="Open a payment with Enter first")
                        elif key in ROUTES:
                            self.g.route(ROUTES[key])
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
        elif self.state == "audit":
            if self.audit_opened_id is not None:
                if key in ("escape", "\x1b", "backspace"):
                    self.audit_opened_id = None
                    self.audit_detail_scroll.reset()
                elif key == "left":
                    self.audit_detail_scroll.move(-1)
                elif key == "right":
                    self.audit_detail_scroll.move(1)
                elif key == ".":
                    self.audit_detail_scroll.toggle_overflow()
                elif key in ("a", "q"):
                    self.audit_opened_id = None
                    self.audit_detail_scroll.reset()
                    self.state = "game"
            else:
                if key in ("tab", "left", "right"):
                    self.set_audit_tab("payments" if self.audit_tab == "log" else "log")
                elif self.audit_tab == "payments":
                    items = build_audit_payments(self.g)
                    if key in ("up", "w"):
                        self.audit_selection = max(0, self.audit_selection - 1)
                    elif key in ("down", "s"):
                        self.audit_selection = min(max(0, len(items) - 1), self.audit_selection + 1)
                    elif enter:
                        if items and 0 <= self.audit_selection < len(items):
                            self.open_payment(items[self.audit_selection]["id"])
                    elif back or key == "a":
                        self.state = "game"
                elif enter or back or key == "a":
                    self.state = "game"
        elif self.state == "gamehelp":
            if enter or back or key == "?":
                self.state = "game"
        elif self.state == "results":
            if key == "d" and self.g.debrief_available and not self.last_abandoned:
                self.debrief_page = 1
                self.state = "debrief"
            elif key == "r":
                self.start(replay=True)
            elif enter or back:
                if self.g.mode == "career" and self.g.won:
                    self.stage = min(self.profile["career_unlocked"], self.g.stage+1)
                self.state = "menu"
        elif self.state == "debrief":
            if back:
                self.state = "results"
            elif key in ("up", "down"):
                delta = -1 if key == "up" else 1
                self.debrief_page = ui.debrief_view(self.g.debrief(), self.debrief_page + delta)["page"]

    def _drain_events(self):
        out = []
        src_game = self.demo_session.active_game if (self.state == "demo" and self.demo_session is not None) else self.g
        if src_game is not None:
            # When demo switches between main_game and ops_game, reset cursor safely if needed
            if src_game.events and self._event_cursor > src_game.events[-1]["seq"]:
                self._event_cursor = 0
            for ev in src_game.events:
                if ev["seq"] > self._event_cursor:
                    out.append(ev)
                    self._event_cursor = ev["seq"]
        if self._session_events:
            out.extend(self._session_events)
            self._session_events = []
        return out

    def _game_snapshot(self, game_override=None, opened_override=None, read_only_demo=False):
        g = game_override if game_override is not None else self.g
        if g is None:
            return None
        opened_id = opened_override if read_only_demo else self.opened_id
        selected = g.selected
        is_ops = g.ruleset == "operations"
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
        # Never expose hidden outcome_settled, flight.unknown, or computed routes.
        # In Operations, suppress routing flags/answer hints from queue items.
        queue = []
        for idx, tx in enumerate(g.queue):
            rec = g._ensure_record(tx)
            dl = g.payment_deadline(tx, cells=6)
            is_exception = tx.state in ("UNKNOWN", "MISMATCH", "CHECK", "RECONCILE", "RETRY")
            is_critical_sla = dl["remaining_ticks"] <= 30 and not dl["held"]
            attention = bool(is_exception or tx.from_dlq or is_critical_sla)
            attention_label = (
                "Exception" if is_exception
                else "Recovered" if tx.from_dlq
                else "Deadline" if is_critical_sla
                else None
            )
            status_lbl = status_label_for(
                tx.state,
                lane=tx.route_used.value if tx.route_used else rec.last_lane,
                from_dlq=tx.from_dlq,
            )
            if is_ops:
                tx_hint = "Open to inspect" if tx.state == "NEW" else status_lbl
                tx_perm = "Enter"
            else:
                tx_hint, tx_perm = selected_hint(tx)
            row = {
                "id": tx.id,
                "display_id": format_payment_id(tx.id),
                "revision": rec.revision,
                "reference": tx.reference,
                "source": tx.source,
                "cents": tx.cents,
                "urgent": None if is_ops else tx.urgent,
                "risk": None if is_ops else tx.risk,
                "duplicate": None if is_ops else tx.duplicate,
                "state": tx.state,
                "status": status_lbl,
                "attention": attention,
                "attention_label": attention_label,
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
                "opened": tx.id == opened_id,
                "check_until_tick": tx.check_until if tx.state in ("CHECK", "RECONCILE") else 0,
            }
            queue.append(row)

        detail = build_payment_detail(g, opened_id, self.shift_token, read_only=read_only_demo)
        audit_payments = build_audit_payments(g) if self.state == "audit" else []
        audit_detail = (
            build_payment_detail(g, self.audit_opened_id, self.shift_token, read_only=True)
            if self.state == "audit" and self.audit_opened_id is not None
            else None
        )

        # Carry the held state of the same queue row used for the detail-sheet SLA.
        other_deadline = min(
            (q for q in queue if q["id"] != opened_id),
            key=lambda q: q["remaining_ticks"],
            default=None,
        )

        flights = [
            {
                "payment_id": f.payment.id,
                "display_id": format_payment_id(f.payment.id),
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
                "display_id": format_payment_id(item.payment.id),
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
        recovery_options = g.recovery_options()
        breaker_cd_sec = max(0, (g.breaker_cooldown_until - g.tick + TICKS - 1) // TICKS)
        if is_ops:
            if selected is None:
                sel_hint, sel_perm = "Waiting for payments", "None"
            else:
                sel_hint = "Open a payment with Enter first" if opened_id is None else detail["status"]
                sel_perm = "Enter" if opened_id is None else (", ".join(a.upper() for a in detail["actions"]) or "Read-only")
        else:
            sel_hint, sel_perm = selected_hint(selected)

        if detail is not None:
            can_route = "1" in detail["actions"]
            can_check = "c" in detail["actions"]
            can_retry = "r" in detail["actions"]
            route_reason = (
                f"Route {detail['display_id']} (1-4)."
                if can_route
                else disabled_action_reason("1", detail["state"], detail["in_queue"], detail["read_only"])
            )
            check_reason = (
                f"Check {detail['display_id']} settlement status."
                if can_check
                else disabled_action_reason("c", detail["state"], detail["in_queue"], detail["read_only"])
            )
            retry_reason = (
                f"Retry {detail['display_id']} on {detail['lane'] or 'original lane'}."
                if can_retry
                else disabled_action_reason("r", detail["state"], detail["in_queue"], detail["read_only"])
            )
        elif is_ops:
            can_route = False
            can_check = False
            can_retry = False
            route_reason = "Open a payment with Enter first."
            check_reason = "Open a payment with Enter first."
            retry_reason = "Open a payment with Enter first."
        else:
            can_route = bool(selected and selected.state == "NEW")
            can_check = bool(selected and selected.state in ("UNKNOWN", "MISMATCH"))
            can_retry = bool(selected and selected.state == "RETRY")
            route_reason = "Choose a route (1-4)." if can_route else (
                "Queue clear. Waiting for payments." if selected is None else f"Selected payment is {selected.state}; {sel_perm}."
            )
            check_reason = (
                "Check UNKNOWN status." if (selected and selected.state == "UNKNOWN")
                else "Reconcile ledger MISMATCH." if (selected and selected.state == "MISMATCH")
                else "Requires an UNKNOWN or MISMATCH payment."
            )
            retry_reason = (
                "Retry confirmed unsettled payment." if can_retry
                else "Check settlement before retrying." if (selected and selected.state in ("UNKNOWN", "MISMATCH"))
                else "Check in progress." if (selected and selected.state in ("CHECK", "RECONCILE"))
                else "Status check must confirm NOT SETTLED first."
            )

        return {
            "run_id": self.run_id,
            "shift": self.shift_token,
            "ruleset": g.ruleset,
            "ruleset_label": RULESET_LABELS[g.ruleset],
            "mode": "demo" if read_only_demo else g.mode,
            "mode_name": "Watch Demo" if read_only_demo else ui.NAMES[g.mode],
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
            "paused": (self.demo_session.is_paused if read_only_demo and self.demo_session else self.paused),
            "boss_active": g.boss_active,
            "policy_strip": POLICY_STRIP,
            "selected_id": selected.id if selected else None,
            "opened_id": opened_id,
            "detail": detail,
            "shortest_other_sla": other_deadline["remaining_seconds"] if other_deadline else None,
            "shortest_other_sla_held": bool(other_deadline and other_deadline["deadline_held"]),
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
            "boss_active": g.boss_active,
            "recovery_options": recovery_options,
            "queue": queue,
            "flights": flights,
            "objectives": g.objectives_status(),
            "message": {"text": g.message, "kind": g.message_type},
            "upgrades": upgrades,
            "audit_log": [
                {"time_seconds": round(t / TICKS, 1), "kind": kind, "message": msg}
                for t, kind, msg in g.log[:24]
            ],
            "audit_tab": self.audit_tab,
            "audit_selection": self.audit_selection,
            "audit_payments": audit_payments,
            "audit_detail": audit_detail,
            "controls": {
                "can_route": can_route,
                "can_check": can_check,
                "can_retry": can_retry,
                "can_failover": recovery_options["failover"]["enabled"],
                "can_breaker": recovery_options["breaker"]["enabled"],
                "can_dlq": recovery_options["dlq"]["enabled"],
                "can_rebalance": recovery_options["rebalance"]["enabled"],
            },
            "control_reasons": {
                "route": route_reason,
                "check": check_reason,
                "retry": retry_reason,
                "failover": recovery_options["failover"]["reason"],
                "breaker": recovery_options["breaker"]["reason"],
                "dlq": recovery_options["dlq"]["reason"],
                "rebalance": recovery_options["rebalance"]["reason"],
            },
        }

    def _view_payload(self):
        state = self.state
        if state == "demo" and self.demo_session is not None:
            return self._game_snapshot(
                game_override=self.demo_session.active_game,
                opened_override=self.demo_session.opened_id,
                read_only_demo=True,
            )
        if state == "menu":
            self.stage = max(1, min(min(8, self.profile["career_unlocked"]), self.stage))
            eff_ruleset = self.ruleset if self.mode == "arcade" else "standard"
            arcade_best_key = best_record_key("arcade", self.diff, 1, self.ruleset)
            arcade_best = self.profile["best"].get(arcade_best_key, 0)
            mission_name = MISSIONS[self.stage - 1][0]
            mode_contexts = {
                "arcade": f"{RULESET_LABELS[self.ruleset]} \u2022 {self.diff.title()} \u2022 Best {arcade_best:,}",
                "career": f"{self.stage}/8 {mission_name}",
                "sandbox": "Scores are not saved",
                "demo": "No input required \u2022 No progress saved",
            }
            return {
                "selected_entry": self.menu_entry,
                "mode": self.mode,
                "is_demo_selected": self.menu_entry == "demo",
                "demo_return_focus": self._demo_return_focus,
                "ruleset": eff_ruleset,
                "arcade_ruleset": self.ruleset,
                "ruleset_label": RULESET_LABELS[eff_ruleset],
                "operations_available": self.menu_entry == "arcade",
                "difficulty": self.diff,
                "stage": self.stage,
                "career_unlocked": min(8, self.profile["career_unlocked"]),
                "career_completed": list(self.profile["career_completed"]),
                "theme": self.theme,
                "themes": list(ui.THEMES),
                "modes": [
                    {
                        "key": entry["key"],
                        "id": entry["id"],
                        "label": entry["label"],
                        "name": entry["label"],
                        "desc": entry["description"],
                        "description": entry["description"],
                        "context": mode_contexts[entry["id"]],
                        "kind": entry["kind"],
                        "selected": entry["id"] == self.menu_entry,
                    }
                    for entry in MENU_ENTRIES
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
                "legacy_achievements_count": len(self.profile.get("legacy_achievements", [])),
                "runs": self.profile["stats"]["runs"],
                "history_count": len(self.profile.get("history", [])),
                "persistence_enabled": self.persistence_enabled,
                "tutorial_v1_seen": bool(self.profile.get("tutorial_v1_seen", False)),
                "operations_practice_seen": bool(
                    self.ops_practice_seen_session or self.profile.get("operations_practice_seen", False)
                ),
            }
        if state == "tutorial" and self.tutorial is not None:
            return self.tutorial.snapshot()
        if state == "ops_practice" and self.ops_practice is not None:
            return self.ops_practice.snapshot()
        if state == "training":
            return self.training.snapshot()
        if state in ("game", "shop", "audit", "gamehelp"):
            return self._game_snapshot()
        if state == "debrief":
            return ui.debrief_view(self.g.debrief(), self.debrief_page)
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
                "ruleset": g.ruleset,
                "ruleset_label": RULESET_LABELS[g.ruleset],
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
                "debrief_available": g.debrief_available and not self.last_abandoned,
                "personal_best": self.last_personal_best,
                "is_new_best": self.last_is_new_best,
                "save_status": self._result_save_status(),
                "table_rows": table_rows,
                "report": g.shift_report(),
                "new_achievements": [
                    {"id": k, "title": ACHIEVEMENTS[k][0], "desc": ACHIEVEMENTS[k][1]}
                    for k in self.new
                ],
            }
        if state == "achievements":
            progress = achievement_progress(self.profile)
            legacy_ids = self.profile.get("legacy_achievements", [])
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
                "legacy_items": [
                    {
                        "id": k,
                        "title": LEGACY_ACHIEVEMENTS[k][0],
                        "desc": LEGACY_ACHIEVEMENTS[k][1],
                        "unlocked": True,
                    }
                    for k in legacy_ids
                    if k in LEGACY_ACHIEVEMENTS
                ],
                "persistence_enabled": self.persistence_enabled,
                "runs": self.profile["stats"]["runs"],
                "correct": self.profile["stats"]["correct"],
            }
        if state == "records":
            active_keys = sorted(
                (k for k in self.profile["best"] if not is_legacy_record_key(k)),
                key=lambda k: self.profile["best"][k],
                reverse=True,
            )
            legacy_keys = sorted(
                (k for k in self.profile["best"] if is_legacy_record_key(k)),
                key=lambda k: self.profile["best"][k],
                reverse=True,
            )
            history = [
                {
                    **item,
                    "mode_name": ui.NAMES.get(item["mode"], item["mode"]),
                    "ruleset": item.get("ruleset", "standard"),
                    "ruleset_label": RULESET_LABELS.get(item.get("ruleset", "standard"), "Standard play"),
                    "legacy": is_legacy_mode(item["mode"]),
                }
                for item in self.profile.get("history", [])
            ]
            performance = summarize_performance(self.profile["history"])
            for group in performance["groups"]:
                # JSON numbers lose integer precision in JavaScript for large combos.
                if group["best_combo"] is not None:
                    group["best_combo"] = str(group["best_combo"])
            return {
                "rows": [
                    {"key": k, "label": k.replace(":", " / ").upper(), "score": self.profile["best"][k]}
                    for k in active_keys[:15]
                ],
                "legacy_rows": [
                    {"key": k, "label": k.replace(":", " / ").upper(), "score": self.profile["best"][k]}
                    for k in legacy_keys[:15]
                ],
                "history": history,
                "performance": performance,
                "performance_notes": METRIC_NOTES,
                "performance_page": self.performance_page,
                "persistence_enabled": self.persistence_enabled,
                "career_completed": len(self.profile["career_completed"]),
                "career_unlocked": min(8, self.profile["career_unlocked"]),
            }
        return {"return_to": "menu"}

    def frame(self):
        """Versioned JSON wire format: structured game state/events plus ASCII terminal lines."""
        state, theme, g = self.state, self.theme, self.g
        view = self._view_payload()
        top_detail = None
        demo_payload = self.demo_session.payload() if (state == "demo" and self.demo_session is not None) else None
        if state == "menu":
            self.day = utc_day()
            eff_ruleset = self.ruleset if self.mode == "arcade" else "standard"
            lines = ui.menu(
                self.menu_entry, self.diff, self.stage, self.profile, self.day,
                theme, True, ruleset=self.ruleset, rows=self.ascii_rows, cols=self.ascii_cols,
            )
            lines = [line.replace("   [Q] Quit", "").replace("[Q] Quit", "") for line in lines]
            actions = [(e["key"], e["label"], e["id"] == self.menu_entry) for e in MENU_ENTRIES]
            if self.menu_entry == "arcade":
                actions.append(("o", f"Rules: {RULESET_LABELS[eff_ruleset]}", eff_ruleset == "operations"))
                actions.append(("i", "Ops practice", False))
            if self.menu_entry == "demo":
                actions += [("enter", "Watch Demo", False)]
            else:
                actions += [("enter", "Start shift", False), ("d", "Difficulty", False)]
            actions += [("g", "Learn to play", False),
                        ("n", "Training exercises", False),
                        ("j", "Next mission", False), ("k", "Previous mission", False),
                        ("t", "Theme", False), ("h", "Guide", False), ("a", "Achievements", False),
                        ("l", "Records", False)]
        elif state == "demo" and self.demo_session is not None:
            top_detail = view.get("detail") if isinstance(view, dict) else None
            lines = ui.demo_screen(
                self.demo_session,
                theme,
                True,
                rows=self.ascii_rows,
                cols=self.ascii_cols,
                display_mode="auto",
                unicode_ok=False,
            )
            d_st = self.demo_session.state
            if d_st == "complete":
                actions = [
                    ("enter", "Play Arcade", False),
                    ("2", "Start Career", False),
                    ("r", "Watch Again", False),
                    ("escape", "Main Menu", False),
                ]
            elif d_st == "error":
                actions = [("r", "Restart", False), ("escape", "Main Menu", False)]
            else:
                actions = [
                    ("p", "Resume" if d_st == "paused" else "Pause", d_st == "paused"),
                    ("r", "Restart", False),
                    ("enter", "Play Arcade", False),
                    ("escape", "Main Menu", False),
                ]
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
        elif state == "ops_practice":
            snap = self.ops_practice.snapshot()
            lines = ui.operations_practice_screen(snap, theme, True)
            if snap["finished"]:
                actions = [("enter", "Start Operations", False), ("m", "Main menu", False)]
            elif snap["step_complete"]:
                actions = [("enter", "Next payment", False), ("escape", "Skip", False)]
            else:
                actions = [
                    ("1", "Instant", False), ("2", "Standard", False), ("3", "Review", False),
                    ("4", "Reject", False), ("c", "Check", False), ("r", "Retry", False),
                    ("escape", "Skip", False),
                ]
        elif state == "training":
            lines = ui.training_screen(view, theme, True, cols=self.ascii_cols)
            actions = [(key, label, False) for key, label in view["actions"]]
        elif state == "game":
            top_detail = view.get("detail") if isinstance(view, dict) else None
            if self.opened_id is not None:
                lines, det_state = ui.payment_detail_screen(
                    g,
                    top_detail,
                    self.paused,
                    theme,
                    True,
                    scroll=self.detail_scroll,
                    rows=self.ascii_rows,
                    cols=self.ascii_cols,
                    display_mode="auto",
                    unicode_ok=False,
                    read_only=False,
                )
                self.detail_scroll.sync_from_render(det_state)
                if top_detail is None:
                    actions = [
                        ("escape", "Back to queue", False),
                        ("p", "Resume" if self.paused else "Pause", False),
                        ("q", "End shift", False),
                    ]
                else:
                    actions = [
                        ("escape", "Back", False),
                        ("left", "Newer history", False),
                        ("right", "Older history", False),
                    ]
                    if self.detail_scroll.has_overflow:
                        actions.append((".", "History" if self.detail_scroll.overflow_open else "Full text", self.detail_scroll.overflow_open))
                    actions += [
                        ("up", "Prev queued", False),
                        ("down", "Next queued", False),
                        ("1", "Instant", False),
                        ("2", "Standard", False),
                        ("3", "Review", False),
                        ("4", "Reject", False),
                        ("c", "Check", False),
                        ("r", "Retry", False),
                        ("f", "Backup", False),
                        ("b", "Breaker", False),
                        ("e", "DLQ", False),
                        ("v", "Liquidity", False),
                        ("p", "Resume" if self.paused else "Pause", False),
                        ("q", "End shift", False),
                    ]
            else:
                lines = ui.game_screen(g, self.paused, theme, True, rows=32)
                actions = [("up","↑ Select",False),("down","↓ Select",False),("enter","Open details",False),
                           ("1","Instant",False),("2","Standard",False),("3","Review",False),
                           ("4","Reject",False),("c","Check",False),("r","Retry",False),
                           ("f","Backup",False),("b","Breaker",False),("e","DLQ",False),
                           ("v","Liquidity",False),("u","Shop",False),("a","Audit",False),
                           ("p","Resume" if self.paused else "Pause",False),("?","Help",False),
                           ("q","End shift",False)]
        elif state == "shop":
            lines = ui.upgrades(g, theme, True)
            actions = [(str(i+1), name, False) for i,(name,_,_) in enumerate(UPGRADES)]
            actions.append(("enter","Return to shift",False))
        elif state == "results":
            lines = ui.results(g, self.new, self._result_save_status(), theme, True,
                               offer_debrief=view["debrief_available"])
            lines = [line.replace("[Q] Exit", "[Q] Main menu") for line in lines]
            actions = [("r","Replay seed",False),("enter","Main menu",False)]
            if view["debrief_available"]:
                actions.insert(0, ("d", "Shift debrief", False))
        elif state == "debrief":
            lines = ui.debrief_lines(view, theme, True)
            actions = [("up", "Previous page", False), ("down", "Next page", False),
                       ("escape", "Return to results", False)]
        else:
            if state == "audit":
                audit_detail = view.get("audit_detail") if isinstance(view, dict) else None
                top_detail = audit_detail
                if self.audit_opened_id is not None:
                    lines, det_state = ui.payment_detail_screen(
                        g,
                        audit_detail,
                        True,
                        theme,
                        True,
                        scroll=self.audit_detail_scroll,
                        rows=self.ascii_rows,
                        cols=self.ascii_cols,
                        display_mode="auto",
                        unicode_ok=False,
                        read_only=True,
                    )
                    self.audit_detail_scroll.sync_from_render(det_state)
                    actions = [
                        ("escape", "Back to list", False),
                        ("left", "Newer history", False),
                        ("right", "Older history", False),
                    ]
                    if self.audit_detail_scroll.has_overflow:
                        actions.append((".", "History" if self.audit_detail_scroll.overflow_open else "Full text", self.audit_detail_scroll.overflow_open))
                    actions.append(("a", "Return to shift", False))
                else:
                    lines = ui.audit(
                        g, theme, True,
                        tab=self.audit_tab,
                        payments=view.get("audit_payments", []),
                        selection=self.audit_selection,
                    )
                    actions = [("tab", "Switch tab", False)]
                    if self.audit_tab == "payments":
                        actions += [("up", "↑ Prev", False), ("down", "↓ Next", False), ("enter", "Inspect", False)]
                    actions.append(("a", "Return to shift", False))
            elif state in ("help","gamehelp"):
                lines = ui.help_screen(theme, True, in_shift=(state == "gamehelp"))
                actions = [("enter","Return to shift" if state == "gamehelp" else "Main menu",False)]
                if state == "help":
                    actions += [("g", "Learn to play", False), ("i", "Ops practice", False),
                                ("n", "Training exercises", False)]
            elif state == "achievements":
                lines = ui.achievements(self.profile, theme, True)
                actions = [("enter","Main menu",False)]
            else:
                if self.performance_page is None:
                    lines = ui.records(self.profile, theme, True)
                    actions = [("p", "Personal performance", False)]
                else:
                    summary = view["performance"]
                    lines = ui.performance_lines(summary, self.performance_page, theme, True)
                    actions = [("p", "Personal records", False)]
                    if ui.performance_last_page(summary):
                        actions += [("up", "Previous page", False), ("down", "Next page", False)]
                actions.append(("enter", "Main menu", False))
        scope = "THIS BROWSER" if self.persistence_enabled else "SESSION ONLY"
        profile_label = "LOCAL BROWSER" if self.persistence_enabled else "BROWSER SESSION"
        if self.storage_status:
            scope = profile_label = "SEE SAVE STATUS"
        lines = [line.replace("LOCAL PROFILE", profile_label).replace("LOCAL ONLY", scope) for line in lines]
        return json.dumps({
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "shift": self.shift_token,
            "ruleset": self.effective_ruleset,
            "state": state,
            "theme": theme,
            "paused": self.demo_session.is_paused if (state == "demo" and self.demo_session is not None) else self.paused,
            "persistence_enabled": self.persistence_enabled,
            "profile_revision": self.profile_revision,
            "detail": top_detail,
            "demo": demo_payload,
            "lines": lines,
            "actions": actions,
            "view": view,
            "events": self._drain_events(),
        })
