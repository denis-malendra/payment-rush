"""Shared guided first-shift exercise (isolated from live Game state)."""
from dataclasses import dataclass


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
