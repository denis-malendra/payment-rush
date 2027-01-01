"""Shared fictional payment identities, lifecycle records, evidence and detail view model."""
from dataclasses import dataclass, field
import hashlib
import random

CATALOGUE_VERSION = 1
RULESETS = ("standard", "operations")
RULESET_LABELS = {
    "standard": "Standard play",
    "operations": "Operations",
}
SOURCE_NAMES = {
    "MOB": "Mobile",
    "WEB": "Web",
    "ATM": "ATM",
    "API": "API",
}
PURPOSES = ("Invoice", "Rent", "Payroll", "Personal transfer")
RISK_FINDINGS = (
    "New beneficiary flagged",
    "Unusual payment pattern flagged",
)
MAX_CLOSED_RECORDS = 100
MAX_VISIBLE_EVENTS = 20

# Frozen fictional catalogue (version 1). Do not reorder existing entries.
PARTY_NAMES = (
    "Alex Morgan",
    "Nova Trading",
    "Harbor Logistics",
    "Clara Vance",
    "Northwind Supply",
    "Solstice Studio",
    "Daniela Cruz",
    "Kestrel Freight",
    "Linden Hardware",
    "Samir Patel",
    "Bluebell Bakery",
    "Orchid Textiles",
    "Marcus Reid",
    "Summit Robotics",
    "Cedar Valley Co",
    "Hannah Lind",
    "Cobalt Printworks",
    "Aurelia Labs",
    "Tomasz Nowak",
    "Redwood Energy",
    "Priya Nair",
    "Brightline Media",
    "Fjord Marine",
    "Elena Popova",
    "Silverleaf Foods",
    "Atlas Components",
    "Devon Brooks",
    "Beacon Medical",
    "Amberfield Farms",
    "Kenji Sato",
    "Riverstone Legal",
    "Copperfield Tools",
)

BANK_NAMES = (
    "Meridian Bank",
    "Horizon Bank",
    "Northstar Trust",
    "Harborview Bank",
    "Crestline Credit",
    "Oakridge Savings",
    "Clearwater Bank",
    "Summit Federal",
    "Alderney Bancorp",
    "Pacific Metro Bank",
    "Granite Union",
    "Vanguardia Bank",
)

EVENT_LABELS = {
    "received": "Received",
    "findings": "Screening / duplicate finding recorded",
    "dispatched": "Dispatched",
    "retry": "Retry submitted",
    "timeout": "Settlement unconfirmed (API timeout)",
    "mismatch": "Ledger discrepancy reported",
    "check_started": "Status check started",
    "check_result": "Status check resolved",
    "settled": "Settled",
    "reviewed": "Sent for review",
    "rejected": "Rejected",
    "wrong_choice": "Incorrect disposition",
    "overflow": "Queue overflow (parked in recovery queue)",
    "expired": "SLA expired (parked in recovery queue)",
    "recovered": "Recovered from recovery queue",
    "discarded": "Discarded",
}

POLICY_EXPLANATIONS = {
    "REJECT": "Earlier matching reference overrides all other flags; reject repeats with 4.",
    "REVIEW": "Screening findings take priority over urgency; route flagged payments to 3 Review.",
    "INSTANT": "Urgent payments with clear screening and no prior match route to 1 Instant.",
    "STANDARD": "Regular payments with clear screening and no prior match route to 2 Standard.",
}


def format_payment_id(payment_id: int) -> str:
    """Format an integer payment ID as PAY- plus at least six zero-padded digits."""
    return f"PAY-{int(payment_id):06d}"


def format_amount(cents: int) -> str:
    """Format integer cents as fictional CR with thousands separators and two decimals."""
    return f"{int(cents) / 100:,.2f} CR"


def format_tick_time(tick: int) -> str:
    """Format 10 Hz simulation ticks as +MM:SS.t."""
    tenths_total = max(0, int(tick))
    minutes = tenths_total // 600
    seconds = (tenths_total % 600) // 10
    tenths = tenths_total % 10
    return f"+{minutes:02d}:{seconds:02d}.{tenths}"


def mask_account(suffix: str) -> str:
    """Display a 4-digit masked account suffix preserving leading zeros."""
    return f"****{str(suffix).zfill(4)[-4:]}"


@dataclass(frozen=True, slots=True)
class PaymentIdentity:
    """Immutable fictional identity snapshot generated once per original payment."""
    sender_name: str
    sender_bank: str
    sender_account: str
    beneficiary_name: str
    beneficiary_bank: str
    beneficiary_account: str
    purpose: str
    risk_finding: str | None = None

    def to_dict(self) -> dict:
        return {
            "sender_name": self.sender_name,
            "sender_bank": self.sender_bank,
            "sender_account": self.sender_account,
            "sender_account_masked": mask_account(self.sender_account),
            "beneficiary_name": self.beneficiary_name,
            "beneficiary_bank": self.beneficiary_bank,
            "beneficiary_account": self.beneficiary_account,
            "beneficiary_account_masked": mask_account(self.beneficiary_account),
        }


@dataclass(slots=True)
class OriginalRefMeta:
    """Minimal shift-long metadata for the original request of a reference."""
    id: int
    reference: str
    cents: int
    source: str
    urgent: bool
    risk: bool
    identity: PaymentIdentity
    settled: bool = False


@dataclass(frozen=True)
class PaymentEvent:
    """Single lifecycle transition recorded for a payment."""
    tick: int
    seq: int
    payment_id: int
    kind: str
    lane: str | None = None
    attempt: int | None = None
    detail: str | None = None

    def label(self) -> str:
        if self.detail:
            return self.detail
        base = EVENT_LABELS.get(self.kind, self.kind.replace("_", " ").capitalize())
        if self.lane and self.kind in ("dispatched", "retry", "settled", "reviewed", "rejected"):
            if self.attempt and self.attempt > 1:
                return f"{base} via {self.lane} (attempt {self.attempt})"
            return f"{base} via {self.lane}"
        return base

    def to_dict(self) -> dict:
        return {
            "tick": self.tick,
            "seq": self.seq,
            "payment_id": self.payment_id,
            "time": format_tick_time(self.tick),
            "kind": self.kind,
            "lane": self.lane,
            "attempt": self.attempt,
            "detail": self.detail,
            "label": self.label(),
        }


@dataclass
class PaymentRecord:
    """Authoritative shift-scoped record for one payment request."""
    id: int
    reference: str
    cents: int
    source: str
    urgent: bool
    risk: bool
    duplicate: bool
    created_tick: int
    identity: PaymentIdentity
    prior_match_id: int | None = None
    prior_match_cents: int | None = None
    prior_match_exact: bool = False
    revision: int = 1
    attempts: int = 0
    last_lane: str | None = None
    last_result: str | None = None
    closed_kind: str | None = None
    closed_reason: str | None = None
    chosen_disposition: str | None = None
    expected_disposition: str | None = None
    policy_explanation: str | None = None
    recovered_count: int = 0
    recovery_origin: str | None = None
    last_activity_tick: int = 0
    events: list[PaymentEvent] = field(default_factory=list)
    omitted_events: int = 0

    def add_event(self, tick: int, kind: str, lane: str | None = None,
                  attempt: int | None = None, detail: str | None = None) -> PaymentEvent:
        """Append a transition in simulation order and retain the newest window."""
        previous = self.events[-1] if self.events else None
        seq = previous.seq + 1 if previous is not None and previous.tick == tick else 0
        ev = PaymentEvent(
            tick=int(tick),
            seq=seq,
            payment_id=self.id,
            kind=kind,
            lane=lane,
            attempt=attempt,
            detail=detail,
        )
        self.events.append(ev)
        if len(self.events) > MAX_VISIBLE_EVENTS:
            del self.events[0]
            self.omitted_events += 1
        self.last_activity_tick = int(tick)
        return ev

    def bump_revision(self) -> int:
        self.revision += 1
        return self.revision


def generate_identity(seed: int, original_id: int, risk: bool,
                      catalogue_version: int = CATALOGUE_VERSION) -> PaymentIdentity:
    """Deterministically generate fictional payment identity without touching gameplay RNG."""
    token = f"payment-rush-identity:v{catalogue_version}:{int(seed)}:{int(original_id)}".encode("utf-8")
    digest = hashlib.sha256(token).digest()
    gen = random.Random(int.from_bytes(digest[:16], "big"))

    sender_idx = gen.randrange(len(PARTY_NAMES))
    beneficiary_idx = gen.randrange(len(PARTY_NAMES) - 1)
    if beneficiary_idx >= sender_idx:
        beneficiary_idx += 1

    sender_bank_idx = gen.randrange(len(BANK_NAMES))
    beneficiary_bank_idx = gen.randrange(len(BANK_NAMES) - 1)
    if beneficiary_bank_idx >= sender_bank_idx:
        beneficiary_bank_idx += 1

    sender_acct = f"{gen.randrange(10000):04d}"
    beneficiary_acct = f"{gen.randrange(10000):04d}"
    purpose = PURPOSES[gen.randrange(len(PURPOSES))]
    risk_idx = gen.randrange(len(RISK_FINDINGS))
    risk_finding = RISK_FINDINGS[risk_idx] if risk else None

    return PaymentIdentity(
        sender_name=PARTY_NAMES[sender_idx],
        sender_bank=BANK_NAMES[sender_bank_idx],
        sender_account=sender_acct,
        beneficiary_name=PARTY_NAMES[beneficiary_idx],
        beneficiary_bank=BANK_NAMES[beneficiary_bank_idx],
        beneficiary_account=beneficiary_acct,
        purpose=purpose,
        risk_finding=risk_finding,
    )


class PaymentRecordStore:
    """Shift-scoped bounded record index plus full-shift original-reference metadata."""

    def __init__(self, max_closed: int = MAX_CLOSED_RECORDS):
        self.max_closed = max(1, int(max_closed))
        self.records: dict[int, PaymentRecord] = {}
        self.original_by_ref: dict[str, OriginalRefMeta] = {}
        self.closed_order: list[int] = []
        self.pinned_id: int | None = None

    def register_original(self, payment_id: int, reference: str, cents: int, source: str,
                          urgent: bool, risk: bool, identity: PaymentIdentity) -> OriginalRefMeta:
        meta = self.original_by_ref.get(reference)
        if meta is None:
            meta = OriginalRefMeta(
                id=payment_id,
                reference=reference,
                cents=cents,
                source=source,
                urgent=urgent,
                risk=risk,
                identity=identity,
            )
            self.original_by_ref[reference] = meta
        return meta

    def get_original(self, reference: str) -> OriginalRefMeta | None:
        return self.original_by_ref.get(reference)

    def mark_original_settled(self, reference: str):
        meta = self.original_by_ref.get(reference)
        if meta is not None:
            meta.settled = True

    def add(self, record: PaymentRecord):
        self.records[record.id] = record

    def get(self, payment_id: int | None) -> PaymentRecord | None:
        if payment_id is None:
            return None
        return self.records.get(int(payment_id))

    def set_pinned(self, payment_id: int | None, live_ids: set[int] | None = None):
        self.pinned_id = int(payment_id) if payment_id is not None else None
        if live_ids is not None:
            self.prune(live_ids)

    def mark_closed(self, payment_id: int, live_ids: set[int]):
        pid = int(payment_id)
        if pid in self.closed_order:
            self.closed_order.remove(pid)
        self.closed_order.append(pid)
        self.prune(live_ids)

    def mark_reopened(self, payment_id: int):
        pid = int(payment_id)
        if pid in self.closed_order:
            self.closed_order.remove(pid)

    def prune(self, live_ids: set[int]):
        """Retain all live/in-flight/DLQ records, the latest max_closed closed records, and any pinned record."""
        # Remove live IDs from closed_order if somehow present.
        self.closed_order = [pid for pid in self.closed_order if pid not in live_ids and pid in self.records]
        if len(self.closed_order) <= self.max_closed:
            return
        keep_tail = set(self.closed_order[-self.max_closed:])
        new_order = []
        for pid in self.closed_order:
            if pid in keep_tail or pid == self.pinned_id:
                new_order.append(pid)
            else:
                self.records.pop(pid, None)
        self.closed_order = new_order


def status_label_for(state: str, lane: str | None = None, from_dlq: bool = False) -> str:
    """Map authoritative engine/record state to player-facing status label."""
    if state == "NEW":
        return "Pending routing \u00b7 Recovered" if from_dlq else "Pending routing"
    if state == "FLIGHT":
        return f"Processing via {lane}" if lane else "Processing"
    if state == "UNKNOWN":
        return "Settlement unconfirmed"
    if state == "MISMATCH":
        return "Ledger discrepancy"
    if state == "CHECK":
        return "Checking settlement"
    if state == "RECONCILE":
        return "Reconciling ledger"
    if state == "RETRY":
        return "Confirmed unsettled"
    if state == "DLQ":
        return "Expired or overflowed \u00b7 In recovery queue"
    if state == "settled":
        return "Settled"
    if state == "reviewed":
        return "Sent for review"
    if state == "rejected":
        return "Rejected"
    if state == "wrong_choice":
        return "Incorrect disposition"
    if state == "duplicate_prevented":
        return "Duplicate prevented"
    if state == "recovery_skipped":
        return "Recovery skipped"
    return "Expired"


def permitted_actions_for(state: str, in_queue: bool, read_only: bool, game_over: bool) -> list[str]:
    """Return legal detailed payment actions for the current state (never pre-filter NEW)."""
    if read_only or not in_queue or game_over:
        return []
    if state == "NEW":
        return ["1", "2", "3", "4"]
    if state in ("UNKNOWN", "MISMATCH"):
        return ["c"]
    if state == "RETRY":
        return ["r"]
    return []


def disabled_action_reason(action_key: str, state: str, in_queue: bool, read_only: bool) -> str:
    """Short explanation when a player presses a disabled shortcut on an opened payment."""
    if read_only:
        return "Read-only record."
    if state in ("CHECK", "RECONCILE"):
        return "Check in progress."
    if action_key == "r":
        if state in ("UNKNOWN", "MISMATCH"):
            return "Check settlement before retrying."
        if state == "NEW":
            return "Route this new payment with 1-4 first."
        if state == "FLIGHT":
            return "Payment is currently processing."
        return "Retry unavailable for this payment status."
    if action_key == "c":
        if state == "RETRY":
            return "Already confirmed unsettled. Press R to retry."
        if state == "NEW":
            return "No status check needed. Route with 1-4."
        if state == "FLIGHT":
            return "Payment is currently processing."
        return "Check unavailable for this payment status."
    if action_key in ("1", "2", "3", "4"):
        if state in ("UNKNOWN", "MISMATCH"):
            return "Settlement unconfirmed. Press C to check first."
        if state == "RETRY":
            return "Confirmed unsettled. Press R to retry."
        if state == "FLIGHT":
            return "Payment is currently processing."
        if state == "DLQ":
            return "In recovery queue. Press E to recover the oldest DLQ entry."
        if not in_queue:
            return "Payment is closed and read-only."
    return "Action unavailable for this payment status."


def build_payment_detail(game, payment_id: int | None, shift_token: str,
                         read_only: bool = False) -> dict | None:
    """Build the single Python-owned detail view model for web, ASCII, and terminal."""
    if game is None or payment_id is None:
        return None
    rec = game.record_store.get(payment_id)
    if rec is None:
        return None

    queued_tx = next((p for p in game.queue if p.id == rec.id), None)
    flight = next((f for f in game.flights if f.payment.id == rec.id), None)
    dlq_item = next((item for item in game.dlq if item.payment.id == rec.id), None)

    in_queue = queued_tx is not None
    held = False
    remaining_ticks = None
    remaining_seconds = None
    total_sla_ticks = None
    sla_fraction = None
    sla_urgency = None
    lane = rec.last_lane
    from_dlq = rec.recovered_count > 0

    if queued_tx is not None:
        state = queued_tx.state
        dl = game.payment_deadline(queued_tx, cells=6)
        remaining_ticks = dl["remaining_ticks"]
        remaining_seconds = dl["remaining_seconds"]
        total_sla_ticks = dl["total_sla_ticks"]
        sla_fraction = round(dl["fraction"], 4)
        sla_urgency = dl["urgency"]
        held = dl["held"]
        if queued_tx.route_used is not None:
            lane = queued_tx.route_used.value
        from_dlq = queued_tx.from_dlq
    elif flight is not None:
        state = "FLIGHT"
        dl = game.payment_deadline(flight.payment, cells=6)
        remaining_ticks = dl["remaining_ticks"]
        remaining_seconds = dl["remaining_seconds"]
        total_sla_ticks = dl["total_sla_ticks"]
        sla_fraction = round(dl["fraction"], 4)
        sla_urgency = dl["urgency"]
        held = False
        lane = flight.lane.value
        from_dlq = flight.payment.from_dlq
    elif dlq_item is not None:
        state = "DLQ"
        rem = max(0, dlq_item.expires - game.tick)
        remaining_ticks = rem
        remaining_seconds = (rem + 9) // 10
        total_sla_ticks = 120
        sla_fraction = round(max(0.0, min(1.0, rem / 120.0)), 4)
        sla_urgency = "bad" if rem <= 30 else "warn" if rem <= 60 else "normal"
    else:
        state = rec.closed_kind or "expired"

    is_read_only = bool(read_only or not in_queue or game.over)
    status_label = status_label_for(state, lane=lane, from_dlq=from_dlq)
    actions = permitted_actions_for(state, in_queue=in_queue, read_only=is_read_only, game_over=game.over)

    # Evidence section: factual findings only, NEVER computed correct route while active.
    screening = rec.identity.risk_finding if rec.risk else "Screening clear"
    priority = "Urgent" if rec.urgent else "Regular"
    prior_match = None
    findings = []

    if rec.duplicate and rec.prior_match_id is not None:
        orig_meta = game.record_store.get_original(rec.reference)
        orig_settled = bool(orig_meta.settled) if orig_meta is not None else (rec.reference in game.settled_refs)
        prior_status = "Previously settled" if orig_settled else "Previously received"
        orig_disp_id = format_payment_id(rec.prior_match_id)
        orig_cents = rec.prior_match_cents if rec.prior_match_cents is not None else rec.cents
        if rec.prior_match_exact:
            label = f"Matches earlier instruction {orig_disp_id}"
            relationship = f"Exact repeat of {orig_disp_id}"
            summary = (
                f"Matches earlier instruction {orig_disp_id} \u00b7 "
                f"Ref {rec.reference} \u00b7 {format_amount(orig_cents)} \u00b7 {prior_status}"
            )
        else:
            label = "Reference already received"
            relationship = f"Shared reference with {orig_disp_id}"
            summary = (
                f"Reference already received \u00b7 Matches earlier instruction {orig_disp_id} "
                f"(Ref {rec.reference} \u00b7 Earlier {format_amount(orig_cents)} \u00b7 "
                f"This request {format_amount(rec.cents)}) \u00b7 {prior_status}"
            )
        prior_match = {
            "label": label,
            "relationship": relationship,
            "summary": summary,
            "original_id": rec.prior_match_id,
            "original_display_id": orig_disp_id,
            "reference": rec.reference,
            "original_cents": orig_cents,
            "original_amount": format_amount(orig_cents),
            "request_cents": rec.cents,
            "request_amount": format_amount(rec.cents),
            "prior_status": prior_status,
            "exact_match": rec.prior_match_exact,
        }
        findings.append(summary)

    if rec.risk and rec.identity.risk_finding:
        findings.append(rec.identity.risk_finding)

    # Newest 20 events, preserving chronological order, with earlier-events-omitted count.
    visible_events = [ev.to_dict() for ev in rec.events]

    recovery_info = None
    if dlq_item is not None:
        recovery_info = {
            "in_dlq": True,
            "reason": dlq_item.reason,
            "recovered_count": rec.recovered_count,
            "note": "Press E to recover the oldest eligible entry from the recovery queue.",
        }
    elif rec.recovered_count > 0 or rec.recovery_origin:
        recovery_info = {
            "in_dlq": False,
            "reason": rec.recovery_origin,
            "recovered_count": rec.recovered_count,
            "note": f"Recovered from recovery queue ({rec.recovery_origin or 'DLQ'}).",
        }

    # Only include chosen/expected/policy_explanation AFTER wrong_choice closure!
    wrong_choice_info = None
    if rec.closed_kind == "wrong_choice":
        wrong_choice_info = {
            "chosen": rec.chosen_disposition,
            "expected": rec.expected_disposition,
            "explanation": rec.policy_explanation,
        }

    return {
        "shift": shift_token,
        "id": rec.id,
        "display_id": format_payment_id(rec.id),
        "revision": rec.revision,
        "reference": rec.reference,
        "cents": rec.cents,
        "amount_display": format_amount(rec.cents),
        "source": rec.source,
        "source_name": SOURCE_NAMES.get(rec.source, rec.source),
        "purpose": rec.identity.purpose,
        "priority": priority,
        "screening": screening,
        "prior_match": prior_match,
        "findings": findings,
        "parties": rec.identity.to_dict(),
        "state": state,
        "status": status_label,
        "in_queue": in_queue,
        "read_only": is_read_only,
        "created_tick": rec.created_tick,
        "created_time": format_tick_time(rec.created_tick),
        "elapsed_tick": game.tick,
        "elapsed_time": format_tick_time(game.tick),
        "remaining_ticks": remaining_ticks,
        "remaining_seconds": remaining_seconds,
        "total_sla_ticks": total_sla_ticks,
        "sla_fraction": sla_fraction,
        "sla_urgency": sla_urgency,
        "held": held,
        "lane": lane,
        "attempts": rec.attempts,
        "last_result": rec.last_result,
        "closed_kind": rec.closed_kind,
        "closed_reason": rec.closed_reason,
        "wrong_choice": wrong_choice_info,
        "recovery": recovery_info,
        "actions": actions,
        "events": visible_events,
        "omitted_events": rec.omitted_events,
    }


def build_audit_payments(game, limit: int = 120) -> list[dict]:
    """List current-shift payment records for the Audit Payments tab, newest activity first.

    Suppresses answer hints/flags for active Operations records.
    """
    if game is None:
        return []
    queued_map = {p.id: p for p in game.queue}
    flight_map = {f.payment.id: f for f in game.flights}
    dlq_map = {item.payment.id: item for item in game.dlq}
    records = sorted(
        game.record_store.records.values(),
        key=lambda r: (r.last_activity_tick, r.id),
        reverse=True,
    )
    out = []
    for rec in records[:limit]:
        if rec.id in queued_map:
            tx = queued_map[rec.id]
            state = tx.state
            lane = tx.route_used.value if tx.route_used else rec.last_lane
            status = status_label_for(state, lane=lane, from_dlq=tx.from_dlq)
            active = True
        elif rec.id in flight_map:
            f = flight_map[rec.id]
            state = "FLIGHT"
            lane = f.lane.value
            status = status_label_for(state, lane=lane, from_dlq=f.payment.from_dlq)
            active = True
        elif rec.id in dlq_map:
            state = "DLQ"
            lane = rec.last_lane
            status = status_label_for(state, lane=lane, from_dlq=rec.recovered_count > 0)
            active = True
        else:
            state = rec.closed_kind or "expired"
            lane = rec.last_lane
            status = status_label_for(state, lane=lane, from_dlq=rec.recovered_count > 0)
            active = False

        out.append({
            "id": rec.id,
            "display_id": format_payment_id(rec.id),
            "reference": rec.reference,
            "source": rec.source,
            "cents": rec.cents,
            "amount_display": format_amount(rec.cents),
            "state": state,
            "status": status,
            "lane": lane,
            "attempts": rec.attempts,
            "active": active,
            "last_activity_tick": rec.last_activity_tick,
            "last_activity_time": format_tick_time(rec.last_activity_tick),
        })
    return out
