"""Shared guided practice and repeatable exercises."""
from dataclasses import dataclass

from .engine import Game, Route


@dataclass(frozen=True)
class TutorialStep:
    step_number: int
    payment_id: int
    reference: str
    source: str
    cents: int
    urgent: bool
    risk: bool
    duplicate: bool
    instruction: str
    expected_key: str
    expected_label: str
    success_message: str
    wrong_hint: str
    requires_backup: bool = False


STEPS: tuple[TutorialStep, ...] = (
    TutorialStep(
        step_number=1,
        payment_id=1,
        reference="0101",
        source="WEB",
        cents=12000,
        urgent=False,
        risk=False,
        duplicate=False,
        instruction="Regular payment. Choose 2 Standard.",
        expected_key="2",
        expected_label="2 Standard",
        success_message="Standard handles ordinary payments.",
        wrong_hint="First matching rule: Repeat -> 4 Reject, Risk -> 3 Review, Urgent -> 1 Instant, Otherwise -> 2 Standard. No flags are set here, so choose 2 Standard.",
    ),
    TutorialStep(
        step_number=2,
        payment_id=2,
        reference="0102",
        source="API",
        cents=85000,
        urgent=True,
        risk=False,
        duplicate=False,
        instruction="Time-sensitive. Choose 1 Instant.",
        expected_key="1",
        expected_label="1 Instant",
        success_message="Urgent payments take the fast lane.",
        wrong_hint="First matching rule: Repeat -> 4 Reject, Risk -> 3 Review, Urgent -> 1 Instant, Otherwise -> 2 Standard. This payment is Urgent with no risk or repeat, so choose 1 Instant.",
    ),
    TutorialStep(
        step_number=3,
        payment_id=3,
        reference="0103",
        source="MOB",
        cents=42000,
        urgent=True,
        risk=True,
        duplicate=False,
        instruction="Risk outranks urgency. Choose 3 Review.",
        expected_key="3",
        expected_label="3 Review",
        success_message="Review takes priority over Instant.",
        wrong_hint="First matching rule: Repeat -> 4 Reject, Risk -> 3 Review, Urgent -> 1 Instant, Otherwise -> 2 Standard. Risk outranks Urgent, so choose 3 Review.",
    ),
    TutorialStep(
        step_number=4,
        payment_id=4,
        reference="0101",
        source="WEB",
        cents=12000,
        urgent=False,
        risk=True,
        duplicate=True,
        instruction="This reference appeared earlier. Choose 4 Reject.",
        expected_key="4",
        expected_label="4 Reject",
        success_message="Repeat overrides every other flag.",
        wrong_hint="First matching rule: Repeat -> 4 Reject, Risk -> 3 Review, Urgent -> 1 Instant, Otherwise -> 2 Standard. Repeat overrides Risk and every other flag, so choose 4 Reject.",
    ),
    TutorialStep(
        step_number=5,
        payment_id=5,
        reference="0105",
        source="ATM",
        cents=6500,
        urgent=False,
        risk=False,
        duplicate=False,
        instruction="Press F for backup, then 2 Standard.",
        expected_key="2",
        expected_label="2 Standard",
        success_message="Backup restored service. Payment routed.",
        wrong_hint="First matching rule: no flags means 2 Standard. Activate backup with F first while Standard is down, then choose 2 Standard.",
        requires_backup=True,
    ),
)

FAILOVER_COST = 35
STEP5_START_BUDGET = 100


class TutorialSession:
    """Isolated 5-step guided practice with fixed examples and no live shift effects."""

    def __init__(self):
        self.index = 0
        self.step_complete = False
        self.finished = False
        self.backup_active = False
        self.budget = STEP5_START_BUDGET
        self.feedback = ""
        self.feedback_kind = "info"

    @property
    def step(self) -> TutorialStep:
        return STEPS[min(self.index, len(STEPS) - 1)]

    @property
    def total_steps(self) -> int:
        return len(STEPS)

    @property
    def expected_key(self) -> str:
        if self.finished:
            return "enter"
        if self.step_complete:
            return "enter"
        st = self.step
        if st.requires_backup and not self.backup_active:
            return "f"
        return st.expected_key

    @property
    def expected_label(self) -> str:
        if self.finished:
            return "Start Arcade"
        if self.step_complete:
            return "Next"
        st = self.step
        if st.requires_backup and not self.backup_active:
            return "F Backup"
        return st.expected_label

    @property
    def current_instruction(self) -> str:
        if self.finished:
            return "Practice complete. Ready for a real shift."
        st = self.step
        if st.requires_backup and self.backup_active and not self.step_complete:
            return f"Backup active ({self.budget} CR left). Choose 2 Standard."
        return st.instruction

    def handle_key(self, raw_key: str) -> str:
        """Process a key and return an intent: 'stay', 'skip', 'start_arcade', or 'menu'."""
        key = str(raw_key).lower()
        if key in ("escape", "\x1b", "q", "skip"):
            return "menu" if self.finished else "skip"
        if self.finished:
            if key in ("enter", "\r", "\n", " ", "1", "start"):
                return "start_arcade"
            if key == "m":
                return "menu"
            return "stay"

        if self.step_complete:
            if key in ("enter", "\r", "\n", " ", "n", "next"):
                if self.index + 1 >= len(STEPS):
                    self.finished = True
                    self.feedback = "Practice complete. Start Arcade or return to Menu."
                    self.feedback_kind = "good"
                else:
                    self.index += 1
                    self.step_complete = False
                    self.backup_active = False
                    self.budget = STEP5_START_BUDGET
                    self.feedback = ""
                    self.feedback_kind = "info"
            return "stay"

        st = self.step
        if st.requires_backup:
            if key == "f":
                if not self.backup_active:
                    self.backup_active = True
                    self.budget = STEP5_START_BUDGET - FAILOVER_COST
                    self.feedback = f"Backup activated (-{FAILOVER_COST} CR). {self.budget} CR remaining. Now choose 2 Standard."
                    self.feedback_kind = "good"
                else:
                    self.feedback = f"Backup is already active ({self.budget} CR remaining). Choose 2 Standard."
                    self.feedback_kind = "info"
                return "stay"
            if key == "b":
                if not self.backup_active:
                    self.feedback = "In a live shift, B trips a free circuit breaker to isolate a down lane and hold SLAs. For this practice step, press F for backup, then 2 Standard."
                else:
                    self.feedback = "In a live shift, B is an alternate tool to isolate a down lane. Backup is already active here - choose 2 Standard."
                self.feedback_kind = "info"
                return "stay"
            if key == "2":
                if not self.backup_active:
                    self.feedback = "Standard is DOWN. Press F for backup (35 CR), then choose 2 Standard."
                    self.feedback_kind = "warn"
                else:
                    self.step_complete = True
                    self.feedback = st.success_message
                    self.feedback_kind = "good"
                return "stay"
            if key in ("1", "3", "4", "c", "r", "e", "v"):
                self.feedback = st.wrong_hint
                self.feedback_kind = "warn"
                return "stay"
            return "stay"

        if key == st.expected_key:
            self.step_complete = True
            self.feedback = st.success_message
            self.feedback_kind = "good"
            return "stay"

        if key in ("1", "2", "3", "4", "c", "r", "f", "b", "e", "v"):
            self.feedback = st.wrong_hint
            self.feedback_kind = "warn"
        return "stay"

    def snapshot(self) -> dict:
        """Structured state shared by terminal and browser tutorial renderers."""
        st = self.step
        standard_state = "OPEN"
        if st.requires_backup:
            standard_state = "BACKUP" if self.backup_active else "DOWN"
        return {
            "step": st.step_number,
            "total_steps": self.total_steps,
            "header": f"Practice \u00b7 step {st.step_number}/{self.total_steps}" if not self.finished else "Practice \u00b7 complete",
            "finished": self.finished,
            "step_complete": self.step_complete,
            "instruction": self.current_instruction,
            "expected_key": self.expected_key,
            "expected_label": self.expected_label,
            "feedback": self.feedback,
            "feedback_kind": self.feedback_kind,
            "requires_backup": st.requires_backup,
            "backup_active": self.backup_active,
            "budget": self.budget if st.requires_backup else None,
            "failover_cost": FAILOVER_COST if st.requires_backup else None,
            "lanes": {
                "INSTANT": "OPEN",
                "STANDARD": standard_state,
                "REVIEW": "OPEN",
            },
            "payment": {
                "id": st.payment_id,
                "reference": st.reference,
                "source": st.source,
                "cents": st.cents,
                "urgent": st.urgent,
                "risk": st.risk,
                "duplicate": st.duplicate,
                "state": "ROUTED" if self.step_complete else "NEW",
            },
        }


@dataclass(frozen=True)
class OperationsPracticeStep:
    step_number: int
    payment_id: int
    reference: str
    source: str
    source_name: str
    cents: int
    purpose: str
    priority: str
    screening: str
    prior_match: str | None
    sender_name: str
    sender_bank: str
    sender_account: str
    beneficiary_name: str
    beneficiary_bank: str
    beneficiary_account: str
    expected_key: str
    prompt: str
    success_explanation: str
    wrong_explanation: str
    scripted_timeout: bool = False


OPERATIONS_PRACTICE_STEPS: tuple[OperationsPracticeStep, ...] = (
    OperationsPracticeStep(
        step_number=1,
        payment_id=101,
        reference="000101",
        source="WEB",
        source_name="Web",
        cents=12000,
        purpose="Invoice",
        priority="Regular",
        screening="Screening clear",
        prior_match=None,
        sender_name="Clara Vance",
        sender_bank="Northstar Trust",
        sender_account="0412",
        beneficiary_name="Linden Hardware",
        beneficiary_bank="Oakridge Savings",
        beneficiary_account="8831",
        expected_key="2",
        prompt="Inspect the evidence below and choose the matching disposition.",
        success_explanation="Regular priority, clear screening, and no earlier match route to 2 Standard.",
        wrong_explanation="Check the evidence: no earlier match, screening is clear, and priority is Regular -> choose 2 Standard.",
    ),
    OperationsPracticeStep(
        step_number=2,
        payment_id=102,
        reference="000102",
        source="MOB",
        source_name="Mobile",
        cents=245000,
        purpose="Invoice",
        priority="Urgent",
        screening="New beneficiary flagged",
        prior_match=None,
        sender_name="Alex Morgan",
        sender_bank="Meridian Bank",
        sender_account="4821",
        beneficiary_name="Nova Trading",
        beneficiary_bank="Horizon Bank",
        beneficiary_account="9912",
        expected_key="3",
        prompt="Inspect the evidence carefully. Which rule takes priority?",
        success_explanation="Screening findings outrank urgency under the game policy -> choose 3 Review.",
        wrong_explanation="Urgency loses to screening under the game policy. A flagged screening finding requires 3 Review.",
    ),
    OperationsPracticeStep(
        step_number=3,
        payment_id=103,
        reference="000102",
        source="MOB",
        source_name="Mobile",
        cents=245000,
        purpose="Invoice",
        priority="Urgent",
        screening="New beneficiary flagged",
        prior_match="Matches earlier instruction PAY-000102 \u00b7 Ref 000102 \u00b7 2,450.00 CR \u00b7 Previously received",
        sender_name="Alex Morgan",
        sender_bank="Meridian Bank",
        sender_account="4821",
        beneficiary_name="Nova Trading",
        beneficiary_bank="Horizon Bank",
        beneficiary_account="9912",
        expected_key="4",
        prompt="Compare the findings. Both a prior match and screening flag are present.",
        success_explanation="An earlier matching reference overrides screening and urgency -> choose 4 Reject.",
        wrong_explanation="Rule 1 beats Rule 2: an earlier matching reference always takes priority over screening -> choose 4 Reject.",
    ),
    OperationsPracticeStep(
        step_number=4,
        payment_id=104,
        reference="000104",
        source="API",
        source_name="API",
        cents=85000,
        purpose="Payroll",
        priority="Urgent",
        screening="Screening clear",
        prior_match=None,
        sender_name="Harbor Logistics",
        sender_bank="Clearwater Bank",
        sender_account="3075",
        beneficiary_name="Samir Patel",
        beneficiary_bank="Summit Federal",
        beneficiary_account="0094",
        expected_key="1",
        prompt="Route this urgent, clear payment. Watch what happens after dispatch.",
        success_explanation="Safe retry complete: checking with C confirmed NOT SETTLED before resubmitting with R.",
        wrong_explanation="No earlier match and clear screening with Urgent priority -> choose 1 Instant.",
        scripted_timeout=True,
    ),
)


class OperationsPracticeSession:
    """Untimed, skippable Operations investigation practice with zero record or credit awards."""

    def __init__(self):
        self.index = 0
        self.phase = "route"  # route | timeout | retry
        self.step_complete = False
        self.finished = False
        self.blocked_retry_demonstrated = False
        self.feedback = ""
        self.feedback_kind = "info"
        self._events = self._initial_events(OPERATIONS_PRACTICE_STEPS[0])

    @staticmethod
    def _initial_events(step: OperationsPracticeStep) -> list[dict]:
        events = [{"time": "+00:00.0", "kind": "received", "label": "Received"}]
        if step.prior_match or step.screening != "Screening clear":
            parts = []
            if step.prior_match:
                parts.append("Matching earlier reference")
            if step.screening != "Screening clear":
                parts.append(step.screening)
            events.append({"time": "+00:00.0", "kind": "findings", "label": "; ".join(parts)})
        return events

    @property
    def step(self) -> OperationsPracticeStep:
        return OPERATIONS_PRACTICE_STEPS[min(self.index, len(OPERATIONS_PRACTICE_STEPS) - 1)]

    @property
    def total_steps(self) -> int:
        return len(OPERATIONS_PRACTICE_STEPS)

    def _current_state_and_status(self) -> tuple[str, str]:
        if self.step_complete:
            if self.step.scripted_timeout:
                return "settled", "Settled"
            return "completed", "Completed"
        if self.phase == "timeout":
            return "UNKNOWN", "Settlement unconfirmed"
        if self.phase == "retry":
            return "RETRY", "Confirmed unsettled"
        return "NEW", "Pending routing"

    def _current_actions(self) -> list[str]:
        if self.finished or self.step_complete:
            return []
        if self.phase == "timeout":
            return ["c"]
        if self.phase == "retry":
            return ["r"]
        return ["1", "2", "3", "4"]

    def _current_prompt(self) -> str:
        if self.finished:
            return "Operations practice complete. Ready for an Operations shift."
        if self.step_complete:
            return "Step complete. Press Enter for the next payment."
        if self.phase == "timeout":
            if self.blocked_retry_demonstrated:
                return "Early R was blocked. Now press C to check settlement status."
            return "API timeout: settlement unconfirmed. Try R to see why blind retry is blocked, or press C to check status."
        if self.phase == "retry":
            return "Status check confirmed NOT SETTLED. Press R to safely retry using the same ID and reference."
        return self.step.prompt

    def handle_key(self, raw_key: str) -> str:
        """Process input and return intent: 'stay', 'skip', 'start_operations', or 'menu'."""
        key = str(raw_key).lower()
        if key in ("escape", "\x1b", "q", "skip"):
            return "menu" if self.finished else "skip"
        if self.finished:
            if key in ("enter", "\r", "\n", " ", "1", "start"):
                return "start_operations"
            if key == "m":
                return "menu"
            return "stay"

        if self.step_complete:
            if key in ("enter", "\r", "\n", " ", "n", "next"):
                if self.index + 1 >= len(OPERATIONS_PRACTICE_STEPS):
                    self.finished = True
                    self.feedback = "Practice complete. Start an Operations shift or return to Menu."
                    self.feedback_kind = "good"
                else:
                    self.index += 1
                    self.phase = "route"
                    self.step_complete = False
                    self.blocked_retry_demonstrated = False
                    self.feedback = ""
                    self.feedback_kind = "info"
                    self._events = self._initial_events(self.step)
            return "stay"

        st = self.step
        if self.phase == "route":
            if key == st.expected_key:
                if st.scripted_timeout:
                    self.phase = "timeout"
                    self._events.append({"time": "+00:01.0", "kind": "dispatched", "label": "Dispatched via INSTANT"})
                    self._events.append({"time": "+00:02.2", "kind": "timeout", "label": "API acknowledgement lost on INSTANT"})
                    self.feedback = "Dispatched to INSTANT, then an API timeout left settlement unconfirmed. Try R or press C to check."
                    self.feedback_kind = "warn"
                else:
                    self.step_complete = True
                    self._events.append({"time": "+00:01.0", "kind": "completed", "label": st.success_explanation})
                    self.feedback = st.success_explanation
                    self.feedback_kind = "good"
                return "stay"
            if key in ("1", "2", "3", "4", "c", "r"):
                self.feedback = st.wrong_explanation
                self.feedback_kind = "warn"
            return "stay"

        if self.phase == "timeout":
            if key == "r":
                self.blocked_retry_demonstrated = True
                self.feedback = "Check settlement before retrying. Retrying while UNKNOWN risks settling the transfer twice."
                self.feedback_kind = "warn"
                return "stay"
            if key == "c":
                self.phase = "retry"
                self._events.append({"time": "+00:03.0", "kind": "check_started", "label": "Checking settlement status"})
                self._events.append({"time": "+00:04.0", "kind": "check_result", "label": "Confirmed unsettled (ready to retry)"})
                if self.blocked_retry_demonstrated:
                    self.feedback = "Confirmed unsettled! Now press R to retry using the same PAY ID and reference."
                else:
                    self.feedback = "Confirmed unsettled! Notice early R is always blocked until C finishes. Now press R to retry."
                self.feedback_kind = "good"
                return "stay"
            if key in ("1", "2", "3", "4"):
                self.feedback = "Payment is already dispatched with UNKNOWN status. Press C to check settlement."
                self.feedback_kind = "warn"
            return "stay"

        if self.phase == "retry":
            if key == "r":
                self.step_complete = True
                self._events.append({"time": "+00:04.5", "kind": "retry", "label": "Retry submitted via INSTANT (attempt 2)"})
                self._events.append({"time": "+00:05.7", "kind": "settled", "label": "Settled via INSTANT"})
                self.feedback = st.success_explanation
                self.feedback_kind = "good"
                return "stay"
            if key in ("1", "2", "3", "4", "c"):
                self.feedback = "Settlement is already confirmed unsettled. Press R to resubmit on INSTANT."
                self.feedback_kind = "warn"
            return "stay"

        return "stay"

    def snapshot(self) -> dict:
        st = self.step
        state, status = self._current_state_and_status()
        return {
            "practice_kind": "operations",
            "step": st.step_number,
            "total_steps": self.total_steps,
            "header": (
                f"Operations Practice \u00b7 step {st.step_number}/{self.total_steps}"
                if not self.finished
                else "Operations Practice \u00b7 complete"
            ),
            "phase": self.phase,
            "finished": self.finished,
            "step_complete": self.step_complete,
            "blocked_retry_demonstrated": self.blocked_retry_demonstrated,
            "instruction": self._current_prompt(),
            "feedback": self.feedback,
            "feedback_kind": self.feedback_kind,
            "actions": self._current_actions(),
            "payment": {
                "id": st.payment_id,
                "display_id": f"PAY-{st.payment_id:06d}",
                "reference": st.reference,
                "source": st.source,
                "source_name": st.source_name,
                "cents": st.cents,
                "amount_display": f"{st.cents / 100:,.2f} CR",
                "purpose": st.purpose,
                "priority": st.priority,
                "screening": st.screening,
                "prior_match": st.prior_match,
                "parties": {
                    "sender_name": st.sender_name,
                    "sender_bank": st.sender_bank,
                    "sender_account_masked": f"****{st.sender_account}",
                    "beneficiary_name": st.beneficiary_name,
                    "beneficiary_bank": st.beneficiary_bank,
                    "beneficiary_account_masked": f"****{st.beneficiary_account}",
                },
                "state": state,
                "status": status,
                "lane": "INSTANT" if (st.scripted_timeout and self.phase != "route") else None,
                "attempts": 2 if (st.scripted_timeout and self.step_complete) else (1 if (st.scripted_timeout and self.phase != "route") else 0),
                "events": list(self._events),
            },
        }


@dataclass(frozen=True)
class TrainingExercise:
    id: str
    title: str
    objective: str
    steps: tuple[tuple[str, str], ...]
    success: str


TRAINING_EXERCISES = (
    TrainingExercise(
        "timeout", "Timeout", "Check an unconfirmed payment before retrying the same reference.",
        (("1", "Send the urgent payment via Instant."),
         ("c", "The outcome is UNKNOWN. Check whether the payment settled before retrying."),
         ("r", "The check confirmed NOT SETTLED. Retry the same payment.")),
        "The retry settled once using the original reference.",
    ),
    TrainingExercise(
        "gateway", "Gateway outage", "Isolate the failed Standard lane, activate backup, then clear a payment.",
        (("b", "Trip the breaker to isolate Standard and hold queued deadlines."),
         ("f", "Activate backup to reopen payment flow."),
         ("2", "Send the regular payment via Standard on the backup gateway.")),
        "Backup restored Standard flow and the payment settled.",
    ),
    TrainingExercise(
        "reconcile", "Reconciliation", "Resolve a ledger mismatch by checking the original settlement.",
        (("c", "The ledger shows MISMATCH. Check the original outcome before taking further action."),),
        "The original payment had settled. The check reconciled it without sending it again.",
    ),
    TrainingExercise(
        "queue", "Queue pressure", "Free room for the next arrival by clearing a regular payment.",
        (("2", "The queue is full. Send the regular payment via Standard to free a slot."),),
        "The payment settled and there is room for another arrival.",
    ),
    TrainingExercise(
        "dlq", "Dead-letter recovery", "Recover an expired payment from the dead-letter queue (DLQ).",
        (("e", "Recover the expired payment to the active queue."),
         ("1", "The recovered payment is urgent. Send it via Instant within its new deadline.")),
        "The recovered payment settled using its original reference.",
    ),
    TrainingExercise(
        "liquidity", "Liquidity", "Restore low settlement liquidity using practice credits.",
        (("v", "Rebalance to restore settlement capacity."),),
        "Settlement liquidity was restored to full capacity.",
    ),
)

_TRAINING_ACTIONS = {
    "1": "Instant", "2": "Standard", "3": "Review", "4": "Reject",
    "c": "Check", "r": "Retry", "b": "Breaker", "f": "Backup",
    "e": "Recover DLQ", "v": "Rebalance",
}


class TrainingSession:
    """A menu and an action-driven sandbox with no link to the player's profile or shift."""

    def __init__(self):
        self.exercise_index = None
        self.game = None
        self.step_index = 0
        self.feedback = ""
        self.feedback_kind = "info"

    def _start(self, index):
        self.exercise_index = index
        self.step_index = 0
        self.feedback = ""
        self.feedback_kind = "info"
        game = self.game = Game("sandbox", seed=42, sandbox={
            "initial_spawn": False,
            "initial_budget": 100,
            "suppress_random_arrivals": True,
            "suppress_random_incidents": True,
        })
        exercise_id = TRAINING_EXERCISES[index].id
        if exercise_id == "timeout":
            game.start_event("timeout", duration=100)
            game.inject_payment("API", 12000, urgent=True, force_timeout=True, outcome_settled=False)
        elif exercise_id == "gateway":
            game.start_event("gateway", duration=100, down_lane=Route.STANDARD)
            game.inject_payment("WEB", 12000)
        elif exercise_id == "reconcile":
            game.start_event("reconcile", duration=100)
            game.inject_payment("WEB", 12000, urgent=True, force_mismatch=True, reconcile_settled=True)
            game.route(Route.INSTANT)
            self._resolve()
        elif exercise_id == "queue":
            game.start_event("surge", duration=100)
            for _ in range(game.queue_limit):
                game.inject_payment("WEB", 12000)
        elif exercise_id == "dlq":
            game.inject_payment("MOB", 12000, urgent=True, sla_ticks=1)
            game.step()
        elif exercise_id == "liquidity":
            game.start_event("liquidity", duration=100)
            game.liquidity = 15

    def _resolve(self):
        # Resolve only work started by an action. Reading the exercise takes no virtual time.
        game = self.game
        while not game.over and (game.flights or (game.selected and game.selected.check_until > game.tick)):
            game.step()

    def handle_key(self, raw_key):
        key = str(raw_key).lower()
        if key in ("escape", "\x1b", "q"):
            return "menu"
        if self.game is None:
            if key in "123456" and len(key) == 1:
                self._start(int(key) - 1)
            return "stay"
        if key == "n":
            self.game = None
            return "stay"
        if key == "x":
            self._start(self.exercise_index)
            return "stay"

        exercise = TRAINING_EXERCISES[self.exercise_index]
        if self.step_index == len(exercise.steps) or key not in _TRAINING_ACTIONS:
            return "stay"
        expected, hint = exercise.steps[self.step_index]
        if key != expected:
            self.feedback = f"{_TRAINING_ACTIONS[key]} is out of sequence. {hint}"
            self.feedback_kind = "warn"
            return "stay"

        game = self.game
        actions = {
            "1": lambda: game.route(Route.INSTANT),
            "2": lambda: game.route(Route.STANDARD),
            "b": game.trip_breaker, "f": game.failover, "c": game.check,
            "r": game.retry, "e": game.recover_dlq, "v": game.rebalance_liquidity,
        }
        if actions[key]():
            self._resolve()
            self.step_index += 1
            self.feedback = exercise.success if self.step_index == len(exercise.steps) else game.message
            self.feedback_kind = "good"
        else:
            self.feedback = game.message
            self.feedback_kind = "warn"
        return "stay"

    def snapshot(self):
        game = self.game
        if game is None:
            return {
                "title": "Training exercises",
                "objective": "Choose an untimed exercise. Training saves no progress.",
                "status": [], "prompt": "", "feedback": "", "feedback_kind": "info",
                "actions": [(str(index), exercise.title) for index, exercise in enumerate(TRAINING_EXERCISES, 1)]
                + [("escape", "Main menu")],
            }
        exercise = TRAINING_EXERCISES[self.exercise_index]
        finished = self.step_index == len(exercise.steps)
        status = [
            f"Queue {len(game.queue)}/{game.queue_limit} | DLQ {len(game.dlq)} | Liquidity {game.liquidity}%",
            f"Practice credits {game.budget} | Standard {game.lane_state(Route.STANDARD)}",
        ]
        if game.selected:
            payment = game.selected
            priority = "Urgent" if payment.urgent else "Regular"
            status.append(f"Payment #{payment.reference} | {priority} | {payment.state}")
        return {
            "title": exercise.title, "objective": exercise.objective, "status": status,
            "prompt": "" if finished else exercise.steps[self.step_index][1],
            "feedback": self.feedback, "feedback_kind": self.feedback_kind,
            "actions": ([] if finished else list(_TRAINING_ACTIONS.items()))
            + [("x", "Repeat exercise"), ("n", "Choose exercise"), ("escape", "Main menu")],
        }
