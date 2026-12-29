"""Payment Rush: deterministic arcade simulation of fictional payment operations."""
from collections import deque
from dataclasses import dataclass
from enum import Enum
import math
import random

from .payment_details import (
    POLICY_EXPLANATIONS,
    RULESETS,
    PaymentRecord,
    PaymentRecordStore,
    format_payment_id,
    generate_identity,
    status_label_for,
)

TICKS = 10
DEBRIEF_EVENT_CAP = 80

_DEBRIEF_SUMMARIES = {
    "reviewed": "Sent for review.",
    "rejected": "Rejected.",
    "unknown": "Acknowledgement timed out. Settlement unconfirmed.",
    "mismatch": "Ledger discrepancy reported.",
    "retry_ready": "Check confirmed NOT SETTLED. Ready to retry.",
    "dlq_recovered": "Returned from the recovery queue.",
    "liquidity_rebalanced": "Liquidity rebalanced.",
}

POLICY_STRIP = "Repeat \u2192 4 Reject \u00b7 Risk \u2192 3 Review \u00b7 Urgent \u2192 1 Instant \u00b7 Otherwise \u2192 2 Standard"
POLICY_STRIP_ASCII = "Repeat -> 4 Reject | Risk -> 3 Review | Urgent -> 1 Instant | Otherwise -> 2 Standard"
POLICY_STRIP_COMPACT = "Repeat 4 > Risk 3 > Urgent 1 > Else 2"

STATE_HINTS = {
    "NEW": ("Choose a route", "1-4"),
    "UNKNOWN": ("Settlement unconfirmed", "C Check status"),
    "MISMATCH": ("Ledger mismatch", "C Reconcile"),
    "CHECK": ("Checking...", "Wait or select another"),
    "RECONCILE": ("Reconciling...", "Wait or select another"),
    "RETRY": ("Confirmed unsettled", "R Retry"),
}
EMPTY_QUEUE_HINT = ("Queue clear. Waiting for payments.", "None")


def selected_hint(payment):
    """Return (hint, permitted_action) for the currently selected payment or empty queue."""
    if payment is None:
        return EMPTY_QUEUE_HINT
    return STATE_HINTS.get(payment.state, ("Wait or select another", "None"))


def deadline_metrics(remaining_ticks, total_sla_ticks, held=False, cells=6):
    """Compute canonical deadline display values shared by terminal and browser."""
    rem = max(0, int(remaining_ticks))
    total = max(1, int(total_sla_ticks))
    seconds = (rem + TICKS - 1) // TICKS
    fraction = max(0.0, min(1.0, rem / total))
    filled = min(cells, math.ceil(cells * fraction)) if rem > 0 else 0
    urgency = "bad" if rem <= 30 else "warn" if rem <= 60 else "normal"
    return {
        "remaining_ticks": rem,
        "total_sla_ticks": total,
        "remaining_seconds": seconds,
        "fraction": fraction,
        "filled_cells": filled,
        "total_cells": cells,
        "urgency": urgency,
        "held": bool(held),
    }

class Route(str, Enum):
    INSTANT = "INSTANT"
    STANDARD = "STANDARD"
    REVIEW = "REVIEW"
    REJECT = "REJECT"

LANES = (Route.INSTANT, Route.STANDARD, Route.REVIEW)
DIFFICULTIES = {"easy": (32, 180, 7), "normal": (24, 145, 5), "hard": (17, 120, 4)}
OPERATIONS_DIFFICULTIES = {"easy": (65, 350, 7), "normal": (50, 250, 5), "hard": (35, 180, 4)}
PLAYABLE_MODES = ("arcade", "career", "sandbox")
HISTORICAL_MODES = ("survival", "incident", "daily")
ALL_RECORD_MODES = PLAYABLE_MODES + HISTORICAL_MODES
MODES = PLAYABLE_MODES
MENU_ENTRIES = (
    {
        "key": "1",
        "id": "arcade",
        "label": "Arcade",
        "description": "Route payments and handle incidents in 90 seconds.",
        "kind": "play",
    },
    {
        "key": "2",
        "id": "career",
        "label": "Career",
        "description": "Complete eight missions from Junior Operator to CTO.",
        "kind": "play",
    },
    {
        "key": "3",
        "id": "sandbox",
        "label": "Sandbox",
        "description": "Practice without a time limit or integrity loss.",
        "kind": "play",
    },
    {
        "key": "4",
        "id": "demo",
        "label": "Watch Demo",
        "description": "Watch an automated shift in 90 seconds.",
        "kind": "watch",
    },
)
MISSIONS = (
    ("Junior Operator", "Learn regular and urgent routing.", 1),
    ("Payment Specialist", "Balance multiple incoming channels.", 2),
    ("Fraud Analyst", "Repeated references and risk alerts take priority.", 3),
    ("Integration Engineer", "Check unknown API outcomes before retrying.", 4),
    ("System Analyst", "Consumer lag and traffic surges strain the broker.", 5),
    ("Incident Commander", "Contain gateway outages with backup or circuit breakers.", 6),
    ("Payment Architect", "Balance liquidity, reconciliation, audits and upgrades.", 7),
    ("CTO", "Survive the multi-incident boss wave at peak throughput.", 8),
)
MISSION_OBJECTIVES = {
    1: {"min_accuracy": 85.0, "max_avg_latency": 5.5, "min_availability": 95.0,
        "summary": "Master urgent & regular routing"},
    2: {"min_accuracy": 88.0, "max_avg_latency": 5.0, "min_availability": 95.0,
        "summary": "Balance multi-channel traffic"},
    3: {"min_accuracy": 90.0, "max_avg_latency": 5.0, "min_availability": 95.0,
        "summary": "Block repeat references & review risk alerts"},
    4: {"min_accuracy": 90.0, "max_avg_latency": 5.5, "min_availability": 92.0,
        "summary": "Resolve unknown API outcomes safely"},
    5: {"min_accuracy": 90.0, "max_avg_latency": 5.5, "min_availability": 90.0,
        "summary": "Contain broker consumer lag & traffic surges"},
    6: {"min_accuracy": 90.0, "max_avg_latency": 5.5, "min_availability": 88.0,
        "summary": "Recover failed gateways via failover or circuit breaker"},
    7: {"min_accuracy": 92.0, "max_avg_latency": 5.2, "min_availability": 90.0,
        "summary": "Manage liquidity, reconciliation & clean audits"},
    8: {"min_accuracy": 92.0, "max_avg_latency": 5.5, "min_availability": 85.0,
        "summary": "Survive the CTO multi-incident boss wave"},
}
MODE_OBJECTIVES = {
    "arcade": {"min_accuracy": 90.0, "max_avg_latency": 5.0, "min_availability": 90.0,
               "summary": "Keep accuracy, latency and availability on target"},
    "sandbox": {"min_accuracy": 85.0, "max_avg_latency": 6.0, "min_availability": 85.0,
                "summary": "Practice routing, failover, breakers and recovery"},
}
UPGRADES = (
    ("Processor", 220, "Faster processing & lower broker lag"),
    ("Queue", 180, "+4 broker & queue slots"),
    ("Backup", 260, "Free/fast failover; shorter outages"),
    ("Observability", 200, "Faster status checks, reconciliation & SLA"),
)
EVENTS = ("gateway", "timeout", "surge", "lag", "database", "liquidity", "audit", "reconcile")
SOURCES = ("MOB", "WEB", "ATM", "API")
EVENT_DESCRIPTIONS = {
    "gateway": "Gateway unavailable. F activates backup; B isolates lane.",
    "timeout": "API acknowledgements lost. Check UNKNOWN with C before retrying.",
    "surge": "Peak traffic! More arrivals than usual.",
    "lag": "Consumer lag: broker backlog slows standard processing.",
    "database": "Review datastore unavailable. F activates backup; B isolates lane.",
    "liquidity": "Settlement liquidity constrained; V rebalances capacity.",
    "audit": "Audit wave: keep the routing log clean.",
    "reconcile": "Ledger sync drift. Reconcile MISMATCH with C before retrying.",
}
INCIDENT_LABELS = {
    "gateway": "Gateway outage", "database": "Datastore outage",
    "timeout": "API timeout", "surge": "Traffic surge", "lag": "Broker lag",
    "liquidity": "Liquidity", "audit": "Audit", "reconcile": "Ledger drift",
}

@dataclass
class Payment:
    id: int
    reference: str
    cents: int
    source: str
    urgent: bool
    risk: bool
    duplicate: bool
    created: int
    deadline: int
    state: str = "NEW"
    route_used: Route | None = None
    outcome_settled: bool = False
    check_until: int = 0
    from_dlq: bool = False
    held_ticks: int = 0
    attempts: int = 0
    pre_check_state: str | None = None
    last_flight_unknown: bool = False
    dlq_source_state: str | None = None
    has_outcome_data: bool = True

    @property
    def route(self):
        return Route.REJECT if self.duplicate else Route.REVIEW if self.risk else Route.INSTANT if self.urgent else Route.STANDARD

@dataclass
class Flight:
    payment: Payment
    lane: Route
    start: int
    due: int
    unknown: bool = False
    via_backup: bool = False

@dataclass
class DlqItem:
    payment: Payment
    reason: str
    added: int
    expires: int

class Game:
    """One run. Time is virtual, and each simulated operation is serialized."""
    def __init__(self, mode="arcade", difficulty="normal", seed=None, stage=1, sandbox=None, ruleset="standard"):
        if mode not in PLAYABLE_MODES or difficulty not in DIFFICULTIES:
            raise ValueError("Invalid mode or difficulty")
        if ruleset not in RULESETS:
            raise ValueError("Invalid ruleset")
        if ruleset == "operations" and mode != "arcade":
            raise ValueError("Operations ruleset is only available in Arcade mode.")
        self.mode, self.difficulty, self.stage = mode, difficulty, max(1, min(8, stage))
        self.ruleset = ruleset
        self.seed = seed if seed is not None else random.SystemRandom().randrange(2**32)
        self.rng = random.Random(self.seed)
        self.event_rng = random.Random(self.seed ^ 0xA17E)
        diff_table = OPERATIONS_DIFFICULTIES if ruleset == "operations" else DIFFICULTIES
        self.interval, self.deadline, self.max_health = diff_table[difficulty]
        self.tick, self.remainder = 0, 0.0
        self.ended = False
        self.duration = {"arcade": 900, "career": 600, "sandbox": None}[mode]
        self.sandbox = sandbox or {}
        self.interval = self.sandbox.get("interval_ticks", self.interval) if mode == "sandbox" else self.interval
        self.sandbox_incidents = self.sandbox.get("incidents", True)
        self._suppress_random_arrivals = bool(mode == "sandbox" and self.sandbox.get("suppress_random_arrivals", False))
        self._suppress_random_incidents = bool(mode == "sandbox" and self.sandbox.get("suppress_random_incidents", False))
        self._forced_outcomes: dict[int, dict] = {}
        self.health = self.max_health
        self.score = self.combo = self.best_combo = self.correct = self.wrong = self.missed = 0
        self.completed_value = self.approved = self.rejected = self.reviewed = 0
        self.recovered = self.checked = self.retries = self.failovers = self.incidents = self.total_latency = 0
        self.breakers_tripped = self.dlq_recovered = self.reconciled = self.liquidity_rebalances = self.cascades = 0
        if mode == "sandbox" and "initial_budget" in self.sandbox:
            self.budget = int(self.sandbox["initial_budget"])
        else:
            self.budget = 300 if mode != "sandbox" else 9999
        self.upgrades = [0, 0, 0, 0]
        self.queue, self.flights, self.log = [], [], []
        self.dlq: list[DlqItem] = []
        self.references, self.settled_refs, self.closed_ids = [], set(), set()
        self.record_store = PaymentRecordStore()
        self.selection, self.serial = 0, 0
        self.next_arrival = self.interval
        self.next_incident = 180
        self.event, self.event_until, self.down_lane = "", 0, None
        self.active_events: dict[str, int] = {}
        self.event_started: dict[str, int] = {}
        self.event_causes: dict[str, str] = {}
        self.event_lanes: dict[str, Route] = {}
        self.cascaded_from: set[str] = set()
        self.boss_triggered = False
        self.boss_active = False
        self.failover_until = 0
        self.breaker_lane: Route | None = None
        self.breaker_until = 0
        self.breaker_cooldown_until = 0
        self.liquidity = 100
        self.max_liquidity = 100
        self.outage_ticks = 0
        self.peak_queue = 0
        self.audit_baseline = 0
        self.cooldowns = {r: 0 for r in LANES}
        self.events: list[dict] = []
        self.event_seq = 0
        self._debrief_rows: deque[tuple[int, str]] = deque(maxlen=DEBRIEF_EVENT_CAP)
        self._debrief_omitted = 0
        self.error_counts = {
            "repeat": 0,
            "risk": 0,
            "urgent": 0,
            "standard": 0,
            "expired_queue": 0,
            "expired_flight": 0,
            "overflow": 0,
            "unknown_expired": 0,
            "mismatch_expired": 0,
        }
        self.message, self.message_type = (
            "Open a payment with Enter or click to inspect before routing."
            if ruleset == "operations"
            else "Select a payment; press 1-4 to send it.",
            "info",
        )
        if not (mode == "sandbox" and self.sandbox.get("initial_spawn") is False):
            self.spawn()

    def _live_record_ids(self):
        return (
            {p.id for p in self.queue}
            | {f.payment.id for f in self.flights}
            | {item.payment.id for item in self.dlq}
        )

    def _ensure_record(self, p):
        """Return the shift PaymentRecord for p, synthesizing one deterministically for fixture payments."""
        rec = self.record_store.get(p.id)
        if rec is not None:
            return rec
        orig = self.record_store.get_original(p.reference) if p.duplicate else None
        exact = bool(p.duplicate and self.ruleset == "operations" and orig is not None)
        identity = orig.identity if exact else generate_identity(self.seed, p.id, p.risk)
        if not p.duplicate:
            self.record_store.register_original(p.id, p.reference, p.cents, p.source, p.urgent, p.risk, identity)
        rec = PaymentRecord(
            id=p.id,
            reference=p.reference,
            cents=p.cents,
            source=p.source,
            urgent=p.urgent,
            risk=p.risk,
            duplicate=p.duplicate,
            created_tick=p.created,
            identity=identity,
            prior_match_id=orig.id if orig is not None else None,
            prior_match_cents=orig.cents if orig is not None else None,
            prior_match_exact=exact,
            attempts=p.attempts,
            last_lane=p.route_used.value if p.route_used else None,
            last_activity_tick=p.created,
        )
        rec.add_event(p.created, "received", detail="Received")
        if p.duplicate or p.risk:
            parts = []
            if p.duplicate:
                parts.append("Matching earlier reference")
            if p.risk and identity.risk_finding:
                parts.append(identity.risk_finding)
            rec.add_event(p.created, "findings", detail="; ".join(parts))
        self.record_store.add(rec)
        return rec

    def get_record(self, payment_id):
        """Resolve a shift PaymentRecord by integer payment ID, synthesizing if currently live."""
        rec = self.record_store.get(payment_id)
        if rec is not None:
            return rec
        for p in self.queue:
            if p.id == payment_id:
                return self._ensure_record(p)
        for f in self.flights:
            if f.payment.id == payment_id:
                return self._ensure_record(f.payment)
        for item in self.dlq:
            if item.payment.id == payment_id:
                return self._ensure_record(item.payment)
        return None

    def _emit(self, kind, **data):
        self.event_seq += 1
        entry = {"seq": self.event_seq, "tick": self.tick, "kind": kind}
        entry.update(data)
        self.events.append(entry)
        if len(self.events) > 160:
            del self.events[:-120]
        if self.mode in ("arcade", "career"):
            self._record_debrief_event(kind, data)

    @property
    def debrief_available(self):
        return self.mode in ("arcade", "career") and self.over and not self.ended

    def debrief(self):
        """Read the retained (tick, summary) pairs and count of earlier omissions."""
        if not self.debrief_available:
            return (), 0
        return tuple(self._debrief_rows), self._debrief_omitted

    def _add_debrief(self, summary, payment_id=None):
        if self.mode not in ("arcade", "career"):
            return
        if len(self._debrief_rows) == DEBRIEF_EVENT_CAP:
            self._debrief_omitted += 1
        if payment_id is not None:
            summary = f"{format_payment_id(payment_id)} {summary}"
        self._debrief_rows.append((self.tick, summary))

    def _record_debrief_event(self, kind, data):
        summary = _DEBRIEF_SUMMARIES.get(kind)
        if kind == "dispatched":
            action = "Retry sent" if data["retry"] else "Routed"
            backup = " (backup)" if data["via_backup"] else ""
            summary = f"{action} via {data['lane']}{backup}."
        elif kind == "settled":
            summary = f"Settled via {data['lane']}."
        elif kind == "check_started":
            summary = "Ledger reconciliation started." if data["reconcile"] else "Status check started."
        elif kind == "failover_activated":
            summary = f"Backup activated for {data['lane']}."
        elif kind == "breaker_tripped":
            summary = f"Circuit breaker isolated {data['lane']}."
        elif kind == "breaker_reset":
            summary = f"Circuit breaker released {data['lane']}."
        elif kind == "incident_resolved":
            summary = f"{data['label']} ended."
        if summary is not None:
            self._add_debrief(summary, data.get("payment_id"))

    @property
    def time(self): return self.tick / TICKS
    @property
    def level(self):
        if self.mode == "career": return self.stage
        return min(8, 1 + self.tick // 115)
    @property
    def over(self): return self.ended or (self.health == 0 and self.mode != "sandbox") or (self.duration is not None and self.tick >= self.duration)
    @property
    def won(self): return self.duration is not None and self.tick >= self.duration and self.health > 0
    @property
    def accuracy(self):
        n = self.correct + self.wrong + self.missed
        return 100 * self.correct / n if n else 100.0
    @property
    def availability(self):
        if self.tick <= 0:
            return 100.0
        return max(0.0, 100.0 * (self.tick - self.outage_ticks) / self.tick)
    @property
    def queue_limit(self): return 8 + 4 * self.upgrades[1]
    @property
    def selected(self):
        return self.queue[self.selection] if self.queue else None
    @property
    def in_transit(self): return len(self.flights)
    @property
    def remaining(self): return None if self.duration is None else max(0, self.duration - self.tick)
    @property
    def avg_latency(self): return self.total_latency / self.correct / TICKS if self.correct else 0
    @property
    def failover_cost(self): return 0 if self.upgrades[2] else 35
    @property
    def liquidity_rebalance_cost(self): return 25
    @property
    def broker_utilization(self):
        return min(100, int(round(100 * len(self.queue) / max(1, self.queue_limit))))
    @property
    def broker_consumer_lag(self):
        base = 18 if self.has_event("lag") else 0
        pressure = 4 if len(self.queue) >= max(4, self.queue_limit - 2) else 0
        reduced = max(0, base + pressure - self.upgrades[0] * 3) if (base or pressure) else 0
        return reduced / TICKS
    @property
    def broker_status(self):
        if self.has_event("lag") or self.broker_utilization >= 80:
            return "CONGESTED"
        if self.broker_utilization >= 55 or len(self.dlq) > 0:
            return "BACKLOG"
        return "HEALTHY"
    @property
    def liquidity_status(self):
        if self.liquidity < 25:
            return "CRITICAL"
        if self.liquidity < 55 or self.has_event("liquidity"):
            return "STRAINED"
        return "HEALTHY"

    def has_event(self, name):
        return self.active_events.get(name, 0) > self.tick

    def active_incidents(self):
        """Return active incidents ordered with primary incident first."""
        items = []
        ordered = []
        if self.event and self.has_event(self.event):
            ordered.append(self.event)
        for name in self.active_events:
            if name not in ordered and self.active_events[name] > self.tick:
                ordered.append(name)
        for name in ordered:
            until = self.active_events[name]
            lane = self.event_lanes.get(name)
            if lane is None and name in ("gateway", "database"):
                lane = self.down_lane
            state = self.lane_state(lane) if lane else None
            label = INCIDENT_LABELS.get(name, name.title())
            short_label = "Surge" if name == "surge" else label
            message = self._event_text(name)
            if lane:
                label = f"{lane.value.title()} {label.lower()}"
                short_lane = "Std" if lane == Route.STANDARD else lane.value.title()
                service = f"{short_lane} DB" if name == "database" else short_lane
                short_label = f"{service} {state.lower()}" if self._lane_down_active(lane) else label
                if not self._lane_down_active(lane):
                    message = f"Outage reported earlier. Current lane status: {state.lower()}."
                if state == "BACKUP":
                    message = "Backup active. Traffic can use the backup lane."
                elif state == "ISOLATED":
                    message = "Breaker open. Buffered payment deadlines are held."
            items.append({
                "event": name,
                "label": label,
                "short_label": short_label,
                "remaining_ticks": max(0, until - self.tick),
                "remaining_seconds": max(0, (until - self.tick + TICKS - 1) // TICKS),
                "down_lane": lane.value if lane else None,
                "cause": self.event_causes.get(name),
                "mitigated": state in ("BACKUP", "ISOLATED"),
                "unmitigated_outage": state == "DOWN",
                "message": message,
            })
        return items

    def recovery_options(self):
        """Read-only infrastructure controls shared by both editions."""
        def option(key, label, cost, show, status, reason):
            return {
                "key": key, "label": label, "cost": cost, "show": bool(show),
                "enabled": not self.over and not status, "status": status, "reason": reason,
            }

        outage = bool(self.down_lane and self._lane_down_active(self.down_lane))
        cost = self.failover_cost
        if not outage:
            status, reason = "idle", "No failed gateway needs backup."
        elif self.failover_until > self.tick:
            status, reason = "active", f"Backup already active for {self.down_lane.value}."
        elif self.budget < cost:
            status, reason = "low CR", f"Needs {cost} CR ({cost - self.budget} more)."
        else:
            price = "free" if cost == 0 else f"{cost} CR"
            status, reason = "", f"Activate {price} backup for {self.down_lane.value}."
        backup = option("F", "Backup", cost, outage, status, reason)

        target = self._breaker_target()
        cooldown = (self.breaker_cooldown_until - self.tick + TICKS - 1) // TICKS
        if self.breaker_lane and self.breaker_until > self.tick:
            status, reason = "SLA held", f"Breaker isolating {self.breaker_lane.value}; buffered deadlines held."
        elif cooldown > 0:
            status, reason = f"wait {cooldown}s", f"Breaker cooling down ({cooldown}s)."
        elif target:
            status, reason = "", f"Isolate {target.value}; holds buffered deadlines."
        else:
            status, reason = "idle", "No degraded lane needs a circuit breaker."
        breaker = option("B", "Breaker", 0, status != "idle", status, reason)

        if not self.dlq:
            status, reason = "empty", "Dead-letter queue is empty."
        elif len(self.queue) >= self.queue_limit:
            status, reason = "queue full", "Queue full: clear a payment first."
        else:
            status, reason = "", f"Recover the oldest of {len(self.dlq)} failed payments."
        dlq = option("E", "DLQ", 0, self.dlq, status, reason)

        cost = self.liquidity_rebalance_cost
        if self.liquidity >= 90:
            status, reason = "healthy", "Settlement liquidity is healthy."
        elif self.budget < cost:
            status, reason = "low CR", f"Needs {cost} CR ({cost - self.budget} more)."
        else:
            status, reason = "", f"Restore liquidity to 100% ({cost} CR)."
        liquidity = option("V", "Liquidity", cost, self.has_event("liquidity") or self.liquidity < 55, status, reason)
        return {"failover": backup, "breaker": breaker, "dlq": dlq, "rebalance": liquidity}

    def _event_text(self, name):
        if name == "gateway":
            lane = self.down_lane.value if self.down_lane else "Standard"
            return f"{lane} gateway DOWN. F activates backup; B isolates."
        return EVENT_DESCRIPTIONS.get(name, f"{name} incident active.")

    def clamp(self): self.selection = max(0, min(self.selection, len(self.queue) - 1))

    def move(self, offset):
        if self.queue: self.selection = (self.selection + offset) % len(self.queue)

    def notify(self, message, kind="info"):
        self.message, self.message_type = message, kind
        if kind != "info":
            self.log.insert(0, (self.tick, kind, message))
            del self.log[100:]

    def _park_dlq(self, p, reason):
        rec = self._ensure_record(p)
        if p.reference in self.settled_refs:
            rec.closed_kind = "duplicate_prevented"
            rec.closed_reason = f"{reason}; reference already settled."
            rec.last_result = "Duplicate prevented"
            rec.bump_revision()
            self.record_store.mark_closed(p.id, self._live_record_ids())
            return
        if any(item.payment.id == p.id for item in self.dlq):
            return
        if len(self.dlq) >= 5:
            evicted = self.dlq.pop(0)
            ev_rec = self._ensure_record(evicted.payment)
            if ev_rec.closed_kind == "dlq":
                ev_rec.closed_kind = "expired"
                ev_rec.closed_reason = f"{evicted.reason} \u00b7 Evicted from recovery queue"
                ev_rec.last_result = "Expired"
                ev_rec.bump_revision()
            self.record_store.mark_closed(evicted.payment.id, self._live_record_ids())
        self.dlq.append(DlqItem(p, reason, self.tick, self.tick + 120))
        self._emit("dlq_added", payment_id=p.id, reference=p.reference, reason=reason, dlq_count=len(self.dlq))

    def penalty(self, message, missed=False, payment=None):
        if self.mode != "sandbox": self.health = max(0, self.health - 1)
        self.score = max(0, self.score - 35)
        self.combo = 0
        if missed: self.missed += 1
        else: self.wrong += 1
        self.notify(message, "bad")
        self._emit(
            "penalty",
            payment_id=payment.id if payment else None,
            reference=payment.reference if payment else None,
            reason=message,
            missed=missed,
            points=-35,
        )

    def spawn(self):
        # Consume the same arrival sequence even when a queue is full.
        self.serial += 1
        # First two career stages and the beginning of arcade ease new players in.
        complex_rules = self.level >= 2 or self.mode == "sandbox"
        dup = bool(complex_rules and self.references and self.rng.random() < .16)
        ref = self.rng.choice(self.references) if dup else f"{self.serial:06d}"
        if not dup: self.references.append(ref)
        drawn_cents = self.rng.randrange(1500, 960000)
        drawn_source = self.rng.choice(SOURCES)
        drawn_urgent = self.rng.random() < .46
        drawn_risk = complex_rules and self.rng.random() < .20

        orig = self.record_store.get_original(ref) if dup else None
        if dup and self.ruleset == "operations" and orig is not None:
            cents = orig.cents
            source = orig.source
            urgent = orig.urgent
            risk = orig.risk
            identity = orig.identity
            prior_match_exact = True
        else:
            cents = drawn_cents
            source = drawn_source
            urgent = drawn_urgent
            risk = drawn_risk
            identity = generate_identity(self.seed, self.serial, risk)
            prior_match_exact = False

        min_sla = 120 if self.ruleset == "operations" else 80
        sla_ticks = max(min_sla, self.deadline - (self.level - 1) * 5) + self.upgrades[3] * 25
        p = Payment(self.serial, ref, cents, source, urgent, risk, dup, self.tick, self.tick + sla_ticks)
        if not dup:
            self.record_store.register_original(p.id, ref, cents, source, urgent, risk, identity)

        rec = PaymentRecord(
            id=p.id,
            reference=ref,
            cents=cents,
            source=source,
            urgent=urgent,
            risk=risk,
            duplicate=dup,
            created_tick=self.tick,
            identity=identity,
            prior_match_id=orig.id if orig is not None else None,
            prior_match_cents=orig.cents if orig is not None else None,
            prior_match_exact=prior_match_exact,
            last_activity_tick=self.tick,
        )
        rec.add_event(self.tick, "received", detail="Received")
        if dup or risk:
            parts = []
            if dup:
                parts.append("Matching earlier reference")
            if risk and identity.risk_finding:
                parts.append(identity.risk_finding)
            rec.add_event(self.tick, "findings", detail="; ".join(parts))
        self.record_store.add(rec)

        if len(self.queue) >= self.queue_limit:
            self.closed_ids.add(p.id)
            p.dlq_source_state = "NEW"
            rec.closed_kind = "dlq"
            rec.closed_reason = "Queue overflow"
            rec.recovery_origin = "Queue overflow"
            rec.last_result = "Queue overflow"
            rec.add_event(self.tick, "overflow", detail="Queue overflow (parked in recovery queue)")
            rec.bump_revision()
            self._park_dlq(p, "Queue overflow")
            self.error_counts["overflow"] += 1
            self.penalty("Queue overflow: a payment was lost.", True, payment=p)
            self._add_debrief("Queue overflow.", p.id)
            return
        self.queue.append(p)
        self.peak_queue = max(self.peak_queue, len(self.queue))
        arrival_data = {"payment_id": p.id, "reference": p.reference, "source": p.source}
        if self.ruleset != "operations":
            arrival_data.update({"urgent": p.urgent, "risk": p.risk, "duplicate": p.duplicate})
        self._emit("arrival", **arrival_data)

    def inject_payment(
        self,
        source,
        cents,
        urgent=False,
        risk=False,
        duplicate=False,
        reference=None,
        sla_ticks=None,
        force_timeout=None,
        outcome_settled=None,
        force_mismatch=None,
        reconcile_settled=None,
    ):
        """Narrowly scoped fixture hook for deterministic showcase arrivals."""
        self.serial += 1
        ref = reference if reference is not None else f"{self.serial:06d}"
        if not duplicate and ref not in self.references:
            self.references.append(ref)
        orig = self.record_store.get_original(ref) if duplicate else None
        if duplicate and self.ruleset == "operations" and orig is not None:
            cents = orig.cents
            source = orig.source
            urgent = orig.urgent
            risk = orig.risk
            identity = orig.identity
            prior_match_exact = True
        else:
            identity = generate_identity(self.seed, self.serial, risk)
            prior_match_exact = False
        sla = int(sla_ticks) if sla_ticks is not None else (
            max(120 if self.ruleset == "operations" else 80, self.deadline - (self.level - 1) * 5) + self.upgrades[3] * 25
        )
        p = Payment(self.serial, ref, int(cents), source, bool(urgent), bool(risk), bool(duplicate), self.tick, self.tick + sla)
        if not duplicate:
            self.record_store.register_original(p.id, ref, p.cents, source, p.urgent, p.risk, identity)
        rec = PaymentRecord(
            id=p.id,
            reference=ref,
            cents=p.cents,
            source=source,
            urgent=p.urgent,
            risk=p.risk,
            duplicate=p.duplicate,
            created_tick=self.tick,
            identity=identity,
            prior_match_id=orig.id if orig is not None else None,
            prior_match_cents=orig.cents if orig is not None else None,
            prior_match_exact=prior_match_exact,
            last_activity_tick=self.tick,
        )
        rec.add_event(self.tick, "received", detail="Received")
        if p.duplicate or p.risk:
            parts = []
            if p.duplicate:
                parts.append("Matching earlier reference")
            if p.risk and identity.risk_finding:
                parts.append(identity.risk_finding)
            rec.add_event(self.tick, "findings", detail="; ".join(parts))
        self.record_store.add(rec)
        if any(v is not None for v in (force_timeout, outcome_settled, force_mismatch, reconcile_settled)):
            self._forced_outcomes[p.id] = {
                "timeout": force_timeout,
                "outcome_settled": outcome_settled,
                "mismatch": force_mismatch,
                "reconcile_settled": reconcile_settled,
            }
        if len(self.queue) >= self.queue_limit:
            self.closed_ids.add(p.id)
            p.dlq_source_state = "NEW"
            rec.closed_kind = "dlq"
            rec.closed_reason = "Queue overflow"
            rec.recovery_origin = "Queue overflow"
            rec.last_result = "Queue overflow"
            rec.add_event(self.tick, "overflow", detail="Queue overflow (parked in recovery queue)")
            rec.bump_revision()
            self._park_dlq(p, "Queue overflow")
            self.error_counts["overflow"] += 1
            self.penalty("Queue overflow: a payment was lost.", True, payment=p)
            self._add_debrief("Queue overflow.", p.id)
            return p
        self.queue.append(p)
        self.peak_queue = max(self.peak_queue, len(self.queue))
        arrival_data = {"payment_id": p.id, "reference": p.reference, "source": p.source}
        if self.ruleset != "operations":
            arrival_data.update({"urgent": p.urgent, "risk": p.risk, "duplicate": p.duplicate})
        self._emit("arrival", **arrival_data)
        return p

    def _lane_down_active(self, lane):
        if self.down_lane != lane:
            return False
        down_until = max(
            self.active_events.get("gateway", 0),
            self.active_events.get("database", 0),
            self.event_until if self.event in ("gateway", "database") else 0,
        )
        return down_until > self.tick

    def is_deadline_held(self, p):
        """Exact engine predicate for whether a payment's deadline is held under a circuit breaker."""
        if not (self.breaker_lane and self.breaker_until > self.tick):
            return False
        target = p.route if p.state == "NEW" else p.route_used
        return target == self.breaker_lane and p.state in ("NEW", "RETRY")

    def payment_deadline(self, p, cells=6):
        """Return canonical deadline metrics for a payment using engine ticks and held state."""
        rem = max(0, p.deadline - self.tick)
        total = max(1, (p.deadline - p.created) - p.held_ticks)
        return deadline_metrics(rem, total, held=self.is_deadline_held(p), cells=cells)

    def available(self, lane):
        if lane == Route.REJECT: return True
        if self.breaker_lane == lane and self.breaker_until > self.tick: return False
        if self.cooldowns[lane] > self.tick: return False
        return not (self._lane_down_active(lane) and self.failover_until <= self.tick)

    def lane_state(self, lane):
        if self.breaker_lane == lane and self.breaker_until > self.tick:
            return "ISOLATED"
        if self._lane_down_active(lane):
            return "BACKUP" if self.failover_until > self.tick else "DOWN"
        if self.has_event("lag") and lane == Route.STANDARD: return "SLOW"
        if self.liquidity < 25 and lane in (Route.INSTANT, Route.STANDARD): return "SLOW"
        return "BUSY" if not self.available(lane) else "OPEN"

    def finish(self, p, route):
        """One completion per request. A duplicate reference can never settle twice."""
        if p.id in self.closed_ids: return
        self.closed_ids.add(p.id)
        rec = self._ensure_record(p)
        if route in (Route.INSTANT, Route.STANDARD):
            if p.reference in self.settled_refs:
                rec.closed_kind = "duplicate_prevented"
                rec.closed_reason = f"Reference {p.reference} already settled; duplicate prevented."
                rec.last_lane = route.value
                rec.last_result = "Duplicate prevented"
                rec.add_event(self.tick, "discarded", lane=route.value, detail="Already settled; duplicate prevented")
                rec.bump_revision()
                self.record_store.mark_closed(p.id, self._live_record_ids())
                self.penalty(f"{p.reference} already settled; duplicate prevented.", payment=p)
                self._add_debrief("Duplicate settlement prevented.", p.id)
                return
            self.settled_refs.add(p.reference)
            self.record_store.mark_original_settled(p.reference)
            self.completed_value += p.cents
            self.approved += 1
            event_kind = "settled"
        elif route == Route.REJECT:
            self.rejected += 1
            event_kind = "rejected"
        else:
            self.reviewed += 1
            event_kind = "reviewed"
        self.correct += 1
        self.combo += 1
        self.best_combo = max(self.best_combo, self.combo)
        self.total_latency += self.tick - p.created
        points = 100 + min(60, (self.combo - 1)*5) + max(0, (p.deadline-self.tick)//5)
        self.score += points
        self.budget += 24
        rec.closed_kind = event_kind
        rec.closed_reason = None
        rec.last_lane = route.value
        rec.last_result = (
            f"Settled via {route.value}" if event_kind == "settled"
            else "Sent for review" if event_kind == "reviewed"
            else "Rejected"
        )
        rec.add_event(self.tick, event_kind, lane=route.value, detail=f"{rec.last_result} (+{points} pts)")
        rec.bump_revision()
        self.record_store.mark_closed(p.id, self._live_record_ids())
        self.notify(f"+{points}  #{p.reference} -> {route.value}  x{self.combo}", "good")
        self._emit(
            event_kind,
            payment_id=p.id,
            reference=p.reference,
            source=p.source,
            lane=route.value,
            points=points,
            combo=self.combo,
            credits=24,
            from_dlq=p.from_dlq,
        )

    def remove_selected(self):
        p = self.queue.pop(self.selection)
        self.clamp()
        return p

    def route(self, lane):
        p = self.selected
        if self.over or p is None: return False
        if p.state != "NEW":
            if p.state in ("CHECK", "RECONCILE"):
                self.notify("Check in progress.", "warn")
            else:
                self.notify("Use C to check UNKNOWN/MISMATCH, then R to retry RETRY-ready payments.", "warn")
            return False
        if lane != p.route:
            self.remove_selected()
            self.closed_ids.add(p.id)
            rec = self._ensure_record(p)
            rec.closed_kind = "wrong_choice"
            rec.closed_reason = f"Chosen {lane.value}; expected {p.route.value}."
            rec.chosen_disposition = lane.value
            rec.expected_disposition = p.route.value
            rec.policy_explanation = POLICY_EXPLANATIONS[p.route.value]
            rec.last_result = f"Incorrect disposition ({lane.value})"
            rec.add_event(
                self.tick,
                "wrong_choice",
                lane=lane.value,
                detail=f"Chose {lane.value}; expected {p.route.value}",
            )
            rec.bump_revision()
            self.record_store.mark_closed(p.id, self._live_record_ids())
            cat = {
                Route.REJECT: "repeat",
                Route.REVIEW: "risk",
                Route.INSTANT: "urgent",
                Route.STANDARD: "standard",
            }[p.route]
            self.error_counts[cat] += 1
            self.penalty(f"#{p.reference}: expected {p.route.value}.", payment=p)
            self._add_debrief(f"Incorrect route: chose {lane.value}, expected {p.route.value}.", p.id)
            return False
        if not self.available(lane):
            self.notify(f"{lane.value} unavailable. Select another payment, F backup, or B breaker.", "warn")
            return False
        self.remove_selected()
        self.send(p, lane)
        return True

    def send(self, p, lane, retry=False):
        rec = self._ensure_record(p)
        if lane == Route.REJECT:
            p.attempts += 1
            rec.attempts = p.attempts
            rec.last_lane = lane.value
            rec.add_event(self.tick, "dispatched", lane=lane.value, attempt=p.attempts, detail="Dispatched via REJECT")
            self.finish(p, lane)
            return
        latency = {Route.INSTANT: 12, Route.STANDARD: 19, Route.REVIEW: 16}[lane]
        if self.has_event("lag") and lane == Route.STANDARD: latency += 18
        if self.has_event("liquidity") and lane == Route.STANDARD: latency += 10
        if lane in (Route.INSTANT, Route.STANDARD):
            draw = (12 if lane == Route.INSTANT else 7) + (7 if self.has_event("liquidity") else 0)
            self.liquidity = max(0, self.liquidity - draw)
            if self.liquidity < 20:
                latency += 6
        latency = max(5, latency - 4*self.upgrades[0])
        self.cooldowns[lane] = self.tick + max(3, 7 - self.upgrades[0]*2)
        p.route_used = lane
        # An acknowledgement can be lost; the outcome is determined once, before status checking.
        forced = self._forced_outcomes.get(p.id)
        if forced and forced.get("timeout") is not None and not retry:
            unknown = bool(forced["timeout"]) and lane in (Route.INSTANT, Route.STANDARD) and self.has_event("timeout")
            if unknown:
                p.outcome_settled = bool(forced.get("outcome_settled", False))
        else:
            unknown = (not retry and lane in (Route.INSTANT, Route.STANDARD)
                       and self.has_event("timeout") and random.Random(f"{self.seed}:{p.id}:timeout").random() < .65)
            if unknown: p.outcome_settled = random.Random(f"{self.seed}:{p.id}:outcome").random() < .5
        p.last_flight_unknown = bool(unknown)
        p.has_outcome_data = True
        p.attempts += 1
        via_backup = bool(self._lane_down_active(lane) and self.failover_until > self.tick)
        p.state = "FLIGHT"
        due = self.tick + latency
        self.flights.append(Flight(p, lane, self.tick, due, unknown, via_backup))
        rec.attempts = p.attempts
        rec.last_lane = lane.value
        rec.last_result = f"Processing via {lane.value}"
        suffix = " (Backup)" if via_backup else ""
        rec.add_event(
            self.tick,
            "retry" if retry else "dispatched",
            lane=lane.value,
            attempt=p.attempts,
            detail=(f"Retry submitted via {lane.value}{suffix}" if retry else f"Dispatched via {lane.value}{suffix}"),
        )
        rec.bump_revision()
        self.notify(f"#{p.reference} sent to {lane.value}. Awaiting response.")
        self._emit(
            "dispatched",
            payment_id=p.id,
            reference=p.reference,
            source=p.source,
            lane=lane.value,
            retry=retry,
            via_backup=via_backup,
            start_tick=self.tick,
            due_tick=due,
        )

    def check(self):
        p = self.selected
        if self.over or p is None:
            self.notify("Select an UNKNOWN or MISMATCH payment before checking status.", "warn")
            return False
        if p.state in ("CHECK", "RECONCILE"):
            self.notify("Check in progress.", "warn")
            return False
        if p.state not in ("UNKNOWN", "MISMATCH"):
            self.notify("Select an UNKNOWN or MISMATCH payment before checking status.", "warn")
            return False
        self.checked += 1
        was_mismatch = p.state == "MISMATCH"
        p.pre_check_state = p.state
        p.state = "RECONCILE" if was_mismatch else "CHECK"
        p.check_until = self.tick + max(2, 10 - self.upgrades[3]*4)
        rec = self._ensure_record(p)
        rec.last_result = "Reconciling ledger" if was_mismatch else "Checking settlement"
        rec.add_event(
            self.tick,
            "check_started",
            lane=p.route_used.value if p.route_used else None,
            detail="Reconciling ledger" if was_mismatch else "Checking settlement status",
        )
        rec.bump_revision()
        self.notify(f"{'Reconciling ledger' if was_mismatch else 'Checking status'} for #{p.reference}...")
        self._emit(
            "check_started",
            payment_id=p.id,
            reference=p.reference,
            reconcile=was_mismatch,
            check_until=p.check_until,
        )
        return True

    def retry(self):
        p = self.selected
        if self.over or p is None:
            self.notify("Retry blocked: status must first confirm NOT SETTLED.", "warn")
            return False
        if p.state in ("CHECK", "RECONCILE"):
            self.notify("Check in progress.", "warn")
            return False
        if p.state in ("UNKNOWN", "MISMATCH"):
            self.notify("Check settlement before retrying.", "warn")
            return False
        if p.state != "RETRY":
            self.notify("Retry blocked: status must first confirm NOT SETTLED.", "warn")
            return False
        if not self.available(p.route_used):
            self.notify("Retry lane unavailable. Wait, fail over (F), or isolate (B).", "warn")
            return False
        self.remove_selected()
        self.retries += 1
        self.send(p, p.route_used, retry=True)
        return True

    def failover(self):
        if self.over or not self.down_lane or self.failover_until > self.tick:
            self.notify("No active gateway needs failover.", "info")
            return False
        if self.budget < self.failover_cost:
            self.notify("Not enough credits for backup routing.", "warn")
            return False
        self.budget -= self.failover_cost
        down_until = max(
            self.active_events.get("gateway", 0),
            self.active_events.get("database", 0),
            self.event_until,
        )
        self.failover_until = down_until
        if self.breaker_lane == self.down_lane:
            self.breaker_lane, self.breaker_until = None, 0
            self._emit("breaker_reset", lane=self.down_lane.value)
        self.failovers += 1
        self.notify(f"Backup activated: {self.down_lane.value} accepting traffic.", "good")
        self._emit("failover_activated", lane=self.down_lane.value, cost=self.failover_cost, until_tick=down_until)
        return True

    def _breaker_target(self):
        if self.down_lane and self._lane_down_active(self.down_lane) and self.failover_until <= self.tick:
            return self.down_lane
        if self.has_event("lag"):
            return Route.STANDARD
        if self.has_event("timeout"):
            return Route.INSTANT
        return None

    def trip_breaker(self):
        """Temporarily isolate a degraded lane for 0 credits, pausing SLA for buffered items."""
        if self.over:
            return False
        if self.breaker_lane and self.breaker_until > self.tick:
            self.notify(f"Circuit breaker already isolating {self.breaker_lane.value}.", "info")
            return False
        if self.breaker_cooldown_until > self.tick:
            wait = (self.breaker_cooldown_until - self.tick + TICKS - 1) // TICKS
            self.notify(f"Circuit breaker cooling down ({wait}s).", "warn")
            return False
        target = self._breaker_target()
        if target is None:
            self.notify("No degraded service requires a circuit breaker.", "info")
            return False
        self.breaker_lane = target
        self.breaker_until = self.tick + 30
        self.breaker_cooldown_until = self.tick + 55
        self.breakers_tripped += 1
        self.notify(f"Circuit breaker OPEN on {target.value}: traffic isolated, buffered SLAs held.", "good")
        self._emit("breaker_tripped", lane=target.value, until_tick=self.breaker_until)
        return True

    def recover_dlq(self):
        """Inspect and recover the oldest failed message from the Dead-Letter Queue."""
        if self.over:
            return False
        if not self.dlq:
            self.notify("Dead-letter queue is empty.", "info")
            return False
        if len(self.queue) >= self.queue_limit:
            self.notify("Queue full: process a payment before recovering DLQ.", "warn")
            return False
        item = self.dlq.pop(0)
        p = item.payment
        rec = self._ensure_record(p)
        if p.reference in self.settled_refs:
            rec.closed_kind = "recovery_skipped"
            rec.closed_reason = f"Reference {p.reference} already settled; recovery skipped."
            rec.last_result = "Recovery skipped (already settled)"
            rec.add_event(self.tick, "discarded", detail="Already settled; recovery skipped")
            rec.bump_revision()
            self.record_store.mark_closed(p.id, self._live_record_ids())
            self.notify(f"DLQ #{p.reference} already settled; discarded safely.", "info")
            self._add_debrief("Recovery skipped. Reference already settled.", p.id)
            return False

        self.closed_ids.discard(p.id)
        if self.ruleset == "operations":
            src_state = p.dlq_source_state or p.state
            if src_state in ("UNKNOWN", "MISMATCH"):
                p.state = src_state
                recover_detail = f"Recovered to {src_state}; press C to check settlement"
            elif src_state in ("CHECK", "RECONCILE"):
                p.state = p.pre_check_state or ("MISMATCH" if src_state == "RECONCILE" else "UNKNOWN")
                recover_detail = f"Recovered interrupted check to {p.state}; press C to check"
            elif src_state == "RETRY":
                p.state = "RETRY"
                recover_detail = "Recovered confirmed unsettled; press R to retry"
            elif src_state == "FLIGHT":
                if p.route_used in (Route.REVIEW, Route.REJECT):
                    p.state = "NEW"
                    p.route_used = None
                    recover_detail = "Recovered review/reject attempt to pending routing"
                elif not p.has_outcome_data:
                    p.state = "UNKNOWN"
                    recover_detail = "Recovered without outcome data; press C to check settlement"
                elif p.last_flight_unknown:
                    p.state = "UNKNOWN"
                    recover_detail = "Recovered timed-out transfer; press C to check settlement"
                else:
                    p.outcome_settled = False
                    p.state = "RETRY"
                    recover_detail = "Recovered unsettled transfer; confirmed unsettled (press R to retry)"
            elif p.attempts > 0 and p.route_used in (Route.INSTANT, Route.STANDARD):
                p.state = "UNKNOWN"
                p.has_outcome_data = False
                recover_detail = "Recovered dispatched transfer; press C to check settlement"
            else:
                p.state = "NEW"
                p.route_used = None
                recover_detail = f"Recovered from recovery queue ({item.reason})"
        else:
            p.state = "NEW"
            p.route_used = None
            recover_detail = f"Recovered from recovery queue ({item.reason})"

        p.check_until = 0
        p.from_dlq = True
        p.dlq_source_state = None
        p.deadline = self.tick + max(75, self.deadline // 2) + self.upgrades[3] * 15
        self.queue.append(p)
        self.peak_queue = max(self.peak_queue, len(self.queue))
        self.dlq_recovered += 1

        rec.closed_kind = None
        rec.closed_reason = None
        rec.recovered_count += 1
        rec.recovery_origin = item.reason
        rec.last_lane = p.route_used.value if p.route_used else rec.last_lane
        rec.last_result = status_label_for(p.state, lane=rec.last_lane, from_dlq=True)
        rec.add_event(self.tick, "recovered", lane=p.route_used.value if p.route_used else None, detail=recover_detail)
        rec.bump_revision()
        self.record_store.mark_reopened(p.id)

        if self.ruleset == "operations":
            self.notify(f"Recovered {format_payment_id(p.id)} from DLQ ({rec.last_result}).", "good")
        else:
            self.notify(f"Recovered #{p.reference} from DLQ. Route before grace SLA expires.", "good")
        self._emit("dlq_recovered", payment_id=p.id, reference=p.reference, dlq_count=len(self.dlq))
        return True

    def rebalance_liquidity(self):
        """Allocate virtual credits to restore settlement liquidity capacity."""
        if self.over:
            return False
        if self.liquidity >= 90:
            self.notify("Settlement liquidity is already healthy.", "info")
            return False
        cost = self.liquidity_rebalance_cost
        if self.budget < cost:
            self.notify("Not enough credits to rebalance liquidity.", "warn")
            return False
        self.budget -= cost
        self.liquidity = self.max_liquidity
        self.liquidity_rebalances += 1
        self.notify("Liquidity rebalanced to 100% settlement capacity.", "good")
        self._emit("liquidity_rebalanced", liquidity=self.liquidity, cost=cost)
        return True

    def upgrade(self, i):
        if self.over or not 0 <= i < len(UPGRADES) or self.upgrades[i] >= (1 if i == 2 else 2):
            return False
        cost = UPGRADES[i][1] * (1+self.upgrades[i])
        if self.budget < cost:
            self.notify("Not enough credits for upgrade.", "warn")
            return False
        self.budget -= cost
        self.upgrades[i] += 1
        self.notify(f"{UPGRADES[i][0]} upgraded to tier {self.upgrades[i]}.", "good")
        self._emit("upgrade_purchased", index=i, name=UPGRADES[i][0], tier=self.upgrades[i], cost=cost)
        return True

    def _activate_incident(self, name, duration, primary=True, cause=None, down_lane=None):
        until = self.tick + duration
        if name in ("gateway", "database") and self.upgrades[2]:
            until -= 15
        previous_until = self.active_events.get(name, 0)
        self.active_events[name] = max(previous_until, until)
        self.event_started.setdefault(name, self.tick)
        if cause:
            self.event_causes[name] = cause
        if primary:
            self.event = name
            self.event_until = until
        if name == "gateway":
            self.down_lane = down_lane or self.down_lane or self.event_rng.choice((Route.INSTANT, Route.STANDARD))
            self.failover_until = 0
        elif name == "database":
            self.down_lane = Route.REVIEW
            self.failover_until = 0
        if name in ("gateway", "database"):
            self.event_lanes[name] = self.down_lane
        if name == "audit":
            self.audit_baseline = self.wrong + self.missed
        self.incidents += 1
        self._emit(
            "incident_cascaded" if cause else "incident_started",
            event=name,
            down_lane=self.down_lane.value if name in ("gateway", "database") and self.down_lane else None,
            until_tick=until,
            cause=cause,
        )
        if until > max(previous_until, self.tick):
            label = INCIDENT_LABELS.get(name, name)
            status = "extended" if previous_until > self.tick else "started"
            self._add_debrief(f"{label} {status}.")

    def start_event(self, event=None, duration=None, down_lane=None):
        if self.mode == "sandbox" and not self.sandbox_incidents: return
        event_pool = EVENTS[:max(1, min(len(EVENTS), self.level+1))]
        if self.mode == "sandbox": event_pool = self.sandbox.get("events", EVENTS)
        if self.mode == "career":
            event_pool = {
                4: ("timeout",),
                5: ("lag", "surge"),
                6: ("gateway", "database"),
                7: ("liquidity", "audit", "reconcile"),
                8: EVENTS,
            }.get(self.stage, ("gateway",))
        chosen = event or self.event_rng.choice(event_pool)
        dur = int(duration) if duration is not None else 55
        if chosen in ("gateway", "database"):
            self.failover_until, self.down_lane = 0, None
        self._activate_incident(chosen, dur, primary=True, down_lane=down_lane)
        self.notify(self._event_text(chosen), "warn")

    def start_boss_wave(self):
        """CTO Incident Boss Level: simultaneous surge, lag, gateway outage and timeouts."""
        if self.boss_triggered or (self.mode == "sandbox" and not self.sandbox_incidents):
            return
        self.boss_triggered = True
        self.boss_active = True
        self.failover_until, self.down_lane = 0, None
        self._activate_incident("gateway", 55, primary=True, down_lane=Route.STANDARD)
        self._activate_incident("surge", 55, primary=False, cause="boss_wave")
        self._activate_incident("lag", 55, primary=False, cause="boss_wave")
        self._activate_incident("timeout", 55, primary=False, cause="boss_wave")
        self.notify("CTO BOSS WAVE: Surge + consumer lag + gateway down + API timeouts!", "warn")

    def _check_cascades(self):
        """Unmitigated service stress can cascade into a dependent incident."""
        if (self.mode == "sandbox" and not self.sandbox_incidents) or self._suppress_random_incidents:
            return
        allow_cascade = (
            (self.mode == "career" and self.stage >= 5)
            or (self.mode == "arcade" and self.level >= 5)
        )
        if not allow_cascade or len(self.active_events) >= 2:
            return
        for name, started in list(self.event_started.items()):
            if name in self.cascaded_from or not self.has_event(name):
                continue
            elapsed = self.tick - started
            if name == "gateway" and elapsed >= 30 and self.failover_until <= self.tick and not (self.breaker_lane and self.breaker_until > self.tick):
                self.cascaded_from.add(name)
                if not self.has_event("lag"):
                    self._activate_incident("lag", 40, primary=False, cause="gateway")
                    self.cascades += 1
                    self.cascaded_from.add("lag")
                    self.notify("CASCADE: Unmitigated gateway outage triggered broker consumer lag!", "warn")
                    return
            elif name == "surge" and elapsed >= 30 and self.broker_utilization >= 50:
                self.cascaded_from.add(name)
                if not self.has_event("liquidity"):
                    self._activate_incident("liquidity", 40, primary=False, cause="surge")
                    self.cascades += 1
                    self.cascaded_from.add("liquidity")
                    self.notify("CASCADE: Traffic surge strained settlement liquidity!", "warn")
                    return
            elif name == "lag" and elapsed >= 35 and self.broker_utilization >= 60:
                self.cascaded_from.add(name)
                if not self.has_event("timeout"):
                    self._activate_incident("timeout", 35, primary=False, cause="lag")
                    self.cascades += 1
                    self.cascaded_from.add("timeout")
                    self.notify("CASCADE: Broker consumer lag caused API acknowledgement timeouts!", "warn")
                    return

    def step(self):
        if self.over: return
        selected = self.selected
        self.tick += 1

        # Regenerate virtual settlement liquidity steadily each tick.
        regen = 1 if self.has_event("liquidity") else 2
        self.liquidity = min(self.max_liquidity, self.liquidity + regen)

        # Track unmitigated outage ticks for availability KPI.
        if self.down_lane and self._lane_down_active(self.down_lane):
            mitigated = self.failover_until > self.tick or (self.breaker_lane == self.down_lane and self.breaker_until > self.tick)
            if not mitigated:
                self.outage_ticks += 1

        # Circuit breaker expiry and buffered SLA hold.
        if self.breaker_lane and self.tick >= self.breaker_until:
            released = self.breaker_lane.value
            self.breaker_lane, self.breaker_until = None, 0
            self.notify(f"Breaker closed on {released}. Buffered deadlines resumed.", "info")
            self._emit("breaker_reset", lane=released)
        elif self.breaker_lane and self.breaker_until > self.tick:
            for p in self.queue:
                if self.is_deadline_held(p):
                    p.deadline += 1
                    p.held_ticks += 1

        # Expire finished DLQ entries.
        expired_dlq = [item for item in self.dlq if item.expires <= self.tick]
        if expired_dlq:
            self.dlq = [item for item in self.dlq if item.expires > self.tick]
            live_ids = self._live_record_ids()
            for item in expired_dlq:
                rec = self._ensure_record(item.payment)
                if rec.closed_kind == "dlq":
                    rec.closed_kind = "expired"
                    rec.closed_reason = f"{item.reason} \u00b7 Recovery window expired"
                    rec.last_result = "Expired"
                    rec.bump_revision()
                self.record_store.mark_closed(item.payment.id, live_ids)

        # Resolve expired active incidents.
        expired_events = [name for name, until in list(self.active_events.items()) if self.tick >= until]
        clean_audit = "audit" in expired_events and self.wrong + self.missed == self.audit_baseline
        resolved = []
        for name in expired_events:
            del self.active_events[name]
            self.event_started.pop(name, None)
            self.event_causes.pop(name, None)
            self.event_lanes.pop(name, None)
            self.cascaded_from.discard(name)
            self.recovered += 1
            awarded = name == "audit" and clean_audit
            label = INCIDENT_LABELS.get(name, name)
            if awarded:
                self.score += 200
                self.budget += 50
            else:
                resolved.append(label)
            self._emit(
                "incident_resolved",
                event=name,
                label=label,
                clean_audit=awarded,
                points=200 if awarded else 0,
                credits=50 if awarded else 0,
            )
        if expired_events:
            if not (self.has_event("gateway") or self.has_event("database")):
                self.down_lane, self.failover_until = None, 0
            if self.event in expired_events or (self.event and not self.has_event(self.event)):
                self.event, self.event_until = "", 0
            if not self.active_events:
                self.boss_active = False
            if clean_audit and not resolved:
                message = "Clean audit! +200 points and 50 credits."
            else:
                message = f"Resolved: {', '.join(resolved)}."
                if clean_audit:
                    message = f"Clean audit! +200 pts, +50 CR. {message}"
            self.notify(message, "good")

        # CTO Stage 8 Boss Wave trigger.
        if self.mode == "career" and self.stage == 8 and not self.boss_triggered and self.tick == 240:
            self.start_boss_wave()
            self.next_incident = max(self.next_incident, self.tick + 120)
        elif not self._suppress_random_incidents and self.tick >= self.next_incident:
            if self.mode != "career" or self.stage >= 4: self.start_event()
            self.next_incident = self.tick + max(155, 235-self.level*7)

        # Check for cascading incidents from unmitigated primary stress.
        self._check_cascades()

        for f in self.flights[:]:
            if self.tick >= f.due:
                self.flights.remove(f)
                p = f.payment
                forced = self._forced_outcomes.get(p.id)
                if forced and forced.get("mismatch") is not None and not f.unknown and f.lane in (Route.INSTANT, Route.STANDARD) and p.state == "FLIGHT":
                    reconcile_drift = bool(forced["mismatch"]) and (self.has_event("reconcile") or self.has_event("audit"))
                    if reconcile_drift:
                        forced["mismatch"] = False
                else:
                    reconcile_drift = (
                        not f.unknown
                        and f.lane in (Route.INSTANT, Route.STANDARD)
                        and p.state == "FLIGHT"
                        and (self.has_event("reconcile") or (self.has_event("audit") and self.level >= 7))
                        and random.Random(f"{self.seed}:{p.id}:reconcile").random() < .45
                    )
                if f.unknown:
                    rec = self._ensure_record(p)
                    if len(self.queue) >= self.queue_limit:
                        self.closed_ids.add(p.id)
                        p.dlq_source_state = "UNKNOWN"
                        p.last_flight_unknown = True
                        rec.closed_kind = "dlq"
                        rec.closed_reason = "Status response overflow"
                        rec.recovery_origin = "Status response overflow"
                        rec.last_result = "Status response overflow"
                        rec.add_event(self.tick, "timeout", lane=f.lane.value, detail=f"API acknowledgement lost on {f.lane.value}")
                        rec.add_event(self.tick, "overflow", lane=f.lane.value, detail="Status response queue overflow (parked in recovery queue)")
                        rec.bump_revision()
                        self._park_dlq(p, "Status response overflow")
                        self.penalty(f"#{p.reference}: status response queue overflow.", True, payment=p)
                        self._add_debrief("Acknowledgement timed out. Response queue full.", p.id)
                    else:
                        p.state = "UNKNOWN"
                        rec.last_result = "Settlement unconfirmed"
                        rec.add_event(self.tick, "timeout", lane=f.lane.value, detail=f"API acknowledgement lost on {f.lane.value}")
                        rec.bump_revision()
                        self.queue.insert(0, p)
                        self.selection += 1 if len(self.queue)>1 else 0
                        self.clamp()
                        if self.ruleset == "operations":
                            self.notify(f"{format_payment_id(p.id)} outcome UNKNOWN. Open it and press C.", "warn")
                        else:
                            self.notify(f"#{p.reference} outcome UNKNOWN. Select it and press C.", "warn")
                        self._emit("unknown", payment_id=p.id, reference=p.reference, lane=f.lane.value)
                elif reconcile_drift:
                    if len(self.queue) >= self.queue_limit:
                        self.finish(p, f.lane)
                    else:
                        p.state = "MISMATCH"
                        if forced and forced.get("reconcile_settled") is not None:
                            p.outcome_settled = bool(forced["reconcile_settled"])
                        else:
                            p.outcome_settled = random.Random(f"{self.seed}:{p.id}:reconcile_outcome").random() < .6
                        p.has_outcome_data = True
                        p.deadline = max(p.deadline, self.tick + 45)
                        rec = self._ensure_record(p)
                        rec.last_result = "Ledger discrepancy"
                        rec.add_event(self.tick, "mismatch", lane=f.lane.value, detail=f"Ledger discrepancy reported on {f.lane.value}")
                        rec.bump_revision()
                        self.queue.insert(0, p)
                        self.selection += 1 if len(self.queue)>1 else 0
                        self.clamp()
                        if self.ruleset == "operations":
                            self.notify(f"{format_payment_id(p.id)} ledger MISMATCH. Open it and press C to reconcile.", "warn")
                        else:
                            self.notify(f"#{p.reference} ledger MISMATCH. Select and press C to reconcile.", "warn")
                        self._emit("mismatch", payment_id=p.id, reference=p.reference, lane=f.lane.value)
                else:
                    self.finish(p, f.lane)
            elif self.tick >= f.payment.deadline:
                self.flights.remove(f)
                p = f.payment
                self.closed_ids.add(p.id)
                p.dlq_source_state = "FLIGHT"
                p.last_flight_unknown = bool(f.unknown)
                p.route_used = f.lane
                rec = self._ensure_record(p)
                rec.closed_kind = "dlq"
                rec.closed_reason = "In-flight SLA missed"
                rec.recovery_origin = "In-flight SLA missed"
                rec.last_result = "In-flight SLA missed"
                rec.add_event(self.tick, "expired", lane=f.lane.value, detail="Processing SLA expired in flight (parked in recovery queue)")
                rec.bump_revision()
                self._park_dlq(p, "In-flight SLA missed")
                self.error_counts["expired_flight"] += 1
                self.penalty(f"#{p.reference}: processing SLA missed.", True, payment=p)
                self._add_debrief("SLA expired in transit.", p.id)
        for p in self.queue[:]:
            if p.state in ("CHECK", "RECONCILE") and self.tick >= p.check_until:
                was_reconcile = p.state == "RECONCILE"
                rec = self._ensure_record(p)
                if was_reconcile:
                    self.reconciled += 1
                    self._emit("reconciled", payment_id=p.id, reference=p.reference)
                if not p.has_outcome_data and p.reference in self.settled_refs:
                    self.queue.remove(p)
                    self.closed_ids.add(p.id)
                    rec.closed_kind = "duplicate_prevented"
                    rec.closed_reason = f"Reference {p.reference} already settled in ledger; duplicate prevented."
                    rec.last_result = "Duplicate prevented"
                    rec.add_event(
                        self.tick,
                        "check_result",
                        lane=p.route_used.value if p.route_used else None,
                        detail="Confirmed already settled in ledger",
                    )
                    rec.bump_revision()
                    self.record_store.mark_closed(p.id, self._live_record_ids())
                    self.notify(f"#{p.reference} confirmed already settled.", "info")
                    self._add_debrief("Check confirmed reference already settled.", p.id)
                    continue
                if p.has_outcome_data and p.outcome_settled:
                    rec.add_event(
                        self.tick,
                        "check_result",
                        lane=p.route_used.value if p.route_used else None,
                        detail="Confirmed settled",
                    )
                    self._add_debrief("Check confirmed settlement.", p.id)
                    self.queue.remove(p)
                    self.finish(p, p.route_used)
                    continue
                p.state = "RETRY"
                p.pre_check_state = None
                p.has_outcome_data = True
                p.outcome_settled = False
                rec.last_result = "Confirmed unsettled"
                rec.add_event(
                    self.tick,
                    "check_result",
                    lane=p.route_used.value if p.route_used else None,
                    detail="Confirmed unsettled (ready to retry)",
                )
                rec.bump_revision()
                if self.ruleset == "operations":
                    self.notify(f"{format_payment_id(p.id)} NOT SETTLED. Open it and press R.", "good")
                else:
                    self.notify(f"#{p.reference} NOT SETTLED. Select and press R.", "good")
                self._emit("retry_ready", payment_id=p.id, reference=p.reference, lane=p.route_used.value if p.route_used else None)
            if self.tick >= p.deadline:
                self.queue.remove(p)
                self.closed_ids.add(p.id)
                p.dlq_source_state = p.state
                rec = self._ensure_record(p)
                rec.closed_kind = "dlq"
                rec.closed_reason = "SLA expired"
                rec.recovery_origin = "SLA expired"
                rec.last_result = "SLA expired"
                rec.add_event(
                    self.tick,
                    "expired",
                    lane=p.route_used.value if p.route_used else None,
                    detail="SLA expired in queue (parked in recovery queue)",
                )
                rec.bump_revision()
                self._park_dlq(p, "SLA expired")
                if p.state == "UNKNOWN":
                    self.error_counts["unknown_expired"] += 1
                elif p.state == "MISMATCH":
                    self.error_counts["mismatch_expired"] += 1
                else:
                    self.error_counts["expired_queue"] += 1
                self.penalty(f"#{p.reference} expired (SLA missed).", True, payment=p)
                self._add_debrief("SLA expired in queue.", p.id)
        self.clamp()
        if selected is not None and selected in self.queue:
            self.selection = self.queue.index(selected)
        if self.over:
            # At shift end, unresolved items are explicitly reported but are not errors.
            return
        if not self._suppress_random_arrivals and self.tick >= self.next_arrival:
            self.spawn()
            factor = .89 ** (self.level-1)
            if self.has_event("surge"): factor *= .64
            min_gap = 20 if self.ruleset == "operations" else 7
            self.next_arrival = self.tick + max(min_gap, int(self.interval*factor))

    def advance(self, seconds):
        if seconds < 0: raise ValueError("Time cannot be negative")
        self.remainder += seconds*TICKS
        steps = int(self.remainder + 1e-8)
        self.remainder = max(0, self.remainder - steps)
        for _ in range(steps):
            if self.over: break
            self.step()

    def objectives_status(self):
        cfg = MISSION_OBJECTIVES[self.stage] if self.mode == "career" else MODE_OBJECTIVES[self.mode]
        acc_met = self.accuracy >= cfg["min_accuracy"]
        lat_met = self.correct == 0 or self.avg_latency <= cfg["max_avg_latency"]
        avail_met = self.availability >= cfg["min_availability"]
        return [
            {
                "id": "accuracy",
                "label": "Routing Accuracy",
                "target": f">= {cfg['min_accuracy']:.0f}%",
                "actual": f"{self.accuracy:.1f}%",
                "met": acc_met,
            },
            {
                "id": "latency",
                "label": "Avg Settlement Latency",
                "target": f"<= {cfg['max_avg_latency']:.1f}s",
                "actual": f"{self.avg_latency:.1f}s",
                "met": lat_met,
            },
            {
                "id": "availability",
                "label": "Service Availability",
                "target": f">= {cfg['min_availability']:.0f}%",
                "actual": f"{self.availability:.1f}%",
                "met": avail_met,
            },
        ]

    def actionable_tip(self):
        """Return one concise tip from an attributable error category, or None."""
        counts = self.error_counts
        if not any(counts.values()):
            return None
        top_cat = max(counts, key=lambda k: counts[k])
        tips = {
            "repeat": "Check REPEAT flags first: repeated references always go to 4 Reject.",
            "risk": "RISK overrides URGENT: send flagged payments to 3 Review before Instant.",
            "urgent": "Send URGENT payments without risk or repeat flags to 1 Instant.",
            "standard": "Payments with no special flags belong on 2 Standard.",
            "unknown_expired": "Check UNKNOWN timeouts promptly with C so safe retries finish before SLA expiry.",
            "mismatch_expired": "Reconcile MISMATCH payments with C before their deadline runs out.",
            "overflow": "Queue overflowed: clear regular traffic faster or buy Queue capacity in Shop (U).",
            "expired_queue": "Watch amber (6s) and red (3s) deadlines; trip Circuit Breaker (B) to hold SLAs during outages.",
            "expired_flight": "Route payments earlier or upgrade Processor (U) when lanes slow down under lag.",
        }
        return tips.get(top_cat)

    def shift_report(self):
        """Structured end-of-shift operational KPIs, objectives and decision insights."""
        objectives = self.objectives_status()
        met_count = sum(1 for obj in objectives if obj["met"])
        if self.health == 0 and self.mode != "sandbox":
            grade = "D"
        elif self.correct == 0:
            grade = "C"
        elif met_count == len(objectives) and self.wrong + self.missed == 0:
            grade = "S"
        elif met_count == len(objectives):
            grade = "A"
        elif met_count >= 2:
            grade = "B"
        else:
            grade = "C"

        throughput = (self.correct / (self.time / 60.0)) if self.time > 0 else 0.0
        insights = []
        if self.wrong == 0 and self.missed == 0 and self.correct > 0:
            insights.append("Zero defects: every payment followed policy within SLA.")
        if self.retries > 0:
            insights.append(f"Idempotent retry discipline: {self.retries} confirmed retries without double settlement.")
        if self.failovers > 0 or self.breakers_tripped > 0:
            insights.append(f"Resilience actions: {self.failovers} failovers and {self.breakers_tripped} circuit breakers kept availability at {self.availability:.1f}%.")
        if self.dlq_recovered > 0:
            insights.append(f"Exception recovery: {self.dlq_recovered} payment(s) rescued from the dead-letter queue.")
        if self.reconciled > 0:
            insights.append(f"Ledger integrity: {self.reconciled} settlement mismatch(es) reconciled cleanly.")
        if self.cascades > 0:
            insights.append(f"{self.cascades} cascading incident(s) occurred; earlier failover or circuit breakers prevent chain reactions.")
        if self.liquidity < 35:
            insights.append("Settlement liquidity ended low; use Rebalance (V) during surges or liquidity incidents.")
        if not insights:
            insights.append("Steady shift operations. Use upgrades and contingency tools to boost throughput.")

        cfg = MISSION_OBJECTIVES[self.stage] if self.mode == "career" else MODE_OBJECTIVES[self.mode]
        return {
            "grade": grade,
            "summary": cfg["summary"],
            "objectives": objectives,
            "objectives_met": met_count,
            "objectives_total": len(objectives),
            "kpis": {
                "accuracy": round(self.accuracy, 1),
                "avg_latency": round(self.avg_latency, 2),
                "availability": round(self.availability, 1),
                "throughput_per_min": round(throughput, 1),
                "peak_queue": self.peak_queue,
                "liquidity_end": self.liquidity,
                "breakers_tripped": self.breakers_tripped,
                "dlq_recovered": self.dlq_recovered,
                "reconciled": self.reconciled,
                "liquidity_rebalances": self.liquidity_rebalances,
                "cascades": self.cascades,
                "boss_survived": bool(self.boss_triggered and self.won),
            },
            "insights": insights[:4],
            "actionable_tip": self.actionable_tip(),
        }

    def auto_action(self, reserved_ids=None):
        """A conservative tutorial/demo player: never bypass the routing rules."""
        if self.down_lane and self._lane_down_active(self.down_lane) and self.failover_until <= self.tick:
            if not self.failover():
                self.trip_breaker()
        if self.liquidity < 25 and self.budget >= self.liquidity_rebalance_cost:
            self.rebalance_liquidity()
        reserved = reserved_ids or ()
        # Prefer earliest deadline, not necessarily queue order.
        for p in sorted(self.queue, key=lambda x:x.deadline):
            if p.id in reserved:
                continue
            self.selection = self.queue.index(p)
            if p.state in ("UNKNOWN", "MISMATCH"): return self.check()
            if p.state == "RETRY" and self.available(p.route_used): return self.retry()
            if p.state == "NEW" and self.available(p.route): return self.route(p.route)
        return False
