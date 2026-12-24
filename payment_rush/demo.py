"""Deterministic 90-second Watch Demo showcase shared by terminal and browser."""
from dataclasses import dataclass

from .engine import Game, Route, TICKS
from .payment_details import build_payment_detail, format_payment_id

DEMO_DURATION_TICKS = 900
DEFAULT_DEMO_SEED = 42
DEMO_ERROR_MESSAGE = "Demo interrupted. Restart or return to the menu."

CHAPTER_BOUNDS = (
    (0, 100, "arrivals", "Channels & Deadlines"),
    (100, 200, "routing", "Urgent vs Standard"),
    (200, 300, "precedence", "Rule Precedence"),
    (300, 400, "investigation", "Operations Investigation"),
    (400, 500, "timeout", "Timeout & Safe Retry"),
    (500, 600, "outage", "Breaker & Backup"),
    (600, 700, "capacity", "Surge, Lag & Shop"),
    (700, 800, "liquidity", "Liquidity, Mismatch & Audit"),
    (800, 860, "dlq", "Dead-Letter Recovery"),
    (860, 900, "report", "Operational Report"),
)


def chapter_for_tick(tick: int) -> tuple[str, str]:
    t = max(0, int(tick))
    for start, end, cid, title in CHAPTER_BOUNDS:
        if start <= t < end:
            return cid, title
    return "report", "Operational Report"


class DemoActionError(RuntimeError):
    """Raised when a required scripted showcase action fails."""


@dataclass
class _ScriptStep:
    tick: int
    step_id: str
    handler_name: str


class DemoSession:
    """Shared deterministic 900-tick showcase owning disposable simulations and captions.

    Never touches player profiles, storage, or record_run.
    """

    def __init__(self, seed: int = DEFAULT_DEMO_SEED, fault_step: str | None = None):
        self.seed = int(seed)
        self.fault_step = fault_step
        self.duration_ticks = DEMO_DURATION_TICKS
        self.elapsed_ticks = 0
        self.remainder = 0.0
        self.state = "playing"  # playing | paused | complete | error
        self.paused_reason: str | None = None
        self.error_message: str | None = None
        self.chapter = "arrivals"
        self.chapter_title = "Channels & Deadlines"
        self.panel = "queue"  # queue | details | shop | audit | report | error
        self.caption = "Payments arrive from different channels. Each has a deadline."
        self.action: str | None = None
        self.shortcut: str | None = None
        self.target: dict | None = None
        self.example_label: str | None = None
        self.report: dict | None = None
        self.opened_id: int | None = None
        self.trace: list[dict] = []
        self._cursor = 0
        self._payments: dict[str, int] = {}
        self._reserved_ids: set[int] = set()
        self._ops_game: Game | None = None
        self._ops_payment_id: int | None = None
        self._using_ops_example = False
        self._game_frozen = False

        self.main_game = Game(
            mode="sandbox",
            difficulty="normal",
            seed=self.seed,
            stage=1,
            sandbox={
                "incidents": True,
                "suppress_random_arrivals": True,
                "suppress_random_incidents": True,
                "initial_budget": 420,
                "initial_spawn": False,
            },
            ruleset="standard",
        )
        self._steps = self._build_script()
        self._run_due_steps()

    @property
    def active_game(self) -> Game:
        if self._using_ops_example and self._ops_game is not None:
            return self._ops_game
        return self.main_game

    @property
    def is_paused(self) -> bool:
        return self.state == "paused"

    @property
    def is_complete(self) -> bool:
        return self.state == "complete"

    @property
    def is_error(self) -> bool:
        return self.state == "error"

    def pause(self, reason: str | None = None) -> bool:
        if self.state != "playing":
            return False
        self.state = "paused"
        self.paused_reason = reason
        self.remainder = 0.0
        return True

    def resume(self) -> bool:
        if self.state != "paused":
            return False
        self.state = "playing"
        self.paused_reason = None
        self.remainder = 0.0
        return True

    def toggle_pause(self) -> bool:
        if self.state == "playing":
            return self.pause("manual")
        if self.state == "paused":
            return self.resume()
        return False

    def handle_key(self, key: str) -> str:
        """Process a showcase input and return high-level intent for the host client.

        Returns one of: 'stay', 'restart', 'play_arcade', 'start_career', 'menu'.
        All other gameplay, settings, row, and shop keys are ignored while watching.
        """
        k = str(key).lower()
        if k in ("escape", "\x1b", "q"):
            return "menu"
        if self.state == "error":
            if k == "r":
                return "restart"
            return "stay"
        if self.state == "complete":
            if k in ("enter", "\r", "\n"):
                return "play_arcade"
            if k == "2":
                return "start_career"
            if k == "r":
                return "restart"
            return "stay"
        # playing or paused
        if k in ("p", " "):
            self.toggle_pause()
            return "stay"
        if k == "r":
            return "restart"
        if k in ("enter", "\r", "\n"):
            return "play_arcade"
        return "stay"

    def dispose(self):
        """Release temporary simulations and references cleanly."""
        self._ops_game = None
        self._using_ops_example = False
        self.opened_id = None
        self.target = None

    def advance(self, seconds: float):
        """Advance presentation clock deterministically via monotonic 10 Hz accumulator."""
        if self.state != "playing":
            return
        dt = max(0.0, float(seconds))
        self.remainder += dt * TICKS
        due = int(self.remainder + 1e-8)
        self.remainder = max(0.0, self.remainder - due)
        for _ in range(due):
            if self.state != "playing":
                break
            self.step_tick()

    def step_tick(self):
        """Advance exactly one 10 Hz presentation tick in sequence without skipping actions."""
        if self.state != "playing":
            return
        if self.elapsed_ticks >= self.duration_ticks:
            self._enter_complete()
            return

        # Advance active simulation by 1 tick unless a scripted panel freezes it.
        if not self._game_frozen:
            self.active_game.step()

        self.elapsed_ticks += 1
        self.chapter, self.chapter_title = chapter_for_tick(self.elapsed_ticks)
        self._run_due_steps()

        if self.state == "playing" and self.elapsed_ticks >= self.duration_ticks:
            self._enter_complete()

    def _enter_complete(self):
        if self.state == "complete":
            return
        self.elapsed_ticks = self.duration_ticks
        self.remainder = 0.0
        self._using_ops_example = False
        self._ops_game = None
        self._game_frozen = True
        self.panel = "report"
        self.chapter = "report"
        self.chapter_title = "Operational Report"
        if self.report is None:
            self.report = self._build_sample_report()
        self.action = None
        self.shortcut = None
        self.target = None
        self.example_label = None
        self.caption = "Demo complete. Play Arcade, Start Career, Watch Again, or return to the menu."
        self.state = "complete"

    def _enter_error(self, detail: str = ""):
        self.state = "error"
        self.remainder = 0.0
        self._game_frozen = True
        self.panel = "error"
        self.action = None
        self.shortcut = None
        self.target = None
        self.report = None
        self.error_message = DEMO_ERROR_MESSAGE
        self.caption = DEMO_ERROR_MESSAGE
        self.trace.append({
            "tick": self.elapsed_ticks,
            "chapter": self.chapter,
            "step": "error",
            "ok": False,
            "detail": detail or DEMO_ERROR_MESSAGE,
        })

    def _assert(self, cond: bool, step_id: str, detail: str):
        if self.fault_step and self.fault_step == step_id:
            raise DemoActionError(f"Injected failure at {step_id}")
        if not cond:
            raise DemoActionError(f"Script step {step_id} failed: {detail}")

    def _record_trace(self, step_id: str, **extra):
        entry = {
            "tick": self.elapsed_ticks,
            "chapter": self.chapter,
            "step": step_id,
            "action": self.action,
            "shortcut": self.shortcut,
            "ok": True,
        }
        entry.update(extra)
        self.trace.append(entry)

    def _select_by_tag(self, game: Game, tag: str):
        pid = self._payments.get(tag)
        if pid is None:
            return None
        for idx, tx in enumerate(game.queue):
            if tx.id == pid:
                game.selection = idx
                return tx
        return None

    def _payment_target(self, tx) -> dict:
        return {"type": "payment", "id": tx.reference, "payment_id": tx.id}

    def _build_script(self) -> list[_ScriptStep]:
        return [
            # 00-10s: Arrivals (MOB + hub/queue trace + WEB)
            _ScriptStep(0, "arrivals_init", "_step_arrivals_init"),
            _ScriptStep(40, "arrivals_trace_hub", "_step_arrivals_trace_hub"),
            _ScriptStep(70, "arrivals_web", "_step_arrivals_web"),
            # 10-20s: Routing (Urgent -> Instant, Regular -> Standard, score & combo)
            _ScriptStep(100, "routing_select_urgent", "_step_routing_select_urgent"),
            _ScriptStep(112, "routing_send_instant", "_step_routing_send_instant"),
            _ScriptStep(135, "routing_select_regular", "_step_routing_select_regular"),
            _ScriptStep(145, "routing_send_standard", "_step_routing_send_standard"),
            _ScriptStep(170, "routing_settled_summary", "_step_routing_settled_summary"),
            # 20-30s: Precedence (Risk+Urgent -> Review, Repeat+Risk -> Reject)
            _ScriptStep(200, "precedence_spawn_and_select_risk", "_step_precedence_spawn"),
            _ScriptStep(212, "precedence_route_review", "_step_precedence_route_review"),
            _ScriptStep(240, "precedence_select_repeat", "_step_precedence_select_repeat"),
            _ScriptStep(254, "precedence_route_reject", "_step_precedence_route_reject"),
            _ScriptStep(270, "precedence_summary", "_step_precedence_summary"),
            # 30-40s: Temporary Operations Investigation example (separate simulation)
            _ScriptStep(300, "investigation_start", "_step_investigation_start"),
            _ScriptStep(318, "investigation_open_details", "_step_investigation_open_details"),
            _ScriptStep(335, "investigation_highlight_evidence", "_step_investigation_highlight_evidence"),
            _ScriptStep(350, "investigation_route_review", "_step_investigation_route_review"),
            _ScriptStep(370, "investigation_confirmed", "_step_investigation_confirmed"),
            _ScriptStep(398, "investigation_restore", "_step_investigation_restore"),
            # 40-50s: Timeout -> UNKNOWN -> Check status -> RETRY -> Retry once -> Settled
            _ScriptStep(400, "timeout_start", "_step_timeout_start"),
            _ScriptStep(410, "timeout_dispatch", "_step_timeout_dispatch"),
            _ScriptStep(426, "timeout_select_unknown", "_step_timeout_select_unknown"),
            _ScriptStep(436, "timeout_check_status", "_step_timeout_check_status"),
            _ScriptStep(452, "timeout_select_retry", "_step_timeout_select_retry"),
            _ScriptStep(466, "timeout_retry_once", "_step_timeout_retry_once"),
            _ScriptStep(482, "timeout_settled", "_step_timeout_settled"),
            # 50-60s: Gateway down -> Circuit breaker (B) -> Gateway backup (F) -> Restored flow
            _ScriptStep(500, "outage_start", "_step_outage_start"),
            _ScriptStep(514, "outage_trip_breaker", "_step_outage_trip_breaker"),
            _ScriptStep(535, "outage_prepare_backup", "_step_outage_prepare_backup"),
            _ScriptStep(546, "outage_activate_backup", "_step_outage_activate_backup"),
            _ScriptStep(551, "outage_route_via_backup", "_step_outage_route_via_backup"),
            _ScriptStep(570, "outage_restored_summary", "_step_outage_restored_summary"),
            # 60-70s: Surge + Lag -> Shop -> Buy Queue upgrade -> Credits & capacity effect
            _ScriptStep(600, "capacity_surge_lag", "_step_capacity_surge_lag"),
            _ScriptStep(622, "capacity_open_shop", "_step_capacity_open_shop"),
            _ScriptStep(635, "capacity_buy_upgrade", "_step_capacity_buy_upgrade"),
            _ScriptStep(658, "capacity_close_shop", "_step_capacity_close_shop"),
            _ScriptStep(670, "capacity_route_surge_1", "_step_capacity_route_surge_1"),
            _ScriptStep(680, "capacity_route_surge_2", "_step_capacity_route_surge_2"),
            _ScriptStep(690, "capacity_route_surge_3", "_step_capacity_route_surge_3"),
            # 70-80s: Low liquidity -> Rebalance (V), Reconciliation MISMATCH -> Check (C) -> Audit log (A)
            _ScriptStep(700, "liquidity_start", "_step_liquidity_start"),
            _ScriptStep(702, "liquidity_drain_1", "_step_liquidity_drain_1"),
            _ScriptStep(710, "liquidity_drain_mismatch", "_step_liquidity_drain_mismatch"),
            _ScriptStep(718, "liquidity_drain_3", "_step_liquidity_drain_3"),
            _ScriptStep(726, "liquidity_drain_4", "_step_liquidity_drain_4"),
            _ScriptStep(732, "liquidity_highlight_rebalance", "_step_liquidity_highlight_rebalance"),
            _ScriptStep(738, "liquidity_rebalance", "_step_liquidity_rebalance"),
            _ScriptStep(746, "liquidity_select_mismatch", "_step_liquidity_select_mismatch"),
            _ScriptStep(752, "liquidity_check_mismatch", "_step_liquidity_check_mismatch"),
            _ScriptStep(770, "liquidity_open_audit", "_step_liquidity_open_audit"),
            _ScriptStep(798, "liquidity_close_audit", "_step_liquidity_close_audit"),
            # 80-86s: Overlapping incidents + DLQ expiry -> Recover DLQ (E) -> Queue state & route
            _ScriptStep(800, "dlq_start", "_step_dlq_start"),
            _ScriptStep(820, "dlq_highlight_recover", "_step_dlq_highlight_recover"),
            _ScriptStep(830, "dlq_recover", "_step_dlq_recover"),
            _ScriptStep(842, "dlq_route_recovered", "_step_dlq_route_recovered"),
            _ScriptStep(848, "dlq_route_other", "_step_dlq_route_other"),
            # 86-90s: Sample operational report -> Accuracy, Availability, Grade
            _ScriptStep(860, "report_show", "_step_report_show"),
            _ScriptStep(876, "report_highlight_accuracy", "_step_report_highlight_accuracy"),
            _ScriptStep(888, "report_highlight_availability", "_step_report_highlight_availability"),
        ]

    def _run_due_steps(self):
        while self._cursor < len(self._steps) and self._steps[self._cursor].tick <= self.elapsed_ticks:
            step = self._steps[self._cursor]
            self._cursor += 1
            try:
                if self.fault_step and self.fault_step == step.step_id:
                    raise DemoActionError(f"Injected failure at {step.step_id}")
                getattr(self, step.handler_name)()
            except Exception as exc:
                self._enter_error(str(exc))
                return

    # --- Chapter 1 (00-10): Arrivals ---
    def _step_arrivals_init(self):
        p1 = self.main_game.inject_payment(source="MOB", cents=24500, urgent=True, sla_ticks=260)
        self._payments["p1"] = p1.id
        self._reserved_ids.add(p1.id)
        self.main_game.selection = 0
        self.panel = "queue"
        self.action = None
        self.shortcut = None
        self.target = self._payment_target(p1)
        self.caption = "Payments arrive from different channels. Each has a deadline."
        self._record_trace("arrivals_init", payment_id=p1.id, ref=p1.reference, source=p1.source)

    def _step_arrivals_trace_hub(self):
        self.target = {"type": "lane", "id": "HUB"}
        self.action = None
        self.shortcut = None
        self.caption = "Payments flow from source channels through the hub into the live queue."
        self._record_trace("arrivals_trace_hub")

    def _step_arrivals_web(self):
        p2 = self.main_game.inject_payment(source="WEB", cents=18000, urgent=False, sla_ticks=260)
        self._payments["p2"] = p2.id
        self._reserved_ids.add(p2.id)
        self._select_by_tag(self.main_game, "p2")
        self.target = self._payment_target(p2)
        self.caption = "A regular Web payment arrives alongside the urgent Mobile payment."
        self._record_trace("arrivals_web", payment_id=p2.id, ref=p2.reference, source=p2.source)

    # --- Chapter 2 (10-20): Routing ---
    def _step_routing_select_urgent(self):
        p1 = self._select_by_tag(self.main_game, "p1")
        self._assert(p1 is not None, "routing_select_urgent", "p1 missing")
        self.target = self._payment_target(p1)
        self.action = "Instant"
        self.shortcut = "1"
        self.caption = "Urgent payments take the fast lane. Regular payments use Standard."
        self._record_trace("routing_select_urgent", payment_id=p1.id)

    def _step_routing_send_instant(self):
        p1 = self._select_by_tag(self.main_game, "p1")
        self._assert(p1 is not None, "routing_send_instant", "p1 missing")
        ok = self.main_game.route(Route.INSTANT)
        self._assert(ok, "routing_send_instant", "route INSTANT returned False")
        self.target = {"type": "lane", "id": "INSTANT"}
        self.action = "Instant"
        self.shortcut = "1"
        self._record_trace("routing_send_instant", payment_id=p1.id, lane="INSTANT")

    def _step_routing_select_regular(self):
        p2 = self._select_by_tag(self.main_game, "p2")
        self._assert(p2 is not None, "routing_select_regular", "p2 missing")
        self._assert(self.main_game.approved >= 1, "routing_select_regular", "p1 did not settle")
        self.target = self._payment_target(p2)
        self.action = "Standard"
        self.shortcut = "2"
        self.caption = "Urgent payment settled for score and combo. Next, route regular to Standard."
        self._record_trace("routing_select_regular", payment_id=p2.id, score=self.main_game.score, combo=self.main_game.combo)

    def _step_routing_send_standard(self):
        p2 = self._select_by_tag(self.main_game, "p2")
        self._assert(p2 is not None, "routing_send_standard", "p2 missing")
        ok = self.main_game.route(Route.STANDARD)
        self._assert(ok, "routing_send_standard", "route STANDARD returned False")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = "Standard"
        self.shortcut = "2"
        self._record_trace("routing_send_standard", payment_id=p2.id, lane="STANDARD")

    def _step_routing_settled_summary(self):
        self._assert(self.main_game.approved >= 2, "routing_settled_summary", "p2 did not settle")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = None
        self.shortcut = None
        self.caption = "Both payments settled cleanly, growing score, credits, and combo."
        self._record_trace("routing_settled_summary", approved=self.main_game.approved, score=self.main_game.score, combo=self.main_game.combo)

    # --- Chapter 3 (20-30): Rule Precedence ---
    def _step_precedence_spawn(self):
        p1_ref = self.main_game.references[0]
        p3 = self.main_game.inject_payment(source="API", cents=64000, urgent=True, risk=True, sla_ticks=220)
        p4 = self.main_game.inject_payment(
            source="ATM", cents=24500, urgent=False, risk=True, duplicate=True, reference=p1_ref, sla_ticks=240
        )
        self._payments["p3"] = p3.id
        self._payments["p4"] = p4.id
        self._reserved_ids.update((p3.id, p4.id))
        self._select_by_tag(self.main_game, "p3")
        self.target = self._payment_target(p3)
        self.action = "Review"
        self.shortcut = "3"
        self.caption = "Review takes priority over urgency. A repeated reference takes priority over both."
        self._record_trace("precedence_spawn", risk_id=p3.id, repeat_id=p4.id, repeat_ref=p4.reference)

    def _step_precedence_route_review(self):
        p3 = self._select_by_tag(self.main_game, "p3")
        self._assert(p3 is not None, "precedence_route_review", "p3 missing")
        ok = self.main_game.route(Route.REVIEW)
        self._assert(ok, "precedence_route_review", "route REVIEW returned False")
        self.target = {"type": "lane", "id": "REVIEW"}
        self.action = "Review"
        self.shortcut = "3"
        self._record_trace("precedence_route_review", payment_id=p3.id, lane="REVIEW")

    def _step_precedence_select_repeat(self):
        p4 = self._select_by_tag(self.main_game, "p4")
        self._assert(p4 is not None, "precedence_select_repeat", "p4 missing")
        self._assert(self.main_game.reviewed >= 1, "precedence_select_repeat", "p3 not reviewed")
        self.target = self._payment_target(p4)
        self.action = "Reject"
        self.shortcut = "4"
        self.caption = "Repeated reference matches settled #000001 and overrides risk flags."
        self._record_trace("precedence_select_repeat", payment_id=p4.id, ref=p4.reference)

    def _step_precedence_route_reject(self):
        p4 = self._select_by_tag(self.main_game, "p4")
        self._assert(p4 is not None, "precedence_route_reject", "p4 missing")
        settled_before = self.main_game.approved
        ok = self.main_game.route(Route.REJECT)
        self._assert(ok, "precedence_route_reject", "route REJECT returned False")
        self._assert(self.main_game.approved == settled_before, "precedence_route_reject", "reject settled funds")
        self.target = {"type": "control", "id": "route-4"}
        self.action = "Reject"
        self.shortcut = "4"
        self._record_trace("precedence_route_reject", payment_id=p4.id, rejected=self.main_game.rejected)

    def _step_precedence_summary(self):
        self._assert(self.main_game.rejected >= 1, "precedence_summary", "p4 not rejected")
        self.target = {"type": "lane", "id": "REVIEW"}
        self.action = None
        self.shortcut = None
        self.caption = "First matching rule wins: Repeat 4, Risk 3, Urgent 1, otherwise Standard 2."
        self._record_trace("precedence_summary", reviewed=self.main_game.reviewed, rejected=self.main_game.rejected)

    # --- Chapter 4 (30-40): Temporary Operations Investigation Example ---
    def _step_investigation_start(self):
        ops = Game(mode="arcade", difficulty="normal", seed=self.seed, stage=1, ruleset="operations")
        ops.queue = []
        ops.next_arrival = 10000
        ops.next_incident = 10000
        ops.record_store = ops.record_store.__class__()
        ops.serial = 900
        op1 = ops.inject_payment(source="API", cents=48500, urgent=True, risk=True, reference="000901", sla_ticks=300)
        ops.selection = 0
        self._ops_game = ops
        self._ops_payment_id = op1.id
        self._using_ops_example = True
        self._game_frozen = False  # Advance only disposable ops_game; main_game stays frozen!
        self.panel = "queue"
        self.opened_id = None
        self.example_label = "Temporary Operations Example (Excluded from shift totals)"
        self.target = self._payment_target(op1)
        self.action = "Open payment details"
        self.shortcut = "Enter"
        self.caption = "Inspect the evidence before choosing a route."
        self._record_trace("investigation_start", ops_payment_id=op1.id)

    def _step_investigation_open_details(self):
        self._assert(self._ops_game is not None and self._ops_payment_id is not None, "investigation_open_details", "ops missing")
        self.opened_id = self._ops_payment_id
        self.panel = "details"
        self.target = {"type": "payment", "id": "000901", "payment_id": self._ops_payment_id}
        self.action = "Inspect evidence"
        self.shortcut = "Enter"
        self._record_trace("investigation_open_details", ops_payment_id=self._ops_payment_id)

    def _step_investigation_highlight_evidence(self):
        self._assert(self._ops_game is not None, "investigation_highlight_evidence", "ops missing")
        self.target = {"type": "control", "id": "route-3"}
        self.action = "Review"
        self.shortcut = "3"
        self.caption = "Operations hides queue flags. Screening evidence flags risk — route to Review."
        self._record_trace("investigation_highlight_evidence")

    def _step_investigation_route_review(self):
        self._assert(self._ops_game is not None, "investigation_route_review", "ops missing")
        ok = self._ops_game.route(Route.REVIEW)
        self._assert(ok, "investigation_route_review", "ops route REVIEW failed")
        self.target = {"type": "lane", "id": "REVIEW"}
        self.action = "Review"
        self.shortcut = "3"
        self._record_trace("investigation_route_review", ops_payment_id=self._ops_payment_id)

    def _step_investigation_confirmed(self):
        self._assert(self._ops_game is not None and self._ops_game.reviewed == 1, "investigation_confirmed", "ops payment not reviewed")
        self.action = None
        self.shortcut = None
        self.target = {"type": "payment", "id": "000901", "payment_id": self._ops_payment_id}
        self.caption = "Investigation complete. Returning to the main shift simulation."
        self._record_trace("investigation_confirmed", ops_reviewed=self._ops_game.reviewed)

    def _step_investigation_restore(self):
        self._using_ops_example = False
        self._ops_game = None
        self._ops_payment_id = None
        self.opened_id = None
        self.panel = "queue"
        self.example_label = None
        self._game_frozen = False
        self._record_trace("investigation_restore")

    # --- Chapter 5 (40-50): Timeout -> UNKNOWN -> Check -> RETRY -> Retry once ---
    def _step_timeout_start(self):
        self.main_game.start_event("timeout", duration=95)
        p5 = self.main_game.inject_payment(
            source="API",
            cents=92000,
            urgent=True,
            sla_ticks=240,
            force_timeout=True,
            outcome_settled=False,
        )
        self._payments["p5"] = p5.id
        self._reserved_ids.add(p5.id)
        self._select_by_tag(self.main_game, "p5")
        self.panel = "queue"
        self.target = self._payment_target(p5)
        self.action = "Instant"
        self.shortcut = "1"
        self.caption = "Check the outcome first. Retry only after confirming the payment did not settle."
        self._record_trace("timeout_start", payment_id=p5.id, ref=p5.reference)

    def _step_timeout_dispatch(self):
        p5 = self._select_by_tag(self.main_game, "p5")
        self._assert(p5 is not None, "timeout_dispatch", "p5 missing")
        ok = self.main_game.route(Route.INSTANT)
        self._assert(ok, "timeout_dispatch", "route p5 failed")
        self.target = {"type": "lane", "id": "INSTANT"}
        self.action = "Instant"
        self.shortcut = "1"
        self._record_trace("timeout_dispatch", payment_id=p5.id)

    def _step_timeout_select_unknown(self):
        p5 = self._select_by_tag(self.main_game, "p5")
        self._assert(p5 is not None and p5.state == "UNKNOWN", "timeout_select_unknown", "p5 not UNKNOWN")
        self.target = self._payment_target(p5)
        self.action = "Check status"
        self.shortcut = "C"
        self._record_trace("timeout_select_unknown", payment_id=p5.id, state=p5.state)

    def _step_timeout_check_status(self):
        p5 = self._select_by_tag(self.main_game, "p5")
        self._assert(p5 is not None and p5.state == "UNKNOWN", "timeout_check_status", "p5 not UNKNOWN")
        ok = self.main_game.check()
        self._assert(ok, "timeout_check_status", "check failed")
        self.target = self._payment_target(p5)
        self.action = "Check status"
        self.shortcut = "C"
        self.caption = "Checking settlement status before retrying to avoid duplicate payment."
        self._record_trace("timeout_check_status", payment_id=p5.id, checked=self.main_game.checked)

    def _step_timeout_select_retry(self):
        p5 = self._select_by_tag(self.main_game, "p5")
        self._assert(p5 is not None and p5.state == "RETRY", "timeout_select_retry", "p5 not RETRY")
        self.target = self._payment_target(p5)
        self.action = "Retry confirmed unsettled payment"
        self.shortcut = "R"
        self._record_trace("timeout_select_retry", payment_id=p5.id, state=p5.state)

    def _step_timeout_retry_once(self):
        p5 = self._select_by_tag(self.main_game, "p5")
        self._assert(p5 is not None and p5.state == "RETRY", "timeout_retry_once", "p5 not RETRY")
        self._timeout_ref = p5.reference
        self._approved_before_retry = self.main_game.approved
        ok = self.main_game.retry()
        self._assert(ok, "timeout_retry_once", "retry failed")
        self.target = {"type": "lane", "id": "INSTANT"}
        self.action = "Retry confirmed unsettled payment"
        self.shortcut = "R"
        self.caption = "Confirmed NOT SETTLED. Retrying once using the original reference."
        self._record_trace("timeout_retry_once", payment_id=p5.id, retries=self.main_game.retries)

    def _step_timeout_settled(self):
        self._assert(
            self.main_game.approved == self._approved_before_retry + 1
            and self._timeout_ref in self.main_game.settled_refs,
            "timeout_settled",
            "retried payment did not settle once",
        )
        self.target = {"type": "lane", "id": "INSTANT"}
        self.action = None
        self.shortcut = None
        self._record_trace("timeout_settled", approved=self.main_game.approved, ref=self._timeout_ref)

    # --- Chapter 6 (50-60): Outage -> Breaker (B) -> Backup (F) ---
    def _step_outage_start(self):
        self.main_game.start_event("gateway", duration=95, down_lane=Route.STANDARD)
        p6 = self.main_game.inject_payment(source="WEB", cents=31000, urgent=False, sla_ticks=220)
        self._payments["p6"] = p6.id
        self._reserved_ids.add(p6.id)
        self._select_by_tag(self.main_game, "p6")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = "Circuit breaker"
        self.shortcut = "B"
        self.caption = "The breaker protects a failing lane. Backup keeps payments moving."
        self._record_trace("outage_start", payment_id=p6.id, down_lane="STANDARD")

    def _step_outage_trip_breaker(self):
        ok = self.main_game.trip_breaker()
        self._assert(ok, "outage_trip_breaker", "trip_breaker failed")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = "Circuit breaker"
        self.shortcut = "B"
        self._record_trace("outage_trip_breaker", breakers_tripped=self.main_game.breakers_tripped)

    def _step_outage_prepare_backup(self):
        self.target = {"type": "control", "id": "failover"}
        self.action = "Gateway backup"
        self.shortcut = "F"
        self.caption = "Breaker isolated Standard and held SLAs. Activate backup to restore flow."
        self._record_trace("outage_prepare_backup")

    def _step_outage_activate_backup(self):
        budget_before = self.main_game.budget
        ok = self.main_game.failover()
        self._assert(ok, "outage_activate_backup", "failover failed")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = "Gateway backup"
        self.shortcut = "F"
        self._record_trace("outage_activate_backup", failovers=self.main_game.failovers, cost=budget_before - self.main_game.budget)

    def _step_outage_route_via_backup(self):
        p6 = self._select_by_tag(self.main_game, "p6")
        self._assert(p6 is not None, "outage_route_via_backup", "p6 missing")
        ok = self.main_game.route(Route.STANDARD)
        self._assert(ok, "outage_route_via_backup", "route p6 via backup failed")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = "Standard"
        self.shortcut = "2"
        self._record_trace("outage_route_via_backup", payment_id=p6.id)

    def _step_outage_restored_summary(self):
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = None
        self.shortcut = None
        self.caption = "Backup routing restored Standard flow and settled the queued payment."
        self._record_trace("outage_restored_summary", approved=self.main_game.approved)

    # --- Chapter 7 (60-70): Surge + Lag -> Shop -> Upgrade ---
    def _step_capacity_surge_lag(self):
        self.main_game.start_event("surge", duration=90)
        self.main_game._activate_incident("lag", 90, primary=False)
        p7 = self.main_game.inject_payment(source="MOB", cents=15500, urgent=False, sla_ticks=260)
        p8 = self.main_game.inject_payment(source="WEB", cents=21500, urgent=False, sla_ticks=260)
        p9 = self.main_game.inject_payment(source="API", cents=42000, urgent=True, sla_ticks=240)
        self._payments.update({"p7": p7.id, "p8": p8.id, "p9": p9.id})
        self._reserved_ids.update((p7.id, p8.id, p9.id))
        self._select_by_tag(self.main_game, "p7")
        self.target = {"type": "control", "id": "shop"}
        self.action = "Infrastructure shop"
        self.shortcut = "U"
        self.caption = "A surge is building the queue. Spend credits to improve capacity."
        self._record_trace("capacity_surge_lag", queue_len=len(self.main_game.queue))

    def _step_capacity_open_shop(self):
        self.panel = "shop"
        self._game_frozen = True
        self.target = {"type": "upgrade", "id": "1"}
        self.action = "Buy Queue upgrade"
        self.shortcut = "2"
        self._record_trace("capacity_open_shop", budget=self.main_game.budget)

    def _step_capacity_buy_upgrade(self):
        budget_before = self.main_game.budget
        limit_before = self.main_game.queue_limit
        ok = self.main_game.upgrade(1)
        self._assert(ok, "capacity_buy_upgrade", "upgrade Queue failed")
        self._assert(self.main_game.budget < budget_before and self.main_game.queue_limit > limit_before,
                     "capacity_buy_upgrade", "upgrade had no credit/capacity effect")
        self.target = {"type": "upgrade", "id": "1"}
        self.action = "Buy Queue upgrade"
        self.shortcut = "2"
        self.caption = f"Queue upgraded to {self.main_game.queue_limit} slots (-180 CR, {self.main_game.budget} CR left)."
        self._record_trace(
            "capacity_buy_upgrade",
            cost=budget_before - self.main_game.budget,
            budget_after=self.main_game.budget,
            queue_limit=self.main_game.queue_limit,
        )

    def _step_capacity_close_shop(self):
        self.panel = "queue"
        self._game_frozen = False
        self.target = {"type": "control", "id": "shop"}
        self.action = None
        self.shortcut = None
        self._record_trace("capacity_close_shop")

    def _step_capacity_route_surge_1(self):
        p9 = self._select_by_tag(self.main_game, "p9")
        self._assert(p9 is not None and self.main_game.route(Route.INSTANT), "capacity_route_surge_1", "route p9 failed")
        self.target = {"type": "lane", "id": "INSTANT"}
        self.action = "Instant"
        self.shortcut = "1"
        self.caption = "Expanded queue capacity absorbs traffic surges while lanes clear the backlog."
        self._record_trace("capacity_route_surge_1", payment_id=p9.id)

    def _step_capacity_route_surge_2(self):
        p7 = self._select_by_tag(self.main_game, "p7")
        self._assert(p7 is not None and self.main_game.route(Route.STANDARD), "capacity_route_surge_2", "route p7 failed")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = "Standard"
        self.shortcut = "2"
        self._record_trace("capacity_route_surge_2", payment_id=p7.id)

    def _step_capacity_route_surge_3(self):
        p8 = self._select_by_tag(self.main_game, "p8")
        self._assert(p8 is not None and self.main_game.route(Route.STANDARD), "capacity_route_surge_3", "route p8 failed")
        self.target = {"type": "lane", "id": "STANDARD"}
        self.action = "Standard"
        self.shortcut = "2"
        self._record_trace("capacity_route_surge_3", payment_id=p8.id)

    # --- Chapter 8 (70-80): Liquidity -> Rebalance, Mismatch -> Reconcile, Audit Log ---
    def _step_liquidity_start(self):
        self.main_game.start_event("liquidity", duration=90)
        self.main_game._activate_incident("reconcile", 90, primary=False)
        p10 = self.main_game.inject_payment(source="API", cents=52000, urgent=True, sla_ticks=240)
        p11 = self.main_game.inject_payment(
            source="WEB", cents=34000, urgent=True, sla_ticks=260, force_mismatch=True, reconcile_settled=True
        )
        p12 = self.main_game.inject_payment(source="MOB", cents=28000, urgent=True, sla_ticks=240)
        p13 = self.main_game.inject_payment(source="API", cents=39000, urgent=True, sla_ticks=240)
        self._payments.update({"p10": p10.id, "p11": p11.id, "p12": p12.id, "p13": p13.id})
        self._reserved_ids.update((p10.id, p11.id, p12.id, p13.id))
        self._select_by_tag(self.main_game, "p10")
        self.target = self._payment_target(p10)
        self.action = "Instant"
        self.shortcut = "1"
        self.caption = "Restore liquidity, then check the settlement record against the audit log."
        self._record_trace("liquidity_start", liquidity=self.main_game.liquidity)

    def _step_liquidity_drain_1(self):
        p10 = self._select_by_tag(self.main_game, "p10")
        self._assert(p10 is not None and self.main_game.route(Route.INSTANT), "liquidity_drain_1", "route p10 failed")
        self._record_trace("liquidity_drain_1", liquidity=self.main_game.liquidity)

    def _step_liquidity_drain_mismatch(self):
        p11 = self._select_by_tag(self.main_game, "p11")
        self._assert(p11 is not None and self.main_game.route(Route.INSTANT), "liquidity_drain_mismatch", "route p11 failed")
        self._record_trace("liquidity_drain_mismatch", payment_id=p11.id, liquidity=self.main_game.liquidity)

    def _step_liquidity_drain_3(self):
        p12 = self._select_by_tag(self.main_game, "p12")
        self._assert(p12 is not None and self.main_game.route(Route.INSTANT), "liquidity_drain_3", "route p12 failed")
        self._record_trace("liquidity_drain_3", liquidity=self.main_game.liquidity)

    def _step_liquidity_drain_4(self):
        p13 = self._select_by_tag(self.main_game, "p13")
        self._assert(p13 is not None and self.main_game.route(Route.INSTANT), "liquidity_drain_4", "route p13 failed")
        self._record_trace("liquidity_drain_4", liquidity=self.main_game.liquidity)

    def _step_liquidity_highlight_rebalance(self):
        self._assert(self.main_game.liquidity < 90, "liquidity_highlight_rebalance", "liquidity not strained")
        self.target = {"type": "control", "id": "liquidity"}
        self.action = "Rebalance liquidity"
        self.shortcut = "V"
        self._record_trace("liquidity_highlight_rebalance", liquidity=self.main_game.liquidity)

    def _step_liquidity_rebalance(self):
        budget_before = self.main_game.budget
        ok = self.main_game.rebalance_liquidity()
        self._assert(ok, "liquidity_rebalance", "rebalance_liquidity failed")
        self.target = {"type": "control", "id": "liquidity"}
        self.action = "Rebalance liquidity"
        self.shortcut = "V"
        self.caption = "Liquidity restored to 100%. Next, reconcile the ledger mismatch."
        self._record_trace(
            "liquidity_rebalance",
            liquidity=self.main_game.liquidity,
            cost=budget_before - self.main_game.budget,
        )

    def _step_liquidity_select_mismatch(self):
        p11 = self._select_by_tag(self.main_game, "p11")
        self._assert(p11 is not None and p11.state == "MISMATCH", "liquidity_select_mismatch", "p11 not MISMATCH")
        self.target = self._payment_target(p11)
        self.action = "Check status"
        self.shortcut = "C"
        self._record_trace("liquidity_select_mismatch", payment_id=p11.id, state=p11.state)

    def _step_liquidity_check_mismatch(self):
        p11 = self._select_by_tag(self.main_game, "p11")
        self._assert(p11 is not None and p11.state == "MISMATCH", "liquidity_check_mismatch", "p11 not MISMATCH")
        ok = self.main_game.check()
        self._assert(ok, "liquidity_check_mismatch", "reconcile check failed")
        self.target = self._payment_target(p11)
        self.action = "Check status"
        self.shortcut = "C"
        self._record_trace("liquidity_check_mismatch", payment_id=p11.id)

    def _step_liquidity_open_audit(self):
        self._assert(self.main_game.reconciled >= 1, "liquidity_open_audit", "mismatch not reconciled")
        self.panel = "audit"
        self._game_frozen = True
        self.target = {"type": "audit", "id": "log"}
        self.action = "Audit log"
        self.shortcut = "A"
        self.caption = "The audit log confirms liquidity recovery and ledger reconciliation."
        self._record_trace("liquidity_open_audit", reconciled=self.main_game.reconciled, log_entries=len(self.main_game.log))

    def _step_liquidity_close_audit(self):
        self.panel = "queue"
        self._game_frozen = False
        self.target = None
        self.action = None
        self.shortcut = None
        self._record_trace("liquidity_close_audit")

    # --- Chapter 9 (80-86): Overlapping Incidents & DLQ Recovery ---
    def _step_dlq_start(self):
        self.main_game.start_event("surge", duration=55)
        self.main_game._activate_incident("lag", 55, primary=False)
        p14 = self.main_game.inject_payment(source="ATM", cents=19500, urgent=True, sla_ticks=14)
        p15 = self.main_game.inject_payment(source="MOB", cents=31000, urgent=True, sla_ticks=200)
        self._payments.update({"p14": p14.id, "p15": p15.id})
        self._reserved_ids.update((p14.id, p15.id))
        self._select_by_tag(self.main_game, "p14")
        self.target = self._payment_target(p14)
        self.action = None
        self.shortcut = None
        self.caption = "The dead-letter queue holds payments that need recovery."
        self._record_trace("dlq_start", active_incidents=len(self.main_game.active_incidents()), dlq_payment_id=p14.id)

    def _step_dlq_highlight_recover(self):
        self._assert(len(self.main_game.dlq) >= 1, "dlq_highlight_recover", "DLQ empty")
        self._assert(len(self.main_game.active_incidents()) >= 2, "dlq_highlight_recover", "expected overlapping incidents")
        self.target = {"type": "control", "id": "dlq"}
        self.action = "Recover DLQ"
        self.shortcut = "E"
        self._record_trace("dlq_highlight_recover", dlq_count=len(self.main_game.dlq))

    def _step_dlq_recover(self):
        ok = self.main_game.recover_dlq()
        self._assert(ok, "dlq_recover", "recover_dlq failed")
        p14 = self._select_by_tag(self.main_game, "p14")
        self._assert(p14 is not None and p14.from_dlq, "dlq_recover", "recovered item not in queue")
        self.target = self._payment_target(p14)
        self.action = "Recover DLQ"
        self.shortcut = "E"
        self.caption = "Recovered payment returns to the queue with a grace SLA for routing."
        self._record_trace("dlq_recover", payment_id=p14.id, dlq_recovered=self.main_game.dlq_recovered)

    def _step_dlq_route_recovered(self):
        p14 = self._select_by_tag(self.main_game, "p14")
        self._assert(p14 is not None and self.main_game.route(Route.INSTANT), "dlq_route_recovered", "route recovered p14 failed")
        self.target = {"type": "lane", "id": "INSTANT"}
        self.action = "Instant"
        self.shortcut = "1"
        self._record_trace("dlq_route_recovered", payment_id=p14.id)

    def _step_dlq_route_other(self):
        p15 = self._select_by_tag(self.main_game, "p15")
        if p15 is not None and self.main_game.available(Route.INSTANT):
            self.main_game.route(Route.INSTANT)
        self._record_trace("dlq_route_other")

    # --- Chapter 10 (86-90): Sample Operational Report ---
    def _step_report_show(self):
        self._game_frozen = True
        self.panel = "report"
        self.report = self._build_sample_report()
        self.target = {"type": "metric", "id": "grade"}
        self.action = None
        self.shortcut = None
        self.caption = "The shift report summarizes routing accuracy and service availability."
        self._record_trace("report_show", grade=self.report["report"]["grade"], score=self.report["score"])

    def _step_report_highlight_accuracy(self):
        self.target = {"type": "metric", "id": "accuracy"}
        self._record_trace("report_highlight_accuracy")

    def _step_report_highlight_availability(self):
        self.target = {"type": "metric", "id": "availability"}
        self._record_trace("report_highlight_availability")

    def _build_sample_report(self) -> dict:
        g = self.main_game
        rep = g.shift_report()
        table_rows = [
            ("Score", f"{g.score:,}", "Accuracy", f"{g.accuracy:.1f}%"),
            ("Best combo", f"x{g.best_combo}", "Availability", f"{g.availability:.1f}%"),
            ("Approved", str(g.approved), "Correct", str(g.correct)),
            ("Review", str(g.reviewed), "Wrong", str(g.wrong)),
            ("Rejected", str(g.rejected), "Missed", str(g.missed)),
            ("Unresolved", str(len(g.queue) + g.in_transit), "Processed value", f"{g.completed_value/100:,.2f} CR"),
            ("Incidents resolved", str(g.recovered), "Checks", str(g.checked)),
            ("Failovers", str(g.failovers), "Retries", str(g.retries)),
            ("Breakers", str(g.breakers_tripped), "DLQ recovered", str(g.dlq_recovered)),
            ("Upgrades", str(sum(g.upgrades)), "Reconciled", str(g.reconciled)),
        ]
        return {
            "label": "Demo results \u2022 Not saved",
            "title": "DEMO COMPLETE" if self.elapsed_ticks >= self.duration_ticks else "SAMPLE SHIFT REPORT",
            "score": g.score,
            "accuracy": round(g.accuracy, 1),
            "availability": round(g.availability, 1),
            "best_combo": g.best_combo,
            "incidents_resolved": g.recovered,
            "incidents_total": g.incidents,
            "table_rows": table_rows,
            "report": rep,
        }

    def detail_snapshot(self, shift_token: str = "demo") -> dict | None:
        if self.panel != "details" or self.opened_id is None:
            return None
        return build_payment_detail(self.active_game, self.opened_id, shift_token, read_only=True)

    def payload(self) -> dict:
        """Common structured demo playback payload nested under top-level `demo`."""
        return {
            "state": self.state,
            "elapsed_ticks": self.elapsed_ticks,
            "duration_ticks": self.duration_ticks,
            "chapter": self.chapter,
            "chapter_title": self.chapter_title,
            "caption": self.caption,
            "action": self.action,
            "shortcut": self.shortcut,
            "target": dict(self.target) if self.target is not None else None,
            "panel": self.panel,
            "example_label": self.example_label,
            "paused_reason": self.paused_reason,
            "error_message": self.error_message,
            "report": self.report,
        }
